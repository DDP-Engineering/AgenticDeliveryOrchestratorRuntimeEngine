import { test, expect, type Page } from "@playwright/test";

type Locale = "en" | "fr" | "de" | "ro";
type View = { status: string; record: object | null } | null;
const locales: Locale[] = ["en", "fr", "de", "ro"];
const control = { "X-ADORE-E2E": "local-test" };
const AT = "2026-10-05T01:00:00Z";
const finding = { severity: "blocking", file: "src/limits.py", line: 12, problem: "The limit is never applied.", expected: "Stop at the limit." };
const rejected = { result: "changes_requested", reason: "", summary: "One criterion is not met.", model: "review-model", round: 1, at: AT,
  findings: [finding, { ...finding, severity: "note", problem: "The name is unclear.", expected: "Rename it." }] };
const passed = { ...rejected, result: "pass", summary: "The change does what the ticket asks.", findings: [] };
const unfinished = { ...rejected, result: "not_completed", reason: "timeout", summary: "", findings: [] };

const texts: Record<Locale, { title: string; opinion: string; tests: string; running: string; passed: string; changes: string; timeout: string; interrupted: string;
  correcting: string; stopped: string; earlier: string; blocking: string; notes: string; line: string; expected: string; round: string; session: string; verifying: string; queue: string; undelivered: string }> = {
  en: { title: "Model verification", opinion: "Opinion of a model", tests: "ADORE ran no repository tests.", running: "Running: a second model compares the change with the ticket.", passed: "Passed", changes: "Changes requested",
    timeout: "Not completed: the time limit was reached.", interrupted: "Not completed: it was interrupted before its result was saved.",
    correcting: "The agent is correcting the change now. This verdict led to the correction.", stopped: "led to a correction that is not finished", earlier: "This result is for an earlier candidate.",
    blocking: "Blocking findings (1)", notes: "Notes (1)", line: "line 12", expected: "Expected result", round: "Corrections before this result",
    session: "Verification · 1", verifying: "ADORE gives a queued message to the agent’s next session.", queue: "Queue message", undelivered: "No session received this message." },
  fr: { title: "Vérification par un modèle", opinion: "Avis d’un modèle", tests: "ADORE n’a exécuté aucun des tests du dépôt.", running: "En cours : un second modèle compare la modification au ticket.", passed: "Réussie", changes: "Modifications demandées",
    timeout: "Non terminée : la limite de temps est atteinte.", interrupted: "Non terminée : elle a été interrompue avant l’enregistrement de son résultat.",
    correcting: "L’agent corrige la modification en ce moment. Ce verdict est à l’origine de la correction.", stopped: "à l’origine d’une correction inachevée", earlier: "Ce résultat concerne un candidat précédent.",
    blocking: "Constats bloquants (1)", notes: "Remarques (1)", line: "ligne 12", expected: "Résultat attendu", round: "Corrections avant ce résultat",
    session: "Vérification · 1", verifying: "ADORE remet un message en attente à la prochaine session de l’agent.", queue: "Mettre en attente", undelivered: "Aucune session n’a reçu ce message." },
  de: { title: "Prüfung durch ein Modell", opinion: "Meinung eines Modells", tests: "ADORE hat keine Repository-Tests ausgeführt.", running: "Läuft: Ein zweites Modell vergleicht die Änderung mit dem Ticket.", passed: "Bestanden", changes: "Änderungen verlangt",
    timeout: "Nicht abgeschlossen: Das Zeitlimit ist erreicht.", interrupted: "Nicht abgeschlossen: Sie wurde unterbrochen, bevor ihr Ergebnis gespeichert war.",
    correcting: "Der Agent korrigiert die Änderung gerade. Dieses Urteil hat die Korrektur ausgelöst.", stopped: "eine Korrektur ausgelöst, die nicht beendet ist", earlier: "Dieses Ergebnis gilt einem früheren Kandidaten.",
    blocking: "Blockierende Befunde (1)", notes: "Hinweise (1)", line: "Zeile 12", expected: "Erwartetes Ergebnis", round: "Korrekturen vor diesem Ergebnis",
    session: "Prüfung · 1", verifying: "ADORE übergibt eine eingereihte Nachricht der nächsten Sitzung des Agenten.", queue: "Nachricht einreihen", undelivered: "Keine Sitzung hat diese Nachricht erhalten." },
  ro: { title: "Verificare făcută de un model", opinion: "Părerea unui model", tests: "ADORE nu a rulat testele repository-ului.", running: "În curs: un al doilea model compară modificarea cu tichetul.", passed: "Trecută", changes: "Modificări cerute",
    timeout: "Nefinalizată: s-a atins limita de timp.", interrupted: "Nefinalizată: a fost întreruptă înainte ca rezultatul ei să fie salvat.",
    correcting: "Agentul corectează acum modificarea. Acest verdict a dus la corectare.", stopped: "o corectare care nu s-a încheiat", earlier: "Acest rezultat este pentru un candidat anterior.",
    blocking: "Constatări blocante (1)", notes: "Observații (1)", line: "linia 12", expected: "Rezultat așteptat", round: "Corectări înainte de acest rezultat",
    session: "Verificare · 1", verifying: "ADORE dă un mesaj pus în așteptare următoarei sesiuni a agentului.", queue: "Pune mesajul în așteptare", undelivered: "Nicio sesiune nu a primit acest mesaj." },
};

