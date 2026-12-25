import {settingsSave,settingsImpact,saveSettings,discardSettings} from "./settings-actions";
import {settingsSaveCopy} from "../src/settingsSave";
import { agentSettingsCopy, internetCopy } from "../src/executorSettings";
import { connectionRowVisible, settingValue, settingVisible, switchedRowVisible } from "../src/settings";
import { test, expect, type Page, type APIResponse, type Route, type Locator } from "@playwright/test";
import { configurationResponse } from "./configuration";
import { branchNamingCopy, implementationLabels, pipelineFailureCopy, statisticsDatabaseCopy } from "../src/settingsCopy";

async function openSettings(page: Page, name = "alpha", user = "admin") {
  await page.goto("/");
  await page.getByLabel("Username", { exact: false }).fill(user);
  await page.getByLabel("Password", { exact: false }).fill(user === "admin" ? "admin" : "test-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Overview", exact: true })).toBeVisible();
  const projects = await (await page.request.get("/api/v1/projects")).json();
  await page.goto(`/projects/${projects.find((item: { name: string }) => item.name === name).id}/configuration`);
  await expect(page.getByRole("heading", { name: "Project settings", exact: true })).toBeVisible();
  await expect(page.locator("#project-settings > .setting-groups > details[open]")).toHaveCount(0);
  // Group names are shown as written, the same way the help and messages spell them.
  await expect(page.locator("#project-settings > .setting-groups > details > summary").filter({ hasText: /^Agent and model/ }))
    .toHaveCSS("text-transform", "none");
  for (const summary of await page.locator("#project-settings > .setting-groups > details > summary").all()) await summary.click();
}

async function ensureOpen(details: Locator) {
  if (await details.getAttribute("open") === null) await details.locator(":scope > summary").click();
  await expect(details).toHaveAttribute("open", "");
}

const branchFixturePages = new WeakSet<Page>();
const branchFixtureCleanup = new WeakMap<Page, () => Promise<void>>();
type BranchBaseline = { revision: string; config: { agent: { slug: string }; worktree: { branch_template: string; branch_rule: string } } };

/** Settle this journey's accepted writes before deleting its pending candidate or restoring values. */
async function withBranchSettings(page: Page, run: (before: BranchBaseline) => Promise<void>) {
  branchFixturePages.add(page);
  await openSettings(page);
  const endpoint = "/api/v1/projects/alpha/config";
  const before: BranchBaseline = await (await page.request.get(endpoint)).json();
  expect(await (await page.request.get(endpoint + "/pending")).json()).toBeNull();
  const accepted: APIResponse[] = [];
  const forwarding: Promise<void>[] = [];
  let stopping = false;
  const pattern = /\/api\/v1\/projects\/[^/]+\/config\/(preview|pending|apply)$/;
  const forward = async (route: Route) => {
    if (route.request().method() !== "POST") { await route.fallback(); return; }
    if (stopping) { await route.abort(); return; }
    const response = await route.fetch({ timeout: 5_000 });
    if (response.status() === 202) accepted.push(response);
    // During teardown the application has left the page; the accepted server work still belongs to us.
    if (stopping) { await route.abort().catch(() => {}); return; }
    await route.fulfill({ response });
  };
  const handler = (route: Route) => {
    const pending = forward(route);
    forwarding.push(pending);
    return pending;
  };
  await page.route(pattern, handler);
  branchFixtureCleanup.set(page, async () => {
    stopping = true;
    try {
      await page.goto("about:blank", { timeout: 5_000 });
      const requests = await Promise.allSettled(forwarding);
      const failures: unknown[] = requests.filter(result => result.status === "rejected");
      const ownedCandidates = new Set<string>();
      for (const response of accepted) {
        try {
          const completed = await configurationResponse(response, page.request);
          const result = await completed.json();
          if (!completed.ok()) failures.push({ status: completed.status(), body: result });
          if (typeof result.candidate_revision === "string") ownedCandidates.add(result.candidate_revision);
        } catch (error) {
          failures.push(error);
        }
      }
      const session = await (await page.request.get("/api/v1/me")).json();
      const headers = { "X-CSRF-Token": session.csrf };
      const pending = await (await page.request.get(endpoint + "/pending")).json();
      if (pending !== null) {
        expect(ownedCandidates.has(pending.candidate_revision)).toBe(true);
        const removed = await configurationResponse(await page.request.delete(endpoint + "/pending", { headers }), page.request);
        expect(removed.ok()).toBe(true);
      }
      const current = await (await page.request.get(endpoint)).json();
      const keys = ["branch_rule", "branch_template"] as const;
      if (keys.some(key => current.config.worktree[key] !== before.config.worktree[key])) {
        const restored = await configurationResponse(await page.request.post(endpoint + "/pending", { headers, data: {
          key: "settings.batch", revision: current.revision,
          value: JSON.stringify(keys.map(key => ({ key: "worktree." + key, value: before.config.worktree[key] }))),
        } }), page.request);
        expect(restored.ok()).toBe(true);
        const candidate = await restored.json();
        const applied = await configurationResponse(await page.request.post(endpoint + "/apply", { headers, data: {
          base_revision: candidate.base_revision, candidate_revision: candidate.candidate_revision,
        } }), page.request);
        expect(applied.ok()).toBe(true);
      }
      const restored = await (await page.request.get(endpoint)).json();
      for (const key of keys) expect(restored.config.worktree[key]).toBe(before.config.worktree[key]);
      expect(await (await page.request.get(endpoint + "/pending")).json()).toBeNull();
      expect(failures).toEqual([]);
    } finally {
      await page.unroute(pattern, handler);
    }
    branchFixtureCleanup.delete(page);
  });
  await run(before);
}

test.beforeEach(async ({ context }) => {
  await context.route("**/*", route => new URL(route.request().url()).origin === "http://127.0.0.1:18765" ? route.continue() : route.abort("blockedbyclient"));
});

test.afterEach(async ({ page }, testInfo) => {
  const cleanup = branchFixtureCleanup.get(page);
  if (cleanup) testInfo.setTimeout(30_000);
  try {
    if (cleanup) await cleanup();
  } finally {
    const me = await page.request.get("/api/v1/me");
    if (me.ok()) {
      const session = await me.json();
      await page.request.patch("/api/v1/me/preferences", {headers:{"X-CSRF-Token":session.csrf},data:{language:"en"}});
      if (session.user.role === "admin" && !branchFixturePages.has(page)) await configurationResponse(await page.request.delete("/api/v1/projects/alpha/config/pending", { headers: { "X-CSRF-Token": session.csrf } }), page.request);
    }
  }
});

test("branch naming previews invalid drafts and applies both fields through exact review", async ({ page }) => {
  test.setTimeout(90_000);
  await withBranchSettings(page, async before => {
    const preview = page.getByRole("region", { name: "Example job branch", exact: true });
    await expect(preview).toContainText("No naming rule configured.");
    const template = page.locator('[id="setting-worktree.branch_template"]');
    await template.getByRole("button", { name: "Edit Job branch name template", exact: true }).click();
    const text = template.getByRole("textbox", { name: "Job branch name template", exact: true });
    await text.fill("feature/{unknown}-{iid}");
    await expect(preview).toContainText("Use only {slug}, {iid} and {run_id}");
    await expect(settingsSave(page)).toBeDisabled();
    expect((await (await page.request.get("/api/v1/projects/alpha/config")).json()).revision).toBe(before.revision);
    await text.fill("feature/{slug}-{iid}");
    await expect(preview).toContainText(`feature/${before.config.agent.slug}-1`);
    await expect(settingsSave(page)).toBeEnabled();
    await settingsSave(page).click();
    const review = settingsImpact(page);
    await expect(review).toContainText("Job branch name template");
    await expect(preview).toContainText(`feature/${before.config.agent.slug}-1`);
    await review.getByRole("button", { name: "Save changes", exact: true }).click();
    await expect(review).toHaveCount(0);
    await expect(page.locator(".settings-save-bar")).toHaveCount(0);
    await ensureOpen(page.locator('[data-setting-purpose="repository"]'));
    const rule = page.locator('[id="setting-worktree.branch_rule"]');
    await rule.getByRole("button", { name: "Edit Optional branch name rule", exact: true }).click();
    const regex = rule.getByRole("textbox", { name: "Optional branch name rule", exact: true });
    await regex.fill("[");
    await expect(preview).toContainText("not a valid Python regular expression");
    await expect(settingsSave(page)).toBeDisabled();
    await regex.fill("^bugfix/");
    await expect(preview).toContainText("does not match the rule");
    await regex.fill("^(?P<prefix>feature)/.*$");
    await expect(preview).toContainText("This example matches the rule.");
    await settingsSave(page).click();
    await expect(review).toContainText("Optional branch name rule");
    await review.getByRole("button", { name: "Save changes", exact: true }).click();
    await expect(review).toHaveCount(0);
    await expect(page.locator(".settings-save-bar")).toHaveCount(0);
    const applied = await (await page.request.get("/api/v1/projects/alpha/config")).json();
    expect(applied.config.worktree.branch_template).toBe("feature/{slug}-{iid}");
    expect(applied.config.worktree.branch_rule).toBe("^(?P<prefix>feature)/.*$");
    // Restore the isolated profile through the same reviewed workflow, rule first.
    for (const [key, label, value] of [["worktree.branch_rule", "Optional branch name rule", before.config.worktree.branch_rule], ["worktree.branch_template", "Job branch name template", before.config.worktree.branch_template]]) {
      await ensureOpen(page.locator('[data-setting-purpose="repository"]'));
      const row = page.locator(`[id="setting-${key}"]`);
      await row.getByRole("button", { name: "Edit " + label, exact: true }).click();
      await row.getByRole("textbox").fill(value);
      await expect(settingsSave(page)).toBeEnabled();
      await settingsSave(page).click();
      await review.getByRole("button", { name: "Save changes", exact: true }).click();
      await expect(review).toHaveCount(0);
      await expect(page.locator(".settings-save-bar")).toHaveCount(0);
    }
  });
});

