import { test, expect, type Page } from "@playwright/test";

type Locale = "en" | "fr" | "de" | "ro";
type View = { status: string; commit: string; record: object | null } | null;
const locales: Locale[] = ["en", "fr", "de", "ro"];
const control = { "X-ADORE-E2E": "local-test" };
const AT = "2026-10-05T01:00:00Z", COMMIT = "c".repeat(40);
const finding = { severity: "blocking", file: "src/limits.py", line: 12, problem: "The limit is never applied.", expected: "Stop at the limit." };
const rejected = { result: "changes_requested", reason: "", summary: "One criterion is not met.", follow_up: "correction", model: "review-model", round: 1, at: AT,
  findings: [finding, { ...finding, severity: "note", problem: "The name is unclear.", expected: "Rename it." }] };
const passed = { ...rejected, result: "pass", summary: "The change does what the ticket asks.", findings: [], follow_up: "" };
const unfinished = { ...rejected, result: "not_completed", reason: "timeout", summary: "", findings: [], follow_up: "" };
const view = (status: string, record: object | null = null): View => ({ status, commit: COMMIT, record });

const texts: Record<Locale, { title: string; opinion: string; tests: string; waiting: string; running: string; passed: string; changes: string; timeout: string; interrupted: string;
  next: string; correcting: string; unchanged: string; off: string; limit: string; budget: string; earlier: string; commit: string; blocking: string; notes: string; line: string; expected: string; round: string; session: string; verifying: string; undelivered: string }> = {
  en: { title: "AI review", opinion: "Opinion of a model", tests: "ADORE ran no repository tests.", waiting: "Waiting: the AI review starts when ADORE has a free place for it.", running: "Running: a second model compares the PR/MR with the ticket.", passed: "Passed", changes: "Changes requested",
    timeout: "Not completed: the time limit was reached.", interrupted: "Not completed: it was interrupted before its result was saved.",
    next: "The agent corrects this next, on the same PR/MR.", correcting: "The agent is working on these findings now, on the same PR/MR.", unchanged: "left this version as it is", off: "while the AI review is switched off", limit: "the job has made its last revision round", budget: "budget of the job is too small", earlier: "This result is for an earlier version of the PR/MR.", commit: "Reviewed commit",
    blocking: "Blocking findings (1)", notes: "Notes (1)", line: "line 12", expected: "Expected result", round: "Revision rounds before this review",
    session: "AI review · 1", verifying: "To ask for changes, comment on the PR/MR and add the revision label.", undelivered: "No session received this message." },
  fr: { title: "Revue IA", opinion: "Avis d’un modèle", tests: "ADORE n’a exécuté aucun des tests du dépôt.", waiting: "En attente : la revue IA commence dès qu’ADORE a une place libre.", running: "En cours : un second modèle compare la PR/MR au ticket.", passed: "Réussie", changes: "Modifications demandées",
    timeout: "Non terminée : la limite de temps est atteinte.", interrupted: "Non terminée : elle a été interrompue avant l’enregistrement de son résultat.",
    next: "L’agent corrige ensuite ces points sur la même PR/MR.", correcting: "L’agent traite ces constats en ce moment, sur la même PR/MR.", unchanged: "laissé cette version telle quelle", off: "tant que la revue IA est désactivée", limit: "le travail a fait son dernier tour de révision", budget: "de coût du travail est trop faible", earlier: "Ce résultat concerne une version précédente de la PR/MR.", commit: "Commit examiné",
    blocking: "Constats bloquants (1)", notes: "Remarques (1)", line: "ligne 12", expected: "Résultat attendu", round: "Tours de révision avant cette revue",
    session: "Revue IA · 1", verifying: "Pour demander des modifications, commentez la PR/MR et ajoutez l’étiquette de révision.", undelivered: "Aucune session n’a reçu ce message." },
  de: { title: "KI-Review", opinion: "Meinung eines Modells", tests: "ADORE hat keine Repository-Tests ausgeführt.", waiting: "Wartet: Das KI-Review beginnt, sobald ADORE einen freien Platz dafür hat.", running: "Läuft: Ein zweites Modell vergleicht den PR/MR mit dem Ticket.", passed: "Bestanden", changes: "Änderungen verlangt",
    timeout: "Nicht abgeschlossen: Das Zeitlimit ist erreicht.", interrupted: "Nicht abgeschlossen: Es wurde unterbrochen, bevor sein Ergebnis gespeichert war.",
    next: "Der Agent korrigiert das als Nächstes am selben PR/MR.", correcting: "Der Agent arbeitet gerade an diesen Befunden, am selben PR/MR.", unchanged: "diese Version unverändert gelassen", off: "solange das KI-Review für dieses Projekt ausgeschaltet ist", limit: "Der Auftrag hat seine letzte Überarbeitungsrunde gemacht", budget: "Kosten reicht dafür nicht", earlier: "Dieses Ergebnis gilt einer früheren Version des PR/MR.", commit: "Bewerteter Commit",
    blocking: "Blockierende Befunde (1)", notes: "Hinweise (1)", line: "Zeile 12", expected: "Erwartetes Ergebnis", round: "Überarbeitungsrunden vor diesem Review",
    session: "KI-Review · 1", verifying: "Um Änderungen zu verlangen, kommentieren Sie den PR/MR und setzen Sie das Überarbeitungslabel.", undelivered: "Keine Sitzung hat diese Nachricht erhalten." },
  ro: { title: "Review AI", opinion: "Părerea unui model", tests: "ADORE nu a rulat testele repository-ului.", waiting: "În așteptare: review-ul AI începe când ADORE are un loc liber.", running: "În curs: un al doilea model compară PR/MR-ul cu tichetul.", passed: "Trecut", changes: "Modificări cerute",
    timeout: "Nefinalizat: s-a atins limita de timp.", interrupted: "Nefinalizat: a fost întrerupt înainte ca rezultatul lui să fie salvat.",
    next: "Urmează ca agentul să corecteze aceste probleme pe același PR/MR.", correcting: "Agentul lucrează acum la aceste constatări, pe același PR/MR.", unchanged: "a lăsat versiunea neschimbată", off: "cât timp review-ul AI este dezactivat", limit: "lucrarea a făcut ultima rundă de revizie", budget: "cost al lucrării este prea mic", earlier: "Acest rezultat este pentru o versiune anterioară a PR/MR-ului.", commit: "Commitul analizat",
    blocking: "Constatări blocante (1)", notes: "Observații (1)", line: "linia 12", expected: "Rezultat așteptat", round: "Runde de revizie înainte de acest review",
    session: "Review AI · 1", verifying: "Ca să ceri modificări, comentează pe PR/MR și adaugă eticheta de revizie.", undelivered: "Nicio sesiune nu a primit acest mesaj." },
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
/** Answer the review requests of one job with a state that the test changes. */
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
  await expect(panel.getByRole("heading", { level: 3 })).toHaveText("AI review Opinion of a model");
  await expect(panel.getByRole("status")).toHaveText("! Changes requested");
  await expect(panel.getByRole("note")).toContainText(texts.en.off);  // The project has the option off.
  for (const expected of [COMMIT, `Summary ${markup}`, `src/${markup}.py, line 7`, `Problem ${markup}`, markup, "offline-verifier"])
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
  test(`every state of the review is readable in ${locale}`, async ({ page }) => {
    const text = texts[locale], panel = page.locator(".job-verification");
    const verdict = [text.blocking, text.notes, finding.problem, text.expected, finding.expected, `${finding.file}, ${text.line}`, "review-model", text.round];
    const answer: { view: View } = { view: null };
    await serve(page, "ux-verified", answer);
    await open(page, "ux-verified", 2, locale);
    for (const [state, status, note, more] of [
      [view("waiting"), text.waiting, "", []],
      [view("running"), text.running, "", []],
      [view("interrupted"), text.interrupted, "", []],
      [view("current", passed), text.passed, "", [passed.summary, "review-model"]],
      [view("current", rejected), text.changes, text.next, [rejected.summary, ...verdict]],
      [view("current", { ...rejected, follow_up: "round-limit" }), text.changes, text.limit, verdict],
      [view("current", { ...rejected, follow_up: "budget" }), text.changes, text.budget, verdict],
      [view("current", unfinished), text.timeout, "", ["review-model"]],
      [view("correcting", rejected), text.changes, text.correcting, verdict],
      [view("unchanged", rejected), text.changes, text.unchanged, verdict],
      [view("switched-off", rejected), text.changes, text.off, verdict],
      [view("earlier", rejected), text.changes, text.earlier, verdict],
    ] as [View, string, string, string[]][]) {
      answer.view = state;
      await page.setViewportSize({ width: 1280, height: 900 });
      await reopen(page);
      for (const width of [1280, 390]) {
        await page.setViewportSize({ width, height: 900 });
        await expect(panel.getByRole("heading", { level: 3 })).toHaveText(`${text.title} ${text.opinion}`);
        await expect(panel).toContainText(text.tests);
        await expect(panel.getByRole("status")).toContainText(status);
        for (const expected of [text.commit, COMMIT]) await expect(panel).toContainText(expected);
        if (note) await expect(panel.getByRole("note")).toContainText(note);
        else await expect(panel.getByRole("note")).toHaveCount(0);
        for (const expected of more) await expect(panel).toContainText(expected);
        await expect(panel.getByRole("status")).toBeVisible();
        expect(await overflow(page)).toBeLessThanOrEqual(1);
      }
    }
  });

  test(`a review is followed live and takes no messages in ${locale}`, async ({ page }) => {
    const text = texts[locale];
    const live = { id: "live-" + "a".repeat(32), live: true, archive_id: "verify-attempt-1-attempt1", stage: "verify", attempt: 1, start_at: AT, end_at: null, outcome: null, exit_code: null };
    const saved = { ...live, id: live.archive_id, live: undefined, archive_id: undefined, start_at: null, end_at: "2026-11-14T10:00:00Z", outcome: "succeeded", exit_code: 0 };
    const build = { ...saved, id: "build-attempt-1-attempt1", stage: "build", end_at: "2026-11-14T09:00:00Z" };
    let started = false, ended = false;
    await page.route("**/sessions", route => route.fulfill({ json: { sessions: [...(ended ? [saved] : started ? [live] : []), build] } }));
    await page.route("**/sessions/*?*", route => route.fulfill({ json: route.request().url().includes("live-")
      ? ended ? { session_ended: true, archive_id: saved.id, items: [], next_cursor: null }
        : { session: live, session_ended: false, continuity: "b".repeat(64), thinking: true, items: [{ kind: "assistant", text: "reading the change" }], next_cursor: 100 }
      : route.request().url().includes(build.id) ? { session: build, items: [{ kind: "assistant", text: "the first change" }], next_cursor: null }
        : { session: saved, items: [{ kind: "assistant", text: "the recorded verdict" }], next_cursor: null } }));
    const row = { schema: 1, id: "d".repeat(32), user: { id: 1, username: "admin" }, text: "Keep the old name.", mode: "after", created_at: "2026-11-14T08:59:00Z", delivery: null, last_error: "" };
    await page.route("**/ux-verified/instructions", async route => {
      const response = await route.fetch(), data = await response.json();
      data.instructions.push(row, { ...row, id: "e".repeat(32), text: "Received before.", delivery: { at: "2026-11-14T08:59:30Z", how: "steer" } });
      await route.fulfill({ response, json: data });
    });
    await open(page, "ux-verified", 1, locale);
    const sessions = page.locator(".agent-sessions"), composer = page.locator(".instruction-composer"), note = page.locator(".session-compose-area > [role=note]");
    await expect(sessions.getByText("the first change", { exact: true })).toBeVisible();
    await expect(note).toHaveCount(0);
    // A review that starts later is found without a reload.
    started = true;
    await expect(sessions.getByText("reading the change", { exact: true })).toBeVisible({ timeout: 15_000 });
    await expect(page.locator(".job-session-toolbar-slot select option")).toContainText([text.session, /1/]);
    await expect(note).toContainText(text.verifying);
    await expect(composer).toBeHidden();
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await overflow(page)).toBeLessThanOrEqual(1);
    ended = true;
    // The view goes on from the live session to its archive by itself.
    await expect(sessions.getByText("the recorded verdict", { exact: true })).toBeVisible({ timeout: 15_000 });
    await expect(note).toHaveCount(0);
    // A message that reached no session says so, also in another session of the job.
    const message = sessions.locator(".session-message").filter({ hasText: "Keep the old name." });
    await expect(message.getByRole("status")).toContainText(text.undelivered);
    await page.locator(".job-session-toolbar-slot select").selectOption(build.id);
    await expect(sessions.getByText("the first change", { exact: true })).toBeVisible();
    await expect(message.getByRole("status")).toContainText(text.undelivered);
    const received = sessions.locator(".session-message").filter({ hasText: "Received before." });
    await expect(received).toBeVisible();
    await expect(received).not.toContainText(text.undelivered);
  });
}