/** Sign in, choose the language and open one job on its tab: 0 activity, 1 sessions, 2 details. */
async function open(page: Page, run: string, tab: number, locale: Locale = "en", theme = "light") {
  await page.goto("/");
  await page.locator('input[name="username"], #username').first().fill("admin");
  await page.locator('input[type="password"]').first().fill("admin");
  await page.locator('button[type="submit"]').click();
  await expect(page.locator(".shell")).toBeVisible();
  const me = await (await page.request.get("/api/v1/me")).json();
  expect((await page.request.patch("/api/v1/me/preferences", { headers: { "X-CSRF-Token": me.csrf }, data: { language: locale, theme } })).ok()).toBe(true);
  await page.goto(`/jobs?project=alpha&run=${run}`);
  await page.locator(".job-detail-tabs [role=tab]").nth(tab).click();
}
async function reopen(page: Page, tab = 2) {
  await page.reload();
  await page.locator(".job-detail-tabs [role=tab]").nth(tab).click();
}
/** Answer the verification requests of one job with a state that the test changes. */
async function serve(page: Page, run: string, answer: { view: View; foreign?: boolean }) {
  await page.route(`**/api/v1/jobs/*/${run}/verification`, route => {
    const [, project] = route.request().url().match(/jobs\/([0-9a-f]{32})\//)!;
    return route.fulfill({ json: { project_id: answer.foreign ? "f".repeat(32) : project, run_id: run, verification: answer.view } });
  });
}
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);

test.beforeEach(async ({ context, request }) => {
  await context.route("**/*", route => new URL(route.request().url()).origin === "http://127.0.0.1:18765" ? route.continue() : route.abort());
  expect((await request.post("/__e2e__/jobs?mode=verification", { headers: control })).ok()).toBe(true);
});
test.afterEach(async ({ page, request }) => {
  const signedIn = await page.request.get("/api/v1/me");
  if (signedIn.ok()) await page.request.patch("/api/v1/me/preferences", { headers: { "X-CSRF-Token": (await signedIn.json()).csrf }, data: { language: "en", theme: "light" } });
  await page.goto("about:blank");
  expect((await request.post("/__e2e__/jobs?mode=reset", { headers: control })).ok()).toBe(true);
});