test("branch preview rejects corrupt and late responses before preparing a candidate", async ({ page }) => {
  await withBranchSettings(page, async () => {
    const row = page.locator('[id="setting-worktree.branch_template"]');
    await row.getByRole("button", { name: "Edit Job branch name template", exact: true }).click();
    const editor = row.getByRole("textbox");
    const preview = page.getByRole("region", { name: "Example job branch", exact: true });
    await page.route("**/config/branch-preview", route => route.fulfill({ json: { valid: true } }));
    await editor.fill("feature/{iid}");
    await expect(preview).toContainText("Preview unavailable");
    await expect(settingsSave(page)).toBeDisabled();
    await page.unroute("**/config/branch-preview");
    await page.route("**/config/branch-preview", async route => {
      const response = await route.fetch();
      if (route.request().postDataJSON().template === "slow/{iid}") await new Promise(resolve => setTimeout(resolve, 700));
      await route.fulfill({ response });
    });
    const slow = page.waitForRequest(request => request.url().endsWith("/config/branch-preview") && request.postDataJSON().template === "slow/{iid}");
    await editor.fill("slow/{iid}");
    await slow;
    await editor.fill("latest/{iid}");
    await expect(preview).toContainText("latest/1");
    await page.waitForTimeout(900);
    await expect(preview).not.toContainText("slow/1");
    await expect(settingsSave(page)).toBeEnabled();
  });
});

test("branch fixture settles an interrupted Save and restores its owned configuration", async ({ page }) => {
  test.setTimeout(90_000);
  const endpoint = "/api/v1/projects/alpha/config";
  await expect(withBranchSettings(page, async () => {
    const row = page.locator('[id="setting-worktree.branch_template"]');
    await row.getByRole("button", { name: "Edit Job branch name template", exact: true }).click();
    await row.getByRole("textbox").fill("interrupted/{slug}-{iid}");
    await expect(settingsSave(page)).toBeEnabled();
    await settingsSave(page).click();
    const staged = page.waitForResponse(response => response.request().method() === "POST" && response.url().endsWith("/config/pending"));
    await settingsImpact(page).getByRole("button", { name: "Save changes", exact: true }).click();
    expect((await staged).status()).toBe(202);
    throw new Error("intentional branch fixture interruption");
  })).rejects.toThrow("intentional branch fixture interruption");
  await branchFixtureCleanup.get(page)!();
  expect(await (await page.request.get(endpoint + "/pending")).json()).toBeNull();
});

test("branch naming is read-only for developers and wraps on narrow screens", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openSettings(page, "alpha", "developer");
  const preview = page.getByRole("region", { name: "Example job branch", exact: true });
  await expect(preview).toContainText("No naming rule configured.");
  for (const key of ["worktree.branch_template", "worktree.branch_rule"]) await expect(page.locator(`[id="setting-${key}"]`).getByRole("button")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
});

test("ticket labels separate actions from collapsed status edits", async ({ page }) => {
  await openSettings(page);
  const before = await (await page.request.get("/api/v1/projects/alpha/config")).json();
  const panel = page.locator("#project-settings");
  await expect(panel.getByText("Ready for pickup label", { exact: true })).toBeVisible();
  await expect(panel.getByText("Clarification answered label", { exact: true })).not.toBeVisible();
  const statuses = panel.locator(".status-label-settings");
  await expect(statuses).not.toHaveAttribute("open");
  await expect(statuses.locator(".setting-row")).toHaveCount(6);
  await expect(statuses.locator(".setting-row").first()).not.toBeVisible();
  await statuses.locator("summary").click();
  for (const name of ["clarify", "done", "failed", "review", "working"]) {
    await expect(statuses.getByText(`Job status: ${name} label`, { exact: true })).toBeVisible();
  }
  const row = statuses.locator(".setting-row").filter({ has: page.getByText("Job status: working label", { exact: true }) });
  await row.getByRole("button", { name: "Edit Job status: working label", exact: true }).click();
  await row.getByRole("textbox", { name: "Job status: working label", exact: true }).fill("agent-running");
  await expect(settingsSave(page)).toBeEnabled();
  await expect(settingsImpact(page)).toHaveCount(0);
  const unchanged = await (await page.request.get("/api/v1/projects/alpha/config")).json();
  expect(unchanged.revision).toBe(before.revision);
  await discardSettings(page);
});

for (const user of ["admin", "developer"]) {
 test(`pickup defaults and revision limits preserve ${user} settings authority`, async ({ page }) => {
  await openSettings(page, "alpha", user);
  const panel = page.locator("#project-settings");
  const groups = panel.locator(":scope > .setting-groups > details");
  const limits = groups.filter({ hasText: "PR/MR and review" });
  const rules = groups.filter({ hasText: "Tickets" });
  const row = limits.locator(".setting-row").filter({ has: page.getByText("Maximum revision rounds", { exact: true }) });
  await expect(row).toHaveCount(1);
  await expect(rules.getByText("Maximum revision rounds", { exact: true })).toHaveCount(0);
  await expect(row).toContainText("5");
  await expect(row).toContainText("after its first version");
  await expect(row).toContainText("AI review corrections share this number");
  await expect(row).toContainText("the revision label only gets a comment");
  const acceptance = rules.locator(".setting-row").filter({ has: page.getByText("Require ticket acceptance criteria", { exact: true }) });
  await expect(acceptance).toContainText("false");
  if (user === "developer") {
   await expect(row.getByRole("button")).toHaveCount(0);
  } else {
   await row.getByRole("button", { name: "Edit Maximum revision rounds", exact: true }).click();
   await expect(row.getByRole("spinbutton", { name: "Maximum revision rounds", exact: true })).toHaveAttribute("min", "1");
   await row.getByRole("spinbutton", { name: "Maximum revision rounds", exact: true }).fill("6");
   await expect(settingsSave(page)).toBeEnabled();
   await expect(settingsImpact(page)).toHaveCount(0);
   await discardSettings(page);
  }
 });
}

test("ticket labels stay read-only for developers in the narrow status disclosure", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openSettings(page, "alpha", "developer");
  const statuses = page.locator(".status-label-settings");
  await expect(statuses).not.toHaveAttribute("open");
  await statuses.locator("summary").click();
  await expect(statuses.locator(".setting-row")).toHaveCount(6);
  await expect(statuses.locator(".setting-row").first()).toBeVisible();
  await expect(page.getByRole("button", { name: /^Edit / })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
});

test("merged branch cleanup help applies to every forge", async ({ page }) => {
  await openSettings(page);
  const row = page.locator(".setting-row").filter({ has: page.getByText("Remove branch after human merge", { exact: true }) });
  await row.getByRole("button", { name: "Edit Remove branch after human merge", exact: true }).click();
  await expect(row).toContainText("GitHub, GitLab, Gitea and Azure DevOps Services");
  await expect(row).toContainText("published commit");
  await expect(row).toContainText("When false");
});

