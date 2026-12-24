import { test, expect, type Page } from "@playwright/test";

type Locale = "en" | "fr" | "de" | "ro";
const control = { "X-ADORE-E2E": "local-test" };
const AT = "2026-10-05T01:00:00Z";
const answer = { category: "budget", confidence: "high", cause: "The iteration limit was reached.",
  evidence: ["40 of 40 iterations"], next_steps: [{ action: "raise_budget", text: "Raise the limit." }] };
const saved = { status: "completed", reason: "", failure: { at: AT, code: "BUDGET_EXHAUSTED" }, created_at: AT,
  model: "gpt-offline", answer, current: true };
type View = { diagnosis: object | null; can_start: boolean };

/** Sign in, choose the language and open the failed job with its details. */
async function open(page: Page, locale: Locale = "en") {
  await page.goto("/");
  await page.locator('input[name="username"], #username').first().fill("admin");
  await page.locator('input[type="password"]').first().fill("admin");
  await page.locator('button[type="submit"]').click();
  await expect(page.locator(".shell")).toBeVisible();
  const me = await (await page.request.get("/api/v1/me")).json();
  expect((await page.request.patch("/api/v1/me/preferences", { headers: { "X-CSRF-Token": me.csrf }, data: { language: locale, theme: "light" } })).ok()).toBe(true);
  await page.goto("/jobs?project=alpha&run=ux-diagnosed");
  await page.locator(".job-detail-tabs [role=tab]").nth(2).click();
}