test("a saved verdict is shown with its findings as inactive text", async ({ page }, info) => {
  await open(page, "ux-verified", 2);
  const panel = page.locator(".job-verification");
  const markup = '<img src=x onerror="window.verificationSentinel=true"> [open](https://x.invalid) https://x.invalid/plain';
  await expect(panel.getByRole("heading", { level: 3 })).toHaveText("Model verification Opinion of a model");
  await expect(panel.getByRole("status")).toHaveText("! Changes requested");
  await expect(panel.getByRole("note")).toHaveCount(0);
  for (const expected of [`Summary ${markup}`, `src/${markup}.py, line 7`, `Problem ${markup}`, markup, "offline-verifier"])
    await expect(panel).toContainText(expected);
  await expect(panel.getByRole("heading", { level: 4 })).toHaveText(["Blocking findings (1)", "Notes (1)"]);
  await expect(panel.locator("a, img, script, iframe, button")).toHaveCount(0);
  expect(await page.evaluate(() => Object.hasOwn(window, "verificationSentinel"))).toBe(false);
  await page.screenshot({ path: info.outputPath("verification-desktop.png"), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await overflow(page)).toBeLessThanOrEqual(1);
  await page.screenshot({ path: info.outputPath("verification-mobile.png"), fullPage: true });
});

for (const locale of locales) {
  test(`every state of the verification is readable in ${locale}`, async ({ page }) => {
    const text = texts[locale], panel = page.locator(".job-verification");
    const verdict = [text.blocking, text.notes, finding.problem, text.expected, finding.expected, `${finding.file}, ${text.line}`, "review-model", text.round];
    const answer: { view: View } = { view: null };
    await serve(page, "ux-working", answer);
    await open(page, "ux-working", 2, locale);
    for (const [view, state, note, more] of [
      [{ status: "running", record: null }, text.running, "", []],
      [{ status: "interrupted", record: null }, text.interrupted, "", []],
      [{ status: "current", record: passed }, text.passed, "", [passed.summary, "review-model"]],
      [{ status: "current", record: rejected }, text.changes, "", [rejected.summary, ...verdict]],
      [{ status: "current", record: unfinished }, text.timeout, "", ["review-model"]],
      [{ status: "correcting", record: rejected }, text.changes, text.correcting, verdict],
      [{ status: "correction_stopped", record: rejected }, text.changes, text.stopped, verdict],
      [{ status: "outdated", record: rejected }, text.changes, text.earlier, verdict],
    ] as [View, string, string, string[]][]) {
      answer.view = view;
      await page.setViewportSize({ width: 1280, height: 900 });
      await reopen(page);
      for (const width of [1280, 390]) {
        await page.setViewportSize({ width, height: 900 });
        await expect(panel.getByRole("heading", { level: 3 })).toHaveText(`${text.title} ${text.opinion}`);
        await expect(panel).toContainText(text.tests);
        await expect(panel.getByRole("status")).toContainText(state);
        if (note) await expect(panel.getByRole("note")).toContainText(note);
        else await expect(panel.getByRole("note")).toHaveCount(0);
        for (const expected of more) await expect(panel).toContainText(expected);
        await expect(panel.getByRole("status")).toBeVisible();
        expect(await overflow(page)).toBeLessThanOrEqual(1);
      }
    }
  });

  test(`a message during a verification waits for the agent in ${locale}`, async ({ page }) => {
    const text = texts[locale];
    const live = { id: "live-" + "a".repeat(32), live: true, archive_id: "verify-attempt-1-attempt1", stage: "verify", attempt: 1, start_at: AT, end_at: null, outcome: null, exit_code: null };
    const saved = { ...live, id: live.archive_id, live: undefined, archive_id: undefined, start_at: null, end_at: "2026-11-14T10:00:00Z", outcome: "succeeded", exit_code: 0 };
    const build = { ...saved, id: "build-attempt-1-attempt1", stage: "build", end_at: "2026-11-14T09:00:00Z" };
    let ended = false;
    await page.route("**/sessions", route => route.fulfill({ json: { sessions: [ended ? saved : live, build] } }));
    await page.route("**/sessions/*?*", route => route.fulfill({ json: route.request().url().includes("live-")
      ? ended ? { session_ended: true, archive_id: saved.id, items: [], next_cursor: null }
        : { session: live, session_ended: false, continuity: "b".repeat(64), thinking: true, items: [{ kind: "assistant", text: "reading the change" }], next_cursor: 100 }
      : route.request().url().includes(build.id) ? { session: build, items: [{ kind: "assistant", text: "the first change" }], next_cursor: null }
        : { session: saved, items: [{ kind: "assistant", text: "the recorded verdict" }], next_cursor: null } }));
    await page.route("**/api/v1/jobs/*/ux-working", async route => {
      const response = await route.fetch(), data = await response.json();
      if (ended) Object.assign(data.job, { lifecycle: "in-review", stage: "done", status_group: "review" });
      await route.fulfill({ response, json: data });
    });
    await open(page, "ux-working", 1, locale);
    const sessions = page.locator(".agent-sessions"), composer = page.locator(".instruction-composer");
    await expect(page.locator(".job-session-toolbar-slot select option")).toContainText([text.session, /1/]);
    await expect(sessions.getByText("reading the change", { exact: true })).toBeVisible();
    await expect(composer.getByRole("note")).toContainText(text.verifying);
    await composer.locator("textarea").fill("Keep the old name.");
    await expect(composer.locator("button.primary")).toBeDisabled();
    await composer.getByRole("button", { name: text.queue, exact: true }).click();
    const message = sessions.locator(".session-message").filter({ hasText: "Keep the old name." });
    await expect(message).toBeVisible();
    await expect(message.getByRole("status")).toHaveCount(0);
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await overflow(page)).toBeLessThanOrEqual(1);
    ended = true;
    await page.route("**/ux-working/instructions", async route => {
      const response = await route.fetch(), data = await response.json();
      data.instructions.push({ ...data.instructions[0], id: "d".repeat(32), text: "Received before.", delivery: { at: "2026-11-14T09:30:00Z", how: "steer" } });
      await route.fulfill({ response, json: data });
    });
    // The view goes on from the live session to its archive by itself.
    await expect(sessions.getByText("the recorded verdict", { exact: true })).toBeVisible({ timeout: 15_000 });
    await reopen(page, 1);
    await expect(sessions.getByText("the recorded verdict", { exact: true })).toBeVisible();
    await expect(message.getByRole("status")).toContainText(text.undelivered);
    const received = sessions.locator(".session-message").filter({ hasText: "Received before." });
    await expect(received).toBeVisible();
    await expect(received).not.toContainText(text.undelivered);
    // The text stays when the reader looks at another session of the finished job.
    await page.locator(".job-session-toolbar-slot select").selectOption(build.id);
    await expect(sessions.getByText("the first change", { exact: true })).toBeVisible();
    await expect(message.getByRole("status")).toContainText(text.undelivered);
    await expect(composer).toBeHidden();
  });
}