test("request review from edits one account per line through reviewed apply", async ({ page }) => {
  await openSettings(page);
  const before = await (await page.request.get("/api/v1/projects/alpha/config")).json();
  const row = page.locator(".setting-row").filter({ has: page.getByText("Request review from", { exact: true }) });
  await expect(row).toContainText("one account per line");
  await row.getByRole("button", { name: "Edit Request review from", exact: true }).click();
  const editor = row.getByRole("textbox", { name: "Request review from", exact: true });
  await expect(editor).toHaveValue(before.config.delivery.reviewers.join("\n"));
  await expect(editor).toHaveAttribute("rows", "6");
  expect((await editor.boundingBox())!.height).toBeGreaterThanOrEqual(144);
  await editor.fill("alice\nbob.smith");
  await settingsSave(page).click();
  const review = settingsImpact(page);
  await expect(review).toContainText("Request review from");
  await expect(review).toContainText("alice");
  await expect(review).toContainText("bob.smith");
  expect((await (await page.request.get("/api/v1/projects/alpha/config")).json()).revision).toBe(before.revision);
  await review.getByRole("button", { name: "Save changes", exact: true }).click();
  await expect(review).toHaveCount(0);
  await expect(page.locator(".settings-save-bar")).toHaveCount(0);
  expect((await (await page.request.get("/api/v1/projects/alpha/config")).json()).config.delivery.reviewers).toEqual(["alice", "bob.smith"]);
  // Restore the independent test profile using the same reviewed workflow.
  await ensureOpen(row.locator("xpath=ancestor::details[1]"));
  await row.getByRole("button", { name: "Edit Request review from", exact: true }).click();
  await editor.fill(before.config.delivery.reviewers.join("\n"));
  await settingsSave(page).click();
  await review.getByRole("button", { name: "Save changes", exact: true }).click();
  await expect(review).toHaveCount(0);
  await expect(page.locator(".settings-save-bar")).toHaveCount(0);
});

test("publication state offers draft and ready with explicit reviewed apply", async ({ page }) => {
  await openSettings(page);
  const before = await (await page.request.get("/api/v1/projects/alpha/config")).json();
  const row = page.locator(".setting-row").filter({ has: page.getByText("PR/MR state at publication", { exact: true }) });
  await expect(row).toContainText("Draft");
  await row.getByRole("button", { name: "Edit PR/MR state at publication", exact: true }).click();
  const editor = row.getByRole("combobox");
  await expect(editor.getByRole("option", { name: "Draft", exact: true })).toHaveAttribute("value", "true");
  await editor.selectOption({ label: "Ready for review" });
  await settingsSave(page).click();
  const review = settingsImpact(page);
  await expect(review).toContainText("Draft");
  await expect(review).toContainText("Ready for review");
  await expect(row).toContainText("human publication approval");
  expect((await (await page.request.get("/api/v1/projects/alpha/config")).json()).revision).toBe(before.revision);
  await review.getByRole("button", { name: "Save changes", exact: true }).click();
  await expect(review).toHaveCount(0);
  await expect(page.locator(".settings-save-bar")).toHaveCount(0);
  await expect(row.locator("code")).toHaveText("Ready for review");
  expect((await (await page.request.get("/api/v1/projects/alpha/config")).json()).config.delivery.draft).toBe(false);
  // Restore the independent test profile through the same reviewed UI.
  await ensureOpen(row.locator("xpath=ancestor::details[1]"));
  await row.getByRole("button", { name: "Edit PR/MR state at publication", exact: true }).click();
  await row.getByRole("combobox").selectOption({ label: "Draft" });
  await settingsSave(page).click();
  await review.getByRole("button", { name: "Save changes", exact: true }).click();
  await expect(row.locator("code")).toHaveText("Draft");
});

test("purpose guidance, correction and important confirmation preserve unsaved drafts", async ({ page }) => {
  await openSettings(page);
  for (const category of ["Repository", "Tickets", "Implementation", "PR/MR and review", "Statistics", "Technical details"]) await expect(page.locator("#project-settings > .setting-groups > details > summary").filter({ hasText: category })).toBeVisible();
  const before = await (await page.request.get("/api/v1/projects/alpha/config")).json();
  await page.getByRole("button", { name: "Edit Repository owner and name", exact: true }).click();
  const editor = page.locator(".setting-editor");
  await expect(editor.getByRole("textbox")).toHaveAttribute("aria-describedby", "help-platform.repo");
  await editor.getByRole("textbox").fill("");
  await settingsSave(page).click();
  await expect(page.getByRole("alert")).toContainText("invalid");
  await expect(editor.getByRole("textbox")).toHaveValue("");
  await editor.getByRole("textbox").fill("offline/reviewed-repository");
  await settingsSave(page).click();
  const review = settingsImpact(page);
  await expect(review.getByRole("button",{name:"Keep editing",exact:true})).toBeFocused();
  await expect(review).toContainText("alpha");
  await expect(review).toContainText(String(before.config.platform.repo));
  await expect(review).toContainText("offline/reviewed-repository");
  expect((await (await page.request.get("/api/v1/projects/alpha/config")).json()).revision).toBe(before.revision);
  expect(await (await page.request.get("/api/v1/projects/alpha/config/pending")).json()).toBeNull();
  await review.getByRole("button",{name:"Keep editing",exact:true}).click();
  await expect(editor.getByRole("textbox")).toHaveValue("offline/reviewed-repository");
  await expect(settingsSave(page)).toBeFocused();
  await discardSettings(page);
  await expect(review).toHaveCount(0);
  await expect(page.locator(".settings-save-bar")).toHaveCount(0);
  expect((await (await page.request.get("/api/v1/projects/alpha/config")).json()).revision).toBe(before.revision);
});