/** Answer the diagnosis requests with a state that the test changes. */
async function serve(page: Page, state: View, onStart = () => {}) {
  await page.route("**/api/v1/jobs/*/ux-diagnosed/diagnosis", async route => {
    if (route.request().method() === "POST") {
      expect(route.request().headers()["x-csrf-token"]).toBeTruthy();
      onStart();
    }
    const [, project] = route.request().url().match(/jobs\/([0-9a-f]{32})\//)!;
    await route.fulfill({ json: { project_id: project, run_id: "ux-diagnosed", ...state } });
  });
}

test.beforeEach(async ({ context, request }) => {
  await context.route("**/*", route => new URL(route.request().url()).origin === "http://127.0.0.1:18765" ? route.continue() : route.abort());
  expect((await request.post("/__e2e__/jobs?mode=diagnosis", { headers: control })).ok()).toBe(true);
});
test.afterEach(async ({ page, request }) => {
  const signedIn = await page.request.get("/api/v1/me");
  if (signedIn.ok()) await page.request.patch("/api/v1/me/preferences", { headers: { "X-CSRF-Token": (await signedIn.json()).csrf }, data: { language: "en", theme: "light" } });
  await page.goto("about:blank");
  expect((await request.post("/__e2e__/jobs?mode=reset", { headers: control })).ok()).toBe(true);
});

test("the saved diagnosis is shown under the failure as inactive text", async ({ page }, info) => {
  await open(page);
  const panel = page.locator(".job-diagnosis");
  await expect(panel.getByRole("heading")).toHaveText("Failure diagnosis Suggested by the model");
  await expect(page.locator(".job-result + .job-diagnosis")).toBeVisible();
  await expect(panel).toContainText('<img src=x onerror="window.diagnosisSentinel=true"> [open](https://x.invalid)');
  await expect(panel).toContainText("https://x.invalid/evidence");
  await expect(panel).toContainText("Raise a limit:");
  await expect(panel).toContainText("gpt-offline");
  await expect(panel.locator("a, img, script, iframe, button")).toHaveCount(0);
  expect(await page.evaluate(() => Object.hasOwn(window, "diagnosisSentinel"))).toBe(false);
  await page.screenshot({ path: info.outputPath("diagnosis-desktop.png"), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
  await page.screenshot({ path: info.outputPath("diagnosis-mobile.png"), fullPage: true });
});

const texts: Record<Locale, { suggested: string; again: string; requested: string; running: string; none: string; timeout: string; earlier: string; category: string; step: string; confidence: string }> = {
  en: { suggested: "Suggested by the model", again: "Diagnose again", requested: "waiting for the project's worker", running: "is examining this failure", none: "This failure has no diagnosis.", timeout: "did not answer within the time limit", earlier: "belongs to an earlier failure", category: "Job limit", step: "Raise a limit", confidence: "High" },
  fr: { suggested: "Proposé par le modèle", again: "Diagnostiquer à nouveau", requested: "attend le processus de travail", running: "Le modèle examine cet échec", none: "Cet échec n’a pas de diagnostic.", timeout: "n’a pas répondu dans la limite de temps", earlier: "appartient à un échec précédent", category: "Limite de la tâche", step: "Augmenter une limite", confidence: "Élevée" },
  de: { suggested: "Vom Modell vorgeschlagen", again: "Erneut diagnostizieren", requested: "wartet auf den Worker", running: "Das Modell untersucht diesen Fehler", none: "Zu diesem Fehler gibt es keine Diagnose.", timeout: "nicht innerhalb des Zeitlimits geantwortet", earlier: "gehört zu einem früheren Fehler", category: "Auftragslimit", step: "Ein Limit erhöhen", confidence: "Hoch" },
  ro: { suggested: "Propus de model", again: "Diagnostichează din nou", requested: "așteaptă procesul de lucru", running: "Modelul examinează acest eșec", none: "Acest eșec nu are un diagnostic.", timeout: "nu a răspuns în limita de timp", earlier: "aparține unui eșec anterior", category: "Limita lucrării", step: "Mărește o limită", confidence: "Ridicată" },
};

for (const locale of ["en", "fr", "de", "ro"] as Locale[]) {
  test(`every state of the diagnosis is readable in ${locale}`, async ({ page }) => {
    const text = texts[locale], panel = page.locator(".job-diagnosis");
    const state: View = { diagnosis: null, can_start: true };
    let started = 0;
    await serve(page, state, () => { started++; state.can_start = false; state.diagnosis = { ...saved, status: "requested", answer: null }; });
    const refresh = () => page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await open(page, locale);
    await expect(panel).toContainText(text.suggested);
    await expect(panel).toContainText(text.none);
    await panel.getByRole("button", { name: text.again, exact: true }).click();
    await expect(panel.getByRole("status")).toContainText(text.requested);
    expect(started).toBe(1);
    await expect(panel.getByRole("button")).toHaveCount(0);
    state.diagnosis = { ...saved, status: "running", answer: null };
    await refresh();
    await expect(panel.getByRole("status")).toContainText(text.running);
    state.diagnosis = { ...saved, status: "unavailable", reason: "timeout", answer: null }; state.can_start = true;
    await refresh();
    await expect(panel.getByRole("status")).toContainText(text.timeout);
    await panel.getByRole("button", { name: text.again, exact: true }).click();
    await expect(panel.getByRole("status")).toContainText(text.requested);
    expect(started).toBe(2);
    state.diagnosis = saved; state.can_start = true;
    await refresh();
    for (const expected of [answer.cause, answer.evidence[0], text.category, text.confidence, `${text.step}:`, "Raise the limit.", "gpt-offline"])
      await expect(panel).toContainText(expected);
    await expect(panel.getByRole("note")).toHaveCount(0);
    await expect(panel.getByRole("button", { name: text.again, exact: true })).toBeVisible();
  });

  test(`a diagnosis of an earlier failure says so in ${locale}`, async ({ page }) => {
    const state: View = { diagnosis: { ...saved, status: "running", answer: null, current: false }, can_start: false };
    await serve(page, state);
    await page.route("**/api/v1/jobs/*/ux-diagnosed", async route => {
      const response = await route.fetch(), data = await response.json();
      data.job.lifecycle = "working"; data.job.status_group = "active"; data.job.outcome = "";
      await route.fulfill({ response, json: data });
    });
    await open(page, locale);
    const panel = page.locator(".job-diagnosis");
    await expect(panel.getByRole("note")).toContainText(texts[locale].earlier);
    await expect(panel.getByRole("note")).toContainText("BUDGET_EXHAUSTED");
    await expect(panel.getByRole("status")).toContainText(texts[locale].running);
    state.diagnosis = { ...saved, current: false };
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await expect(panel).toContainText(answer.cause);
    await expect(panel.getByRole("button")).toHaveCount(0);
  });
}

test("a refused request is explained and a job without a diagnosis shows no panel", async ({ page }) => {
  const state: View = { diagnosis: null, can_start: false };
  await serve(page, state);
  await open(page);
  await expect(page.locator(".job-result")).toBeVisible();
  await expect(page.locator(".job-diagnosis")).toHaveCount(0);
  await page.unroute("**/api/v1/jobs/*/ux-diagnosed/diagnosis");
  let reads = 0;
  Object.assign(state, { diagnosis: null, can_start: true });
  await page.route("**/api/v1/jobs/*/ux-diagnosed/diagnosis", async route => {
    if (route.request().method() === "POST") {
      state.diagnosis = { ...saved, status: "running", answer: null };
      return route.fulfill({ status: 409, json: { detail: { code: "diagnosis_active" } } });
    }
    reads++;
    const [, project] = route.request().url().match(/jobs\/([0-9a-f]{32})\//)!;
    await route.fulfill({ json: { project_id: project, run_id: "ux-diagnosed", ...state } });
  });
  await page.reload();
  await page.locator(".job-detail-tabs [role=tab]").nth(2).click();
  await page.locator(".job-diagnosis").getByRole("button", { name: "Diagnose again", exact: true }).click();
  const refusal = page.locator(".job-diagnosis").getByRole("alert");
  await expect(refusal).toHaveText("A diagnosis of this failure is already waiting or running.");
  // It stays while the panel refreshes itself, and goes with the state that it explains.
  const before = reads;
  await expect.poll(() => reads, { timeout: 15_000 }).toBeGreaterThan(before);
  await expect(refusal).toBeVisible();
  state.diagnosis = saved;
  await expect(page.locator(".job-diagnosis")).toContainText(answer.cause);
  await expect(refusal).toHaveCount(0);
});

test("a failed read is reported for a failed job only", async ({ page }) => {
  let working = true, reads = 0;
  await page.route("**/api/v1/jobs/*/ux-diagnosed/diagnosis", route => { reads++; return route.fulfill({ status: 503, json: { detail: { code: "diagnosis_corrupt" } } }); });
  await page.route("**/api/v1/jobs/*/ux-diagnosed", async route => {
    const response = await route.fetch(), data = await response.json();
    if (working) Object.assign(data.job, { lifecycle: "working", status_group: "active", outcome: "" });
    await route.fulfill({ response, json: data });
  });
  await open(page);
  await expect(page.locator(".job-summary").first()).toBeVisible();
  await expect.poll(() => reads).toBeGreaterThan(0);
  await expect(page.locator(".job-diagnosis")).toHaveCount(0);
  working = false;
  await page.reload();
  await page.locator(".job-detail-tabs [role=tab]").nth(2).click();
  await expect(page.locator(".job-diagnosis").getByRole("alert")).toBeVisible();
});