test("a damaged or foreign review is an error on the panel only", async ({ page }) => {
  await open(page, "ux-damaged", 2);
  const panel = page.locator(".job-verification");
  await expect(panel.getByRole("alert")).toHaveText("The AI review record of this job is damaged and is not shown. The rest of this page still works.");
  await expect(panel).toContainText("ADORE ran no repository tests.");
  await expect(page.locator("body")).not.toContainText("NEVER_SHOWN");
  await expect(panel).not.toContainText("Changes requested");
  await expect(page.locator(".job-summary").first()).toBeVisible();
  await page.locator(".job-detail-tabs [role=tab]").nth(0).click();
  await expect(page.locator(".job-activity-table tbody tr")).not.toHaveCount(0);
  const answer: { view: View; foreign: boolean } = { view: view("current", rejected), foreign: true };
  await serve(page, "ux-damaged", answer);
  await reopen(page);
  await expect(panel.getByRole("alert")).toBeVisible();
  await expect(panel).not.toContainText(rejected.summary);
  // The panel asks again by itself and recovers.
  answer.foreign = false;
  await expect(panel).toContainText(rejected.summary, { timeout: 15_000 });
  await expect(panel.getByRole("alert")).toHaveCount(0);
});

test("a job without a review shows no panel, also when it cannot be read", async ({ page }) => {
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

test("the panel follows a review by itself, also one that loses its conductor", async ({ page }) => {
  const answer: { view: View } = { view: view("waiting") };
  await serve(page, "ux-verified", answer);
  await open(page, "ux-verified", 2);
  const state = page.locator(".job-verification").getByRole("status");
  for (const [next, shown] of [["waiting", texts.en.waiting], ["running", texts.en.running], ["interrupted", texts.en.interrupted]]) {
    answer.view = view(next);
    await expect(state).toContainText(shown, { timeout: 15_000 });
  }
});

test("a verifier session is opened from the activity and stays inactive text", async ({ page }) => {
  await open(page, "ux-verified", 0);
  const row = page.locator(".job-activity-table tbody tr").filter({ hasText: "AI review started" });
  await expect(row.locator("td").nth(2)).toHaveText("AI review");
  await expect(page.locator(".job-activity-table")).toContainText("AI review ended");
  await row.getByRole("button", { name: /Open conversation/ }).click();
  await expect(page.locator(".job-session-toolbar-slot select option:checked")).toContainText("AI review · 2");
  const messages = page.locator(".session-message");
  await expect(messages).toHaveCount(2);
  await expect(messages.nth(1).locator("strong")).toHaveText("AI reviewer");
  await expect(messages.nth(1)).toContainText('Answer <img src=x onerror="window.verificationSentinel=true"> [open](https://x.invalid) https://x.invalid/plain');
  await expect(messages.locator("a, img, script")).toHaveCount(0);
  expect(await page.evaluate(() => Object.hasOwn(window, "verificationSentinel"))).toBe(false);
});