test("server blocked apply preserves editable drafts and active configuration", async ({ page }) => {
  await openSettings(page);
  const before = await (await page.request.get("/api/v1/projects/alpha/config")).json();
  const value=before.config.budgets.max_iterations+1;
  await page.getByRole("button", { name: "Edit Maximum executor launches per job", exact: true }).click();
  const editor = page.locator(".setting-editor");
  await editor.getByRole("spinbutton").fill(String(value));
  await settingsSave(page).click();
  await expect(settingsImpact(page)).toBeVisible();
  await page.route("**/config/apply", async route => {
    const pending = await (await page.request.get("/api/v1/projects/alpha/config/pending")).json();
    expect(route.request().postDataJSON()).toEqual({ candidate_revision: pending.candidate_revision, base_revision: pending.base_revision });
    return route.fulfill({ status: 409, json: { detail: { code: "project_has_active_work" } } });
  });
  await settingsImpact(page).getByRole("button", { name: "Save changes", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Pause pickup");
  await expect(settingsImpact(page)).toHaveCount(0);
  await expect(editor.getByRole("spinbutton")).toHaveValue(String(value));
  await expect(settingsSave(page)).toBeEnabled();
  expect((await (await page.request.get("/api/v1/projects/alpha/config")).json()).revision).toBe(before.revision);
  await discardSettings(page);
});

test("an in-flight Save blocks navigation and sends one preview", async ({ page }) => {
  await openSettings(page);
  const url=page.url();
  let release!: () => void;
  const held = new Promise<void>(resolve => { release = resolve; });
  let count = 0;
  await page.route("**/config/preview", async route => {
    count += 1;
    const response = await route.fetch();
    await held;
    await route.fulfill({ response });
  });
  await page.getByRole("button", { name: "Edit Maximum executor launches per job", exact: true }).click();
  await page.locator(".setting-editor").getByRole("spinbutton").fill("13");
  await settingsSave(page).click();
  await expect(page.locator(".settings-save-bar button.primary")).toBeDisabled();
  await page.getByRole("navigation", { name: "Primary navigation", exact: true }).getByRole("link", { name: "Projects", exact: true }).click();
  await expect(page).toHaveURL(url);
  release();
  await expect(settingsImpact(page)).toBeVisible();
  expect(count).toBe(1);
  await discardSettings(page);
});

test("Dev redacted purpose view remains read-only at 390px in both themes", async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openSettings(page, "alpha", "developer");
  await expect(page.getByRole("button", { name: /^Edit / })).toHaveCount(0);
  expect(await page.locator("#project-settings").innerText()).not.toContain("Job cost cap");
  await page.locator("#project-settings > .setting-groups > details > summary").first().focus();
  await page.keyboard.press("Space");
  await page.keyboard.press("Space");
  const projects = await (await page.request.get("/api/v1/projects")).json();
  const id = projects.find((item: { name: string }) => item.name === "alpha").id;
  for (const theme of ["light", "dark"]) {
    await page.getByRole("button", { name: /Menu/ }).click();
    await page.getByRole("navigation", { name: "Primary navigation", exact: true }).getByRole("link", { name: "My account", exact: true }).click();
    await page.getByLabel("Theme", { exact: true }).selectOption(theme);
    await page.goto(`/projects/${id}/configuration`);
    await expect(page.locator("#project-settings")).toBeVisible();
    await page.locator("#project-settings").scrollIntoViewIfNeeded();
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
    await page.screenshot({ path: info.outputPath(`settings-${theme}-390.png`), fullPage: false });
  }
});


for (const locale of ["fr", "de", "ro", "en"] as const) {
test(`purpose guidance and single-setting flow preserve locale ${locale}`, async ({ page }) => {
  await openSettings(page);
  const projects = await (await page.request.get("/api/v1/projects")).json();
  const id = projects.find((item: { name: string }) => item.name === "alpha").id;
  const expected = { en: "Repository", fr: "Dépôt", de: "Repository", ro: "Repository" };
  const implementationNames = {
    en: ["Active job limit", "Maximum executor launches per job", "Active work time limit (seconds)"],
    fr: ["Limite de tâches actives", "Nombre maximal de lancements de l’exécuteur par tâche", "Limite de temps de travail actif (secondes)"],
    de: ["Limit aktiver Aufträge", "Maximale Executor-Starts je Auftrag", "Zeitlimit für aktive Arbeit (Sekunden)"],
    ro: ["Limita lucrărilor active", "Numărul maxim de lansări ale executorului per lucrare", "Limita timpului de lucru activ (secunde)"],
  };
  const labelNames = {
    en: ["Ready for pickup label", "Clarification answered label", "Status labels"],
    fr: ["Étiquette de disponibilité pour la prise en charge", "Étiquette de réponse à une clarification", "Étiquettes de statut"],
    de: ["Label für aufnahmebereite Tickets", "Label für beantwortete Rückfragen", "Statuslabels"],
    ro: ["Eticheta pentru preluare", "Eticheta de răspuns la clarificări", "Etichete de stare"],
  };
    await page.goto("/account");
    const saved = page.waitForResponse(response => response.url().endsWith("/me/preferences") && response.request().method() !== "GET");
    await page.locator(".form-stack select").first().selectOption(locale);
    await saved;
    await page.goto(`/projects/${id}/configuration`);
    await expect(page.locator("#project-settings > .setting-groups > details > summary").first()).toContainText(expected[locale]);
    await page.locator("#project-settings > .setting-groups > details > summary").first().click();
    await expect(page.locator(".setting-essential").first()).toBeVisible();
    await expect(page.locator('[id="setting-worktree.branch_template"] strong')).toHaveText(branchNamingCopy[locale].template);
    await expect(page.locator('[id="setting-worktree.branch_rule"] strong')).toHaveText(branchNamingCopy[locale].rule);
    const agent = page.locator('[data-setting-purpose="executor"]');
    await agent.locator(":scope > summary").click();
    await expect(agent.locator('[id="setting-executor.default"]')).toHaveCount(0);
    await expect(agent.locator('[id="setting-executor.model"] strong')).toHaveText(agentSettingsCopy[locale].model);
    await expect(agent.locator('[id="setting-executor.thinking"] strong')).toHaveText(({ en: "Reasoning effort", fr: "Effort de raisonnement", de: "Denkaufwand", ro: "Efort de raționament" })[locale]);
    await agent.locator('[data-setting-topic="authentication"] > summary').click();
    await expect(agent.locator('[id="setting-executor.env_keys"] strong')).toHaveText(agentSettingsCopy[locale].variables);
    const ci = page.locator('[id="setting-review.on_pipeline_failure"]');
    await expect(ci.locator("strong")).toHaveText(pipelineFailureCopy[locale].label);
    await expect(ci.locator("code")).toHaveText(pipelineFailureCopy[locale].revise);
    const database = page.locator('[id="setting-metrics.db_path"]');
    await expect(database.locator("strong")).toHaveText(statisticsDatabaseCopy[locale].label);
    await expect(database.getByRole("button")).toHaveCount(0);
    await expect(page.locator('[id="setting-metrics.export_jsonl"], [id="setting-metrics.html_out"]')).toHaveCount(0);
    await expect(page.getByRole("region", { name: branchNamingCopy[locale].preview })).toContainText(branchNamingCopy[locale].noRule);
    const statuses = page.locator(".status-label-settings");
    const rules = page.locator("#project-settings > .setting-groups > details").filter({ has: statuses });
    await rules.locator("summary").first().click();
    await expect(page.getByText(labelNames[locale][0], { exact: true })).toBeVisible();
    await expect(page.getByText(labelNames[locale][1], { exact: true })).not.toBeVisible();
    await expect(statuses.locator("summary")).toContainText(labelNames[locale][2]);
    await expect(statuses).not.toHaveAttribute("open");
    await statuses.locator("summary").click();
    await expect(statuses.locator(".setting-row")).toHaveCount(6);
    await expect(statuses.locator(".setting-row").first()).toBeVisible();
    await expect(page.getByText(labelNames[locale][1], { exact: true })).toBeVisible();
    await expect(page.locator('[id="setting-polling.mode"], [id="help-polling.mode"]')).toHaveCount(0);
    const implementation = page.locator('[data-setting-purpose="implementation"]');
    await implementation.locator("summary").first().click();
    for (const key of ["clarification.answer_timeout", "clarification.max_rounds", "recovery.max_stage_failures", "recovery.max_transient_retries", "recovery.retry_backoff_seconds", "diagnosis.enabled", "workflow.stage_timeout_overrides"]) {
      await expect(implementation.locator(`[id="setting-${key}"] strong`)).toHaveText(implementationLabels[locale][key]);
    }
    for (const [index, key] of ["polling.max_concurrent_runs", "budgets.max_iterations", "budgets.max_wall_clock_seconds"].entries()) {
      const row = implementation.locator(`[id="setting-${key}"]`);
      await expect(row.locator("strong")).toHaveText(implementationNames[locale][index]);
      await expect(row.getByRole("button")).toHaveAccessibleName(new RegExp(implementationNames[locale][index].replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
    }
    const launchRow = implementation.locator('[id="setting-budgets.max_iterations"]');
    await launchRow.getByRole("button").click();
    const editor = launchRow.locator(".setting-editor");
    await expect(editor.getByRole("spinbutton")).toHaveAccessibleName(implementationNames[locale][1]);
    const active = await (await page.request.get(`/api/v1/projects/${id}/config`)).json();
    await editor.getByRole("spinbutton").fill(String(active.config.budgets.max_iterations + 1));
    await settingsSave(page,locale).click();
    await expect(settingsImpact(page)).toContainText(implementationNames[locale][1]);
    expect((await (await page.request.get(`/api/v1/projects/${id}/config`)).json()).revision).toBe(active.revision);
    await discardSettings(page,locale);
});
}


test("unpaused identity candidate is blocked in the browser without an apply request", async ({ page }) => {
  await page.route("**/api/v1/projects", async route => {
    const response = await route.fetch();
    const items = await response.json();
    for (const item of items) if (item.name === "alpha") { item.paused = false; item.pickup_state = "active"; }
    await route.fulfill({ response, json: items });
  });
  await openSettings(page);
  await page.getByRole("button", { name: "Edit Repository owner and name", exact: true }).click();
  await page.locator(".setting-editor").getByRole("textbox").fill("offline/paused-required");
  await settingsSave(page).click();
  const review = settingsImpact(page);
  await expect(review).toBeVisible();
  await expect(review.getByRole("button", { name: "Save changes", exact: true })).toBeDisabled();
  await expect(review).toContainText(settingsSaveCopy.en.pause);
  await discardSettings(page);
});

test("settings background reads pause for edits and ignore a delayed invalid response", async ({ page }) => {
  await page.clock.install();
  await openSettings(page);
  const path = "**/api/v1/projects/*/config";
  const config = await (await page.request.get("/api/v1/projects/alpha/config")).json();
  let reads = 0;
  let release = () => {};
  const delayed = new Promise<void>(resolve => { release = resolve; });
  await page.route(path, async route => {
    if (++reads === 1) {
      await delayed;
      return route.fulfill({ json: {} });
    }
    return route.fulfill({ json: { ...config, config: { ...config.config,
      budgets: { ...config.config.budgets, max_iterations: 19 } } } });
  });
  const tick = () => page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  const edit = page.getByRole("button", { name: "Edit Maximum executor launches per job", exact: true });
  // The clock jumps below reach the time limit of a project list that is still loading.
  const listed = page.waitForResponse("**/api/v1/projects");
  await tick();
  try {
    await expect.poll(() => reads).toBe(1);
    await listed;
    await edit.click();
    const input = page.locator(".setting-editor").getByRole("spinbutton");
    await input.fill("17");
    const response = page.waitForResponse(response => response.url().endsWith("/config"));
    release();
    await response;
    await page.clock.fastForward(15000);
    await tick();
    await expect(input).toHaveValue("17");
    await expect(settingsSave(page)).toBeEnabled();
    expect(reads).toBe(1);
    await discardSettings(page);
    await page.clock.fastForward(15000);
    await expect(page.locator('[id="setting-budgets.max_iterations"] .setting-control > code')).toHaveText("19");
    expect(reads).toBe(2);
  } finally { release(); }
});

test("settings background keeps unsaved prices and credentials on the original model", async ({ page }) => {
  await page.clock.install();
  let release = () => {};
  const delayed = new Promise<void>(resolve => { release = resolve; });
  let priceReads = 0;
  let savedModel = "";
  let malformedRates = false;
  const price = { id: 1, executor: "pi", model: "", effective_from: "2026-01-01",
    input_usd_per_million: "1.25", output_usd_per_million: "2" };
  await page.route("**/api/v1/projects/*/prices", async route => {
    if (route.request().method() === "POST") {
      savedModel = route.request().postDataJSON().model;
      return route.fulfill({ json: { ...price, model: savedModel } });
    }
    const snapshot = malformedRates ? { length: 1 } : savedModel ? [{ ...price, model: savedModel }] : [];
    if (++priceReads === 1) await delayed;
    return route.fulfill({ json: snapshot });
  });
  try {
    await openSettings(page);
    const current = await (await page.request.get("/api/v1/projects/alpha/config")).json();
    const model = current.config.executor.model;
    const prices = page.locator(".executor-prices");
    const auth = page.locator('[data-setting-topic="authentication"]');
    await auth.locator("summary").click();
    const key = auth.getByLabel("API key", { exact: true });
    await key.fill("offline-key-draft");
    const form = prices.locator("form");
    await form.locator('[name="input_usd_per_million"]').fill("1.25");
    await form.locator('[name="output_usd_per_million"]').fill("2");
    let reads = 0;
    const next = { ...current, revision: "b".repeat(64), model_connection: null,
      config: { ...current.config, executor: { ...current.config.executor, model: "updated-model" } } };
    await page.route("**/api/v1/projects/*/config", route => { reads += 1; return route.fulfill({ json: next }); });
    const tick = () => page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await tick();
    await expect(key).toHaveValue("offline-key-draft");
    await key.clear();
    await tick();
    await expect(form.locator('[name="model"]')).toHaveValue(model);
    expect(reads).toBe(0);
    await form.getByRole("button", { name: "Save", exact: true }).click();
    await expect(prices.locator("tbody")).toContainText(model);
    expect(savedModel).toBe(model);
    const initialRates = page.waitForResponse(response => response.url().endsWith("/prices"));
    release();
    await (await initialRates).finished();
    await expect(prices.locator("tbody")).toContainText(model);
    malformedRates = true;
    await page.clock.fastForward(15000);
    await expect(form.locator('[name="model"]')).toHaveValue("updated-model");
    await expect(prices.locator("tbody")).toHaveCount(0);
  } finally { release(); }
});

test("settings background restores a prepared edit with a newer saved revision", async ({ page }) => {
  await page.clock.install();
  await openSettings(page);
  const current = await (await page.request.get("/api/v1/projects/alpha/config")).json();
  const session = await (await page.request.get("/api/v1/me")).json();
  const preview = await configurationResponse(await page.request.post("/api/v1/projects/alpha/config/preview", {
    headers: { "X-CSRF-Token": session.csrf },
    data: { key: "settings.batch", revision: current.revision, value: JSON.stringify([{ key: "budgets.max_iterations", value: "23" }]) },
  }), page.request);
  expect(preview.ok()).toBe(true);
  const candidate = await preview.json();
  const next = { ...current, revision: "b".repeat(64), model_connection: null };
  await page.route("**/api/v1/projects/*/config", route => route.fulfill({ json: next }));
  await page.route("**/api/v1/projects/*/config/pending", route => route.fulfill({ json: { ...candidate, base_revision: next.revision } }));
  await page.clock.fastForward(15000);
  await expect(page.locator('[id="setting-budgets.max_iterations"]').getByRole("spinbutton")).toHaveValue("23");
  await expect(settingsSave(page)).toBeEnabled();
});

test("stale Save and malformed restored candidate fail closed while retaining edits", async ({ page }) => {
  await openSettings(page);
  await page.getByRole("button", { name: "Edit Maximum executor launches per job", exact: true }).click();
  const input=page.locator(".setting-editor").getByRole("spinbutton");
  await input.fill("17");
  await page.route("**/config/preview",route=>route.fulfill({status:409,json:{detail:{code:"stale_config_revision"}}}));
  await settingsSave(page).click();
  await expect(page.getByRole("alert").first()).toBeVisible();
  await expect(input).toHaveValue("17");
  await expect(settingsSave(page)).toBeDisabled();
  await expect(settingsImpact(page)).toHaveCount(0);
  await page.unroute("**/config/preview");
  await page.route("**/projects/*/config/pending", async route => {
    if (route.request().method() !== "GET") return route.continue();
    await route.fulfill({json:{candidate_revision:"broken"}});
  });
  // Discarding the stale draft reloads configuration. Intercept that read before
  // starting it; a visibility event during an in-flight reload can be coalesced.
  await page.locator(".settings-save-bar").getByRole("button", {name:"Discard changes",exact:true}).click();
  await expect(page.locator("#project-settings")).toContainText("could not be verified");
  await expect(page.locator(".settings-save-bar")).toContainText("could not be verified");
  const implementation = page.locator('[data-setting-purpose="implementation"]');
  if (await implementation.getAttribute("open") === null) await implementation.locator("summary").first().click();
  await expect(page.getByRole("button", { name: "Edit Maximum executor launches per job", exact: true })).toBeDisabled();
  await page.unroute("**/projects/*/config/pending");
  await discardSettings(page);
  await expect(page.getByRole("button", { name: "Edit Maximum executor launches per job", exact: true })).toBeEnabled();
});


for (const user of ["admin", "developer"]) {
 test(`project settings keep defaults and single guidance for ${user}`, async ({ page }) => {
  await openSettings(page, "alpha", user);
  const panel = page.locator("#project-settings");
  const projects = await (await page.request.get("/api/v1/projects")).json();
  const identity = projects.find((item: {name:string}) => item.name === "alpha").id;
  const configuration = await (await page.request.get(`/api/v1/projects/${identity}/config`)).json();
  await expect(panel.locator('[id="help-state.channel"]')).toHaveCount(0);
  await expect(panel.getByText("State reporting channel", {exact:true})).toHaveCount(0);
  const stateFolder = panel.locator(".setting-row").filter({has:page.getByText("Durable job state folder", {exact:true})});
  await expect(stateFolder).toBeVisible();
  await expect(stateFolder).toContainText(configuration.config.state.store_root);
  await expect(stateFolder.getByRole("button")).toHaveCount(0);
  const shown = configuration.settings.filter((s:{key:string}) => settingVisible(s.key, false)
    && connectionRowVisible(s.key, configuration.config.executor.provider)
    && switchedRowVisible(s.key, control => settingValue(configuration.config, control)));
  await expect(panel.locator(".setting-row[id]")).toHaveCount(shown.length);
  await expect(panel.locator(".setting-actions details")).toHaveCount(0);
  await expect(panel.getByRole("checkbox")).toHaveCount(0);
  await expect(panel.locator(".setting-row[id] .setting-essential")).toHaveCount(shown.length);
  expect((await (await page.request.get(`/api/v1/projects/${identity}/config`)).json()).revision).toBe(configuration.revision);
  await expect(panel.locator(".setting-badge").filter({hasText:"Default"}).first()).toBeVisible();
  await expect(panel.getByRole("heading", {name:"Audit retention",exact:true})).toHaveCount(0);
  if (user === "developer") await expect(panel.getByRole("button")).toHaveCount(0);
  else {
   const row = panel.locator(".setting-row").filter({has:page.getByText("Repository owner and name", {exact:true})});
   const heading = row.locator(".setting-value-heading");
   await expect(heading.getByRole("button", {name:"Edit Repository owner and name",exact:true})).toBeVisible();
   await expect(row.locator(".setting-actions")).toHaveCount(0);
   for (const width of [1280, 390]) {
    await page.setViewportSize({width,height:844});
    const description = await row.locator(":scope > div").nth(0).boundingBox();
    const value = await row.locator(":scope > div").nth(1).boundingBox();
    if(width===1280) expect(description!.width/value!.width).toBeCloseTo(1.5,1);
    else expect(Math.abs(description!.width-value!.width)).toBeLessThan(2);
    if (width === 1280) expect(value!.x - description!.x - description!.width).toBeGreaterThanOrEqual(24);
    else expect(Math.abs(description!.x - value!.x)).toBeLessThan(2);
    const label = await heading.locator("small").boundingBox();
    const edit = await heading.getByRole("button").boundingBox();
    expect(Math.abs(label!.y + label!.height / 2 - edit!.y - edit!.height / 2)).toBeLessThan(3);
    expect(edit!.x).toBeGreaterThan(label!.x);
   }
   await heading.getByRole("button").click();
   await expect(row.getByRole("textbox", {name:"Repository owner and name",exact:true})).toBeVisible();
   await row.getByRole("button", {name:"Cancel",exact:true}).click();
   await expect(heading.getByRole("button")).toBeVisible();
   await page.goto("/admin/status");
   await expect(page.locator(".audit-policy-form")).toBeVisible();
  }
 });
}


test("administrators choose the executor image in Agent and model through review", async ({ page }) => {
  await openSettings(page);
  const before = await (await page.request.get("/api/v1/projects/alpha/config")).json();
  const agent = page.locator("#project-settings > .setting-groups > details").filter({ has: page.locator("summary").filter({ hasText: /^Agent and model / }) });
  for (const key of ["execution.backend", "container.runtime", "container.image"]) await expect(agent.locator(`[id="setting-${key}"]`)).toHaveCount(1);
  // A container project shows no local-account rows.
  await expect(agent.locator('[id="setting-local.home"]')).toHaveCount(0);
  const row = agent.locator('[id="setting-container.image"]');
  await row.getByRole("button", { name: "Edit Agent container image", exact: true }).click();
  // With suggestions the field is a combobox, so match it by its label instead of its role.
  const input = row.getByLabel("Agent container image", { exact: true });
  await expect(input).toHaveAttribute("list", "setting-image-options");
  await expect(row.locator("#setting-image-options option")).toHaveCount(3);
  await input.fill("missing-image:1");
  await expect(row.getByText(/not on the ADORE server/)).toBeVisible();
  await input.fill("adore-executor-base:pi-0.87.1");
  await expect(row.getByText(/not on the ADORE server/)).toHaveCount(0);
  await settingsSave(page).click();
  const review = settingsImpact(page);
  await expect(review).toContainText("adore-executor-base:pi-0.87.1");
  await expect(review.getByText(/managed externally|prepared externally/)).toHaveCount(0);
  await discardSettings(page);
  await expect(review).toHaveCount(0);
  await expect(page.locator(".settings-save-bar")).toHaveCount(0);
  expect((await (await page.request.get("/api/v1/projects/alpha/config")).json()).revision).toBe(before.revision);
});

test("internet access for the agent is off by default and warns before it is switched on", async ({ page }) => {
  await openSettings(page);
  const before = await (await page.request.get("/api/v1/projects/alpha/config")).json();
  expect(before.config.executor.internet).toBe(false);
  const agent = page.locator("#project-settings > .setting-groups > details").filter({ has: page.locator("summary").filter({ hasText: /^Agent and model / }) });
  const row = agent.locator('[id="setting-executor.internet"]');
  await expect(row.locator("strong").first()).toHaveText(internetCopy.en.internet);
  await expect(row.locator("code")).toHaveText("Off");
  await expect(row.getByText(internetCopy.en.internetWarning)).toHaveCount(0);
  await expect(agent.locator('[id="setting-executor.web.search"] code')).toHaveText("Exa (no key)");
  await row.getByRole("button", { name: `Edit ${internetCopy.en.internet}`, exact: true }).click();
  await row.getByRole("combobox").selectOption({ label: "On" });
  await expect(row.getByText(internetCopy.en.internetWarning)).toBeVisible();
  await settingsSave(page).click();
  const review = settingsImpact(page);
  await expect(review.getByText(internetCopy.en.internetWarning)).toBeVisible();
  await discardSettings(page);
  await expect(review).toHaveCount(0);
  await expect(page.locator(".settings-save-bar")).toHaveCount(0);
  expect((await (await page.request.get("/api/v1/projects/alpha/config")).json()).revision).toBe(before.revision);
});

test("a server-installed project shows the internet switch as not enforced", async ({ page }) => {
  await page.route(/\/api\/v1\/projects\/[^/]+\/config(\?.*)?$/, async route => {
    if (route.request().method() !== "GET") return route.continue();
    const response = await route.fetch();
    const body = await response.json();
    body.config.execution.backend = "local";
    await route.fulfill({ response, json: body });
  });
  await openSettings(page);
  const row = page.locator('[id="setting-executor.internet"]');
  await expect(row.getByText(internetCopy.en.internetLocal)).toBeVisible();
  await expect(row.getByText(internetCopy.en.internetWarning)).toHaveCount(0);
});

test("administrators create the missing ADORE labels from Repository settings", async ({ page }) => {
  await openSettings(page);
  const labels = page.locator(".forge-labels");
  await labels.getByRole("button", { name: "Create missing labels", exact: true }).click();
  const report = labels.getByRole("status");
  await expect(report).toContainText("Already in the repository (1)");
  await expect(report).toContainText("agent-ready");
  await expect(report).toContainText("agent-working");
});

test("environment recipe selection is external", async ({page}) => {
  await openSettings(page);
  await expect(page.getByRole("button",{name:"Edit Reviewed preparation recipe",exact:true})).toHaveCount(0);
  await expect(page.locator(".project-image")).toHaveCount(0);
});

for (const user of ["admin", "developer"]) {
 test(`Git flow categories, branch reference and topic disclosures preserve ${user} authority`, async ({page}) => {
  await openSettings(page, "alpha", user);
  const panel = page.locator("#project-settings");
  const groups = panel.locator(":scope > .setting-groups > details");
  expect(await groups.locator(":scope > summary").allTextContents()).toEqual([
   expect.stringMatching(/^Repository /), expect.stringMatching(/^Tickets /), expect.stringMatching(/^Implementation /),
   expect.stringMatching(/^PR\/MR and review /), expect.stringMatching(/^Statistics /), expect.stringMatching(/^Agent and model /), expect.stringMatching(/^Technical details /),
  ]);
  const before = await (await page.request.get("/api/v1/projects/alpha/config")).json();
  expect(before.config.polling.mode).toBe("loop");
  const category = (name:string) => groups.filter({has: page.locator(`summary`).filter({hasText: new RegExp(`^${name} \\(`)})});
  const placements = {
   Repository: ["platform.repo", "agent.email", "delivery.target_branch", "worktree.branch_template", "worktree.branch_rule"],
   Tickets: ["labels.control.hold", "labels.control.exclude", "polling.poll_interval_seconds", "polling.poll_jitter_seconds", "polling.poll_backoff", "readiness.require_acceptance_criteria"],
   Implementation: ["budgets.max_cost_usd", "polling.max_concurrent_runs", "delivery.publish_checkpoints", "clarification.max_rounds", "recovery.max_stage_failures"],
   "PR/MR and review": ["review.max_review_rounds", "review.revise_label", "delivery.reviewers"],
   Statistics: ["metrics.enabled", "metrics.capture_tokens", "metrics.db_path"],
   "Agent and model": ["executor.model", "executor.env_keys", "executor.questions_file", "execution.backend", "container.runtime", "container.image"],
   "Technical details": ["state.store_root", "agent.slug", "worktree.repo_path", "worktree.root", "workflow.aegis_python"],
  };
  for (const [name, keys] of Object.entries(placements)) for (const key of keys) {
   if (user === "developer" && key === "budgets.max_cost_usd") continue;
   await expect(category(name).locator(`[id="setting-${key}"]`)).toHaveCount(1);
   await expect(panel.locator(`[id="setting-${key}"]`)).toHaveCount(1);
  }
  await expect(panel.locator('[id="setting-polling.mode"], [id="help-polling.mode"]')).toHaveCount(0);
  expect((await (await page.request.get("/api/v1/projects/alpha/config")).json()).config.polling.mode).toBe(before.config.polling.mode);
  for (const key of ["review.trigger", "clarification.timeout_state", "reconcile.on_ticket_closed", "labels.selection.type_feature", "execution.preparation", "container.uv_cache_volume", "local.home"]) await expect(panel.locator(`[id="help-${key}"]`)).toHaveCount(0);
  for (const key of ["worktree.repo_path", "worktree.root", "agent.slug", "workflow.aegis_python"]) await expect(panel.locator(`[id="setting-${key}"]`).getByRole("button")).toHaveCount(0);
  for (const key of ["metrics.export_jsonl", "metrics.html_out"]) await expect(panel.locator(`[id="setting-${key}"]`)).toHaveCount(0);
  const database = panel.locator('[id="setting-metrics.db_path"]');
  await expect(database.locator("strong")).toHaveText("Statistics database file");
  await expect(database.getByRole("button")).toHaveCount(0);
  for (const topic of ["clarification", "recovery", "stageLimits", "statisticsFiles"]) {
   const disclosure = panel.locator(`[data-setting-topic="${topic}"]`);
   await expect(disclosure).not.toHaveAttribute("open");
   await disclosure.locator(":scope > summary").click();
   await expect(disclosure.locator(".setting-row").first()).toBeVisible();
  }
  const repository = category("Repository");
  const technical = category("Technical details");
  await technical.locator(":scope > summary").click();
  await expect(technical).toContainText("Configured externally in the project's TOML file on the ADORE server.");
  await expect(technical).toContainText("Changing a path does not move existing job state");
  await expect(technical.getByRole("button", {name: /^Edit /})).toHaveCount(0);
  const reference = category("PR/MR and review").locator(".setting-reference");
  const adjacent = category("PR/MR and review").locator('[id="setting-delivery.approval_label"]');
  await expect(reference.locator("strong")).toHaveText("Integration branch");
  const geometry = async () => reference.evaluate((element) => {
   const other = document.getElementById("setting-delivery.approval_label")!;
   const value = element.querySelector("code")!;
   const compare = other.querySelector("code")!;
   return { left: element.querySelector(".setting-control")!.getBoundingClientRect().left, otherLeft: other.querySelector(".setting-control")!.getBoundingClientRect().left,
    font: getComputedStyle(value).fontSize, otherFont: getComputedStyle(compare).fontSize,
    width: document.documentElement.scrollWidth, viewport: window.innerWidth };
  });
  await expect(adjacent).toBeVisible();
  for (const width of [1280, 390]) {
   await page.setViewportSize({width,height:900});
   const result = await geometry();
   expect(Math.abs(result.left-result.otherLeft)).toBeLessThan(2);
   expect(result.font).toBe(result.otherFont);
   expect(result.width).toBeLessThanOrEqual(result.viewport);
  }
  await page.setViewportSize({width:1280,height:900});
  await expect(reference.getByRole("button")).toHaveCount(0);
  if (user === "admin") await category("PR/MR and review").screenshot({path:test.info().outputPath("review-settings.png")});
  await repository.locator(":scope > summary").click();
  await expect(repository).not.toHaveAttribute("open");
  await category("PR/MR and review").getByRole("link", {name:"View in Repository",exact:true}).click();
  await expect(repository).toHaveAttribute("open", "");
  await expect(panel.locator('[id="setting-delivery.target_branch"]')).toBeFocused();
  expect((await (await page.request.get("/api/v1/projects/alpha/config")).json()).revision).toBe(before.revision);
  if (user === "developer") {
   await expect(panel.getByRole("button")).toHaveCount(0);
   await expect(panel.locator('[id="setting-budgets.max_cost_usd"]')).toHaveCount(0);
  } else await expect(panel.getByRole("button", {name:"Edit Target branch",exact:true})).toHaveCount(1);
 });
}

test("failed CI action uses human names in values, options and candidate review", async ({page}) => {
 await openSettings(page);
 const row = page.locator('[id="setting-review.on_pipeline_failure"]');
 const copy = pipelineFailureCopy.en;
 await expect(row.locator("strong")).toHaveText(copy.label);
 await expect(row.locator("code")).toHaveText(copy.revise);
 await expect(row).toContainText(`ADORE default: ${copy.revise}`);
 await row.getByRole("button", {name:`Edit ${copy.label}`,exact:true}).click();
 const select = row.getByRole("combobox", {name:copy.label,exact:true});
 expect(await select.locator("option").allTextContents()).toEqual([copy.revise,copy.notify,copy.ignore]);
 await select.selectOption("notify");
 await settingsSave(page).click();
 const review = settingsImpact(page);
 await expect(review).toContainText(copy.label);
 await expect(review).toContainText(copy.revise);
 await expect(review).toContainText(copy.notify);
 const candidate = await (await page.request.get("/api/v1/projects/alpha/config/pending")).json();
 expect(candidate).toBeNull();
 await discardSettings(page);
});


for (const setting of ["clarification.answer_timeout", "clarification.max_rounds", "recovery.retry_backoff_seconds", "workflow.stage_timeout_overrides"] as const) {
test(`typed Implementation control reviews and applies ${setting}`, async ({page}) => {
 await openSettings(page);
 const before = await (await page.request.get("/api/v1/projects/alpha/config")).json();
 const topic = (name:string) => page.locator(`[data-setting-topic="${name}"]`);
 const row = (key:string) => page.locator(`[id="setting-${key}"]`);
 const show = async (name:string) => {
  const group = page.locator('[data-setting-purpose="implementation"]');
  if (await group.getAttribute("open") === null) await group.locator(":scope > summary").click();
  if (await topic(name).getAttribute("open") === null) await topic(name).locator(":scope > summary").click();
 };
 const apply = async (key:string) => {
  await saveSettings(page,key==="workflow.stage_timeout_overrides");
 };
 if (setting === "clarification.answer_timeout") {
 await show("clarification");
 const answer = row("clarification.answer_timeout");
 await answer.getByRole("button").click();
 expect((await answer.getByRole("spinbutton").boundingBox())!.height).toBeLessThanOrEqual(60);
 await answer.getByRole("spinbutton").fill("");
 await answer.getByRole("combobox", {name:"Time unit",exact:true}).selectOption("d");
 await expect(settingsSave(page)).toBeDisabled();
 await answer.getByRole("spinbutton").fill("12");
 await answer.getByRole("combobox", {name:"Time unit",exact:true}).selectOption("h");
 await apply("clarification.answer_timeout");
 }
 else if (setting === "clarification.max_rounds") {
 await show("clarification");
 await row("clarification.max_rounds").getByRole("button").click();
 await row("clarification.max_rounds").getByRole("spinbutton").fill("5");
 await apply("clarification.max_rounds");
 }
 else if (setting === "recovery.retry_backoff_seconds") {
 await show("recovery");
 const retry = row("recovery.retry_backoff_seconds");
 await retry.getByRole("button").click();
 await expect(retry.getByRole("textbox")).toHaveAttribute("rows","6");
 await retry.getByRole("textbox").fill("5\n-1");
 await expect(settingsSave(page)).toBeDisabled();
 await retry.getByRole("textbox").fill("0\n10\n45");
 await apply("recovery.retry_backoff_seconds");
 }
 else if (setting === "workflow.stage_timeout_overrides") {
 await page.setViewportSize({width:390,height:844});
 await show("stageLimits");
 const stages = row("workflow.stage_timeout_overrides");
 await stages.getByRole("button").click();
 await expect(stages.getByRole("combobox")).toHaveCount(5);
 for (const width of [1280,390]) {
  await page.setViewportSize({width,height:844});
  for (const control of await stages.getByRole("combobox").all()) expect((await control.boundingBox())!.height).toBeLessThanOrEqual(60);
  expect(await page.evaluate(() => document.documentElement.scrollWidth-innerWidth)).toBeLessThanOrEqual(1);
 }

 await stages.getByRole("combobox", {name:"Implementation",exact:true}).selectOption("custom");
 await stages.getByRole("spinbutton", {name:"Implementation Seconds",exact:true}).fill("0");
 await expect(settingsSave(page)).toBeDisabled();
 await stages.getByRole("spinbutton", {name:"Implementation Seconds",exact:true}).fill("5400");
 await stages.getByRole("combobox", {name:"Validation",exact:true}).selectOption("custom");
 await stages.getByRole("spinbutton", {name:"Validation Seconds",exact:true}).fill("3600");
 expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
 await apply("workflow.stage_timeout_overrides");
 await show("stageLimits");
 await stages.getByRole("button").click();
 await stages.getByRole("combobox", {name:"Implementation",exact:true}).selectOption("general");
 await expect(stages.getByRole("spinbutton", {name:"Implementation Seconds",exact:true})).toHaveCount(0);
 await apply("workflow.stage_timeout_overrides");
 }
 const after = await (await page.request.get("/api/v1/projects/alpha/config")).json();
 const [section, name] = setting.split(".");
 const expected:Record<string,unknown> = {"clarification.answer_timeout":"12h",
  "clarification.max_rounds":5,"recovery.retry_backoff_seconds":[0,10,45],
  "workflow.stage_timeout_overrides":{validate:3600}};
 expect(after.config[section][name]).toEqual(expected[setting]);
 expect(after.config.recovery.max_stage_failures).toBe(before.config.recovery.max_stage_failures);
 expect(after.config.recovery.max_transient_retries).toBe(before.config.recovery.max_transient_retries);
 // Restore the disposable fixture through the same exact candidate workflow.
 const csrf = (await (await page.request.get("/api/v1/me")).json()).csrf;
 for (const key of [setting]) {
  const [section,name] = key.split(".");
  const value = before.config[section][name];
  const current = await (await page.request.get("/api/v1/projects/alpha/config")).json();
  const prepared = await configurationResponse(await page.request.post("/api/v1/projects/alpha/config/pending", {headers:{"X-CSRF-Token":csrf},data:{key,value:typeof value === "object" ? JSON.stringify(value) : String(value),revision:current.revision}}), page.request);
  expect(prepared.ok()).toBe(true);
  const candidate = await prepared.json();
  const result = await configurationResponse(await page.request.post("/api/v1/projects/alpha/config/apply", {headers:{"X-CSRF-Token":csrf},data:{candidate_revision:candidate.candidate_revision,base_revision:candidate.base_revision}}), page.request);
  expect(result.ok()).toBe(true);
 }
});
}

test("the failure diagnosis switch shows its settings and saves them", async ({page}) => {
 await openSettings(page);
 const read = async () => (await (await page.request.get("/api/v1/projects/alpha/config")).json()).config;
 const before = await read();
 expect(before.diagnosis).toEqual({enabled:false, model:"", thinking:"", timeout_seconds:180});
 const recovery = page.locator('[data-setting-topic="recovery"]');
 await ensureOpen(recovery);
 const row = (name:string) => recovery.locator(`[id="setting-diagnosis.${name}"]`);
 const fields = ["model", "thinking", "timeout_seconds"];
 await expect(row("enabled").locator("strong")).toHaveText("Failure diagnosis");
 await expect(row("enabled").locator("code")).toHaveText("Off");
 for (const field of fields) await expect(row(field)).toHaveCount(0);

 // The fields appear with the unsaved switch and show that the project's values apply.
 await row("enabled").getByRole("button").click();
 await row("enabled").getByRole("combobox").selectOption("true");
 for (const field of fields) await expect(row(field)).toBeVisible();
 await expect(row("model").locator("code")).toHaveText("The project's model");
 await expect(row("thinking").locator("code")).toHaveText("The project's reasoning effort");

 // A hidden half-typed value neither blocks nor joins the next save.
 await row("timeout_seconds").getByRole("button").click();
 await row("timeout_seconds").getByRole("spinbutton").fill("29");
 await expect(settingsSave(page)).toBeDisabled();
 await row("enabled").getByRole("combobox").selectOption("false");
 for (const field of fields) await expect(row(field)).toHaveCount(0);
 await expect(page.locator(".settings-save-bar")).toHaveCount(0);

 // The levels follow the model being typed; an impossible model name cannot be saved.
 await row("enabled").getByRole("combobox").selectOption("true");
 await row("model").getByRole("button").click();
 await row("model").locator("input").fill("two words");
 await expect(settingsSave(page)).toBeDisabled();
 await row("model").locator("input").fill("gpt-5.5-pro");
 await row("thinking").getByRole("button").click();
 await expect(row("thinking").locator("option")).toHaveText(["The project's reasoning effort", "medium", "high", "xhigh"]);
 await row("thinking").getByRole("combobox").selectOption("high");
 await row("timeout_seconds").getByRole("spinbutton").fill("240");
 await saveSettings(page);
 const saved = {enabled:true, model:"gpt-5.5-pro", thinking:"high", timeout_seconds:240};
 expect(await read()).toEqual({...before, diagnosis:saved});
 await ensureOpen(page.locator('[data-setting-purpose="implementation"]'));
 await ensureOpen(recovery);
 await expect(row("enabled").locator("code")).toHaveText("On");
 await expect(row("model").locator("code")).toHaveText("gpt-5.5-pro");

 // Restore the shared fixture through the page: empty values mean the project's own again.
 await row("model").getByRole("button").click();
 await row("model").locator("input").fill("");
 await row("thinking").getByRole("button").click();
 await row("thinking").getByRole("combobox").selectOption("");
 await row("timeout_seconds").getByRole("button").click();
 await row("timeout_seconds").getByRole("spinbutton").fill("180");
 await saveSettings(page);
 await ensureOpen(page.locator('[data-setting-purpose="implementation"]'));
 await ensureOpen(recovery);
 await row("enabled").getByRole("button").click();
 await row("enabled").getByRole("combobox").selectOption("false");
 await saveSettings(page);
 expect(await read()).toEqual(before);
});

test("the verification switch beside the publication settings shows its settings and saves them", async ({page}) => {
 await openSettings(page);
 const read = async () => (await (await page.request.get("/api/v1/projects/alpha/config")).json()).config;
 const before = await read();
 const off = {enabled:false, model:"", thinking:"", timeout_seconds:900};
 expect(before.verifier).toEqual(off);
 const reviews = page.locator('[data-setting-purpose="reviews"]');
 await ensureOpen(reviews);
 const row = (name:string) => reviews.locator(`[id="setting-verifier.${name}"]`);
 const fields = ["model", "thinking", "timeout_seconds"];
 await expect(row("enabled").locator("strong")).toHaveText("AI review");
 await expect(row("enabled").locator("code")).toHaveText("Off");
 await expect(row("enabled")).toContainText("The PR/MR stays open: a person decides.");
 await expect(reviews.locator('[id="setting-delivery.require_human_approval"]')).toBeVisible();
 for (const field of fields) await expect(row(field)).toHaveCount(0);

 await row("enabled").getByRole("button").click();
 await row("enabled").getByRole("combobox").selectOption("true");
 for (const field of fields) await expect(row(field)).toBeVisible();
 await expect(row("model").locator("code")).toHaveText("The project's model");
 await expect(row("thinking").locator("code")).toHaveText("The project's reasoning effort");

 // More time than the limit cannot be saved; once hidden, the value neither blocks nor joins a save.
 await row("timeout_seconds").getByRole("button").click();
 await row("timeout_seconds").getByRole("spinbutton").fill("3001");
 await expect(settingsSave(page)).toBeDisabled();
 await row("enabled").getByRole("combobox").selectOption("false");
 for (const field of fields) await expect(row(field)).toHaveCount(0);
 await expect(page.locator(".settings-save-bar")).toHaveCount(0);

 // The levels follow the verifier's model, not the project's.
 await row("enabled").getByRole("combobox").selectOption("true");
 await row("model").getByRole("button").click();
 await row("model").locator("input").fill("gpt-5.5-pro");
 await row("thinking").getByRole("button").click();
 await expect(row("thinking").locator("option")).toHaveText(["The project's reasoning effort", "medium", "high", "xhigh"]);
 await row("thinking").getByRole("combobox").selectOption("high");
 await row("timeout_seconds").getByRole("spinbutton").fill("600");
 await saveSettings(page, true);
 expect(await read()).toEqual({...before, verifier:{...off, enabled:true, model:"gpt-5.5-pro", thinking:"high", timeout_seconds:600}});

 // Restore the shared fixture through the page.
 await ensureOpen(reviews);
 await row("model").getByRole("button").click();
 await row("model").locator("input").fill("");
 await row("thinking").getByRole("button").click();
 await row("thinking").getByRole("combobox").selectOption("");
 await row("timeout_seconds").getByRole("button").click();
 await row("timeout_seconds").getByRole("spinbutton").fill("900");
 await saveSettings(page);
 await ensureOpen(reviews);
 await row("enabled").getByRole("button").click();
 await row("enabled").getByRole("combobox").selectOption("false");
 await saveSettings(page, true);
 expect(await read()).toEqual(before);
});

test("typed Implementation controls remain read-only for developers on narrow screens", async ({page}) => {
 await page.setViewportSize({width:390,height:844});
 await openSettings(page,"alpha","developer");
 for (const name of ["clarification","recovery","stageLimits"]) await page.locator(`[data-setting-topic="${name}"] > summary`).click();
 for (const key of ["clarification.answer_timeout","clarification.max_rounds","recovery.retry_backoff_seconds","workflow.stage_timeout_overrides"]) {
  const row = page.locator(`[id="setting-${key}"]`);
  await expect(row).toBeVisible();
  await expect(row.getByRole("button")).toHaveCount(0);
 }
 expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
});


test("human approval policy is reviewed and saved per project", async ({ page }) => {
  await openSettings(page);
  const name = "Require human approval before PR/MR";
  const row = page.locator(".setting-row").filter({has: page.getByText(name, {exact: true})});
  const before = await (await page.request.get("/api/v1/projects/alpha/config")).json();
  expect(before.config.delivery.require_human_approval).toBe(true);
  await row.getByRole("button", {name: `Edit ${name}`, exact: true}).click();
  await row.getByRole("combobox").selectOption("false");
  await settingsSave(page).click();
  const review = settingsImpact(page);
  await expect(review).toContainText(name);
  await expect(review).toContainText("false");
  await review.getByRole("button", {name: "Save changes", exact: true}).click();
  await expect(review).toHaveCount(0);
  await expect.poll(async () => (await (await page.request.get("/api/v1/projects/alpha/config"))
    .json()).config.delivery.require_human_approval).toBe(false);
});