test("a damaged or foreign verification is an error on the panel only", async ({ page }) => {
  await open(page, "ux-damaged", 2);
  const panel = page.locator(".job-verification");
  await expect(panel.getByRole("alert")).toHaveText("The verification record of this job is damaged and is not shown. The rest of this page still works.");
  await expect(panel).toContainText("ADORE ran no repository tests.");
  await expect(page.locator("body")).not.toContainText("NEVER_SHOWN");
  await expect(panel).not.toContainText("Changes requested");
  await expect(page.locator(".job-summary").first()).toBeVisible();
  await page.locator(".job-detail-tabs [role=tab]").nth(0).click();
  await expect(page.locator(".job-activity-table tbody tr")).not.toHaveCount(0);
  const answer: { view: View; foreign: boolean } = { view: { status: "current", record: rejected }, foreign: true };
  await serve(page, "ux-damaged", answer);
  await reopen(page);
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(panel).not.toContainText(rejected.summary);
  // The panel asks again by itself and recovers.
  answer.foreign = false;
  await expect(panel).toContainText(rejected.summary, { timeout: 15_000 });
  await expect(panel.getByRole("alert")).toHaveCount(0);
});

test("a job without a verification shows no panel, also when it cannot be read", async ({ page }) => {
  await open(page, "ux-failed", 2);
  await expect(page.locator(".job-summary").first()).toBeVisible();
  await expect(page.locator(".job-verification")).toHaveCount(0);
  let reads = 0;
  await page.route("**/api/v1/jobs/*/ux-failed/verification", route => { reads++; return route.fulfill({ status: 503, json: { detail: { code: "run_state_corrupt" } } }); });
  await reopen(page);
  await expect.poll(() => reads).toBeGreaterThan(0);
  await expect(page.locator(".job-summary").first()).toBeVisible();
  await expect(page.locator(".job-verification")).toHaveCount(0);
});

test("a verification that loses its conductor does not stay running", async ({ page }) => {
  const answer: { view: View } = { view: { status: "running", record: null } };
  await serve(page, "ux-working", answer);
  await open(page, "ux-working", 2);
  const state = page.locator(".job-verification").getByRole("status");
  await expect(state).toContainText(texts.en.running);
  answer.view = { status: "interrupted", record: null };
  await expect(state).toContainText(texts.en.interrupted, { timeout: 15_000 });
});

test("a verifier session is opened from the activity and stays inactive text", async ({ page }) => {
  await open(page, "ux-verified", 0);
  const row = page.locator(".job-activity-table tbody tr").filter({ hasText: "Verification started" });
  await expect(row.locator("td").nth(2)).toHaveText("Verification");
  await expect(page.locator(".job-activity-table")).toContainText("Verification ended");
  await row.getByRole("button", { name: /Open conversation/ }).click();
  await expect(page.locator(".job-session-toolbar-slot select option:checked")).toContainText("Verification · 2");
  const messages = page.locator(".session-message");
  await expect(messages).toHaveCount(2);
  await expect(messages.nth(1).locator("strong")).toHaveText("Verifier");
  await expect(messages.nth(1)).toContainText('Answer <img src=x onerror="window.verificationSentinel=true"> [open](https://x.invalid) https://x.invalid/plain');
  await expect(messages.locator("a, img, script")).toHaveCount(0);
  expect(await page.evaluate(() => Object.hasOwn(window, "verificationSentinel"))).toBe(false);
});
