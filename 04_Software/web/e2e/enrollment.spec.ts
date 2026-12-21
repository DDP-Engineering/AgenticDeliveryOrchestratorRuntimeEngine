import { test, expect, type Page } from "@playwright/test";
import { configurationResponse } from "./configuration";
import { dirname, join } from "node:path";
import { enrollmentCopy } from "../src/enrollmentCopy";
import { connectionCopy } from "../src/agentConnection";
import { messages, type Locale } from "../src/i18n";
import { enrollmentFlowCopy } from "../src/enrollmentFlowCopy";
import { workflowCopy } from "../src/readiness";
import { environmentCopy } from "../src/environmentPreparation";
import { chatgptCopy } from "../src/chatgptCopy";

// These journeys traverse the complete wizard and its asynchronous API operations.
test.describe.configure({ timeout: 60_000 });

test.beforeEach(async ({ context }) => {
  await context.route("**/*", route => new URL(route.request().url()).origin ===
    "http://127.0.0.1:18765" ? route.continue() : route.abort("blockedbyclient"));
});

test.afterEach(async ({ page }) => {
  const response = await page.request.get("/api/v1/me", { timeout: 5_000 });
  if (response.status() === 401) return;
  expect(response.ok()).toBeTruthy();
  const session = await response.json();
  const restored = await page.request.patch("/api/v1/me/preferences", {
    headers: { "X-CSRF-Token": session.csrf },
    data: { language: "en", theme: "light" }, timeout: 5_000,
  });
  expect(restored.ok()).toBeTruthy();
});

test("guided import waits for automatic environment preparation before saving", async ({page}) => {
  await enter(page); await verification(page, "e2e-auto-environment"); await validate(page);
  await page.getByRole("button", {name:"Continue", exact:true}).click();
  await page.getByRole("checkbox", {name:/Create the ADORE labels/}).uncheck();
  let ready = false, creates = 0;
  await page.route("**/api/v1/projects/setup-environment", async route => {
    const value = await (await configurationResponse(await route.fetch(), page.request)).json();
    await route.fulfill({status:202, json:{...value, status:"running", stage:"building_executor", error:null}});
  });
  await page.route("**/api/v1/environment-preparations/*", route => route.fulfill({json:{
    id:new URL(route.request().url()).pathname.split("/").at(-1), status:ready ? "ready" : "running",
    stage:ready ? "ready" : "building_executor", error:null,
  }}));
  await page.route("**/api/v1/projects/setup-create", route => { creates++; return route.continue(); });
  await page.getByRole("button", {name:"Create project with pickup stopped", exact:true}).click();
  const progress = page.getByRole("region", {name:environmentCopy.en.title});
  await expect(progress).toContainText(environmentCopy.en.building_executor);
  expect(creates).toBe(0);
  ready = true;
  await expect(page.getByRole("heading", {name:"Enrollment complete", exact:true})).toBeVisible();
  expect(creates).toBe(1);
});

async function enter(page: Page, username = "admin") {
  await page.goto("/");
  await page.getByLabel("Username", { exact: false }).fill(username);
  await page.getByLabel("Password", { exact: false }).fill(username === "admin" ? "admin" : "test-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Overview", exact: true })).toBeVisible();
  await page.goto("/projects/new");
}

test("guided enrollment begins at repository and identity with visible step navigation", async ({ page }) => {
  await enter(page);
  await expect(page.getByRole("heading", { name: "Repository and identity", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Enrollment method", exact: true })).toHaveCount(0);
  const steps = page.getByRole("navigation", { name: "Enrollment steps" });
  await expect(steps.getByRole("listitem")).toHaveText(["1. Repository and identity", "2. AI access", "3. Environment",
    "4. Eligibility, reviewers and limits", "5. Verification", "6. Review and create"]);
  await expect(steps.locator('[aria-current="step"]')).toHaveText("1. Repository and identity");
  await expect(page.getByRole("button", { name: "Back", exact: true })).toHaveCount(0);
  await expect(page.getByText(/git clone/)).toHaveCount(0);
  await expect(page.getByLabel("Stable project ID", { exact: false })).toHaveCount(0);
  // One flow: a repository URL; there is no existing-clone mode.
  await expect(page.getByRole("button", { name: "Use an existing clone on this server", exact: true })).toHaveCount(0);
});

test("Azure cloud enrollment exposes explicit scope and refuses an unscoped project", async ({ page }) => {
  await enter(page);
  await page.route("**/api/v1/projects/repository-source", route => route.fulfill({ json: {
    url: "https://dev.azure.com/contoso/Payments/_git/backend", kind: "azure_devops",
    organization: "https://dev.azure.com/contoso", project: "Payments", repo: "backend",
    login: "", default_branch: "main", branches: ["main"], name: "azure-browser",
    display_name: "backend", repo_path: "/tmp/azure-browser", clone: "new",
  }}));
  await page.getByLabel("Repository URL", { exact: false }).fill("https://dev.azure.com/contoso/Payments/_git/backend");
  await page.getByRole("button", { name: "Read repository", exact: true }).click();
  await expect(page.getByLabel(/^Organization URL/)).toHaveValue("https://dev.azure.com/contoso");
  await expect(page.getByLabel(/^Azure project/)).toHaveValue("Payments");
  await expect(page.getByLabel(/^Work Item Area Path/)).toHaveValue("");
  await expect(page.getByLabel("Gitea tea login", { exact: false })).toHaveCount(0);
  await expect(page.getByText(/Server is not supported|not Server/)).toBeVisible();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.locator(".enrollment-errors")).toContainText("Work Item Area Path");
  await page.getByLabel(/^Work Item Area Path/).fill("Payments\\Backend");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("heading", { name: "AI access", exact: true })).toBeVisible();
  await expect(page.getByLabel(/^Model \*/)).toHaveValue("gpt-6.2-sol");
  await expect(page.locator('input[type="password"]')).toHaveCount(0);
});

test("step 2 offers Pi providers and an OpenAI-compatible endpoint and names the credential", async ({ page }) => {
  await enter(page);
  await repository(page, "e2e-endpoint");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  const provider = page.getByLabel(/^Provider \*/);

  await expect(provider).toHaveValue("openai");
  await expect(page.locator('#enroll-model-options option[value="gpt-5.5"]')).toHaveCount(1);
  await page.getByLabel(/^Model \*/).fill("gpt-5.5");
  await expect(page.getByLabel("Reasoning effort")).toContainText("medium");
  await page.getByLabel("Reasoning effort").selectOption("medium");
  await expect(page.getByLabel(/^Endpoint base URL/)).toHaveCount(0);
  await expect(page.locator("#chatgpt-sign-in")).toHaveCount(0);
  await provider.selectOption("chatgpt");
  await expect(page.getByLabel(/^Model \*/)).toHaveValue("gpt-6.2-sol");
  await expect(page.getByLabel("Reasoning effort")).toHaveValue("high");
  await expect(page.locator("#chatgpt-sign-in")).toBeVisible();
  await expect(page.locator("#enrollment-credential-note")).toHaveCount(0);
  await provider.selectOption("custom");
  await expect(page.locator("#chatgpt-sign-in")).toHaveCount(0);
  await page.getByLabel(/^Model \*/).fill("qwen/qwen3.5-9b");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.locator(".enrollment-errors")).toContainText("Endpoint base URL");
  await page.getByLabel(/^Endpoint base URL/).fill("http://172.27.80.1:1234/v1");
  await expect(page.getByLabel(/^Endpoint API type/)).toHaveValue("openai-completions");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Environment", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByLabel("Reviewers", { exact: false }).fill("fixture-reviewer");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await validate(page);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  const agent = page.locator(".enrollment-review").nth(1);
  for (const text of ["OpenAI-compatible endpoint", "qwen/qwen3.5-9b", "http://172.27.80.1:1234/v1",
    "openai-completions", enrollmentCopy.en.credentialVariable, "ADORE_ENDPOINT_API_KEY"]) await expect(agent).toContainText(text);
  await expect(page.locator(".enrollment")).not.toContainText("sk-");
});

test("enrollment reads a repository URL, derives the ID and clones at creation", async ({ page }) => {
  await enter(page);
  const home = dirname(await fixture(page, "partial"));
  const proceed = page.getByRole("button", { name: "Continue", exact: true });
  const url = page.getByLabel("Repository URL", { exact: false });
  // Without a successful read the wizard cannot continue.
  await expect(proceed).toBeDisabled();
  await expect(url).toHaveAttribute("placeholder", "e.g. https://github.com/owner/repository");
  await url.fill("ssh://git@unreachable.e2e.invalid:2222/team/url-service.git");
  await page.getByRole("button", { name: "Read repository", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(/could not read this repository/);
  await expect(proceed).toBeDisabled();
  await url.fill("ssh://git@forge.e2e.invalid:2222/team/url-service.git");
  await expect(proceed).toBeDisabled();
  await page.getByRole("button", { name: "Read repository", exact: true }).click();
  await expect(proceed).toBeEnabled();
  await expect(page.getByRole("heading", { name: "Detected from the repository", exact: true })).toHaveCount(1);
  const detected = page.getByRole("region", { name: "Detected from the repository" });
  await expect(detected).toContainText("team/url-service");
  await expect(detected).toContainText("url-service");
  // The clone folder is prefilled and can be changed.
  const clonePath = page.getByLabel("Local clone path", { exact: false });
  await expect(clonePath).toHaveValue(/repos[\\/]url-service$/);
  const custom = join(home, "repos", "custom-url-service");
  await page.getByLabel("Custom location", { exact: true }).check();
  await clonePath.fill(custom);
  await expect(page.getByLabel("Forge", { exact: false })).toHaveValue("gitea");
  await expect(page.getByLabel("Gitea tea login", { exact: false })).toHaveValue("fixture");
  await expect(page.getByLabel("Target branch", { exact: false })).toHaveValue("main");
  await expect(page.getByLabel("Display name", { exact: false })).toHaveValue("url-service");
  await environment(page);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByLabel("Reviewers", { exact: false }).fill("fixture-reviewer");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await validate(page);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.locator(".enrollment-review").first()).toContainText("ssh://git@forge.e2e.invalid:2222/team/url-service.git");
  await expect(page.locator(".enrollment-review").first()).toContainText(custom);
  // Settings left at ADORE's defaults are listed read-only, grouped like Settings.
  const defaults = page.locator(".enrollment-defaults");
  await defaults.locator("summary").click();
  await expect(defaults).toContainText("Ticket check interval (seconds)");
  await expect(defaults.getByRole("textbox")).toHaveCount(0);
  // Creating the ADORE labels in the repository is on by default.
  await expect(page.getByRole("checkbox", { name: /Create the ADORE labels in the repository/ })).toBeChecked();
  await expect(page.getByRole("checkbox", { name: /Create the ADORE labels in the repository/ }))
    .toHaveAccessibleDescription(/writes to the remote repository.*Settings → Repository/);
  await page.getByRole("button", { name: "Create project with pickup stopped", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Enrollment complete", exact: true })).toBeFocused();
  const labels = page.getByRole("region", { name: "Labels in the repository" });
  await expect(labels).toContainText("Already in the repository (1)");
  await expect(labels).toContainText("agent-done");
  const projects = await (await page.request.get("/api/v1/projects")).json();
  const created = projects.find((item: { name: string }) => item.name === "url-service");
  expect(created.paused).toBe(true);
});


for (const locale of ["en", "fr", "de", "ro"] as Locale[]) {
  for (const workflow of ["direct", "aegis", "empty", "pending"] as const) {
    test(`workflow enrollment ${workflow} in ${locale}`, async ({page}) => {
      await enter(page);
      const name = workflow === "direct" ? "direct-fixture" : workflow === "aegis" ? "aegis-only-fixture"
        : workflow === "empty" ? "empty-fixture" : `pending-fixture-${locale}`;
      const observedWorkflow = workflow === "pending" ? "not-inspected" : workflow === "aegis" ? "aegis" : "direct";
      const me = await (await page.request.get("/api/v1/me")).json();
      try {
        await page.request.patch("/api/v1/me/preferences",{headers:{"X-CSRF-Token":me.csrf},data:{language:locale}});
        await page.goto("/projects/new");
        const c = enrollmentCopy[locale], text = messages[locale];
        const fixtureResponse = await page.request.post("/__e2e__/enrollment", {headers:{"X-ADORE-E2E":"local-test"}});
        const folder = (await fixtureResponse.json()).workflows[workflow];
        await page.getByLabel(c.url,{exact:false}).fill(`ssh://git@forge.e2e.invalid:2222/offline/${name}.git`);
        await page.getByRole("button",{name:c.read,exact:true}).click();
        await expect(page.getByRole("region",{name:c.detected})).toBeVisible();
        // Pending clones stay absent; other cases reuse actual fixture directories.
        if (workflow !== "pending") {
          await page.locator('input[type="radio"]').last().check();
          await page.getByLabel(text.clonePath,{exact:false}).fill(folder);
        }
        await page.getByRole("button",{name:c.continue,exact:true}).click();
        await page.locator("#enroll-model").fill("fixture-model");
        for (let i=0;i<3;i++) await page.getByRole("button",{name:c.continue,exact:true}).click();

        await page.getByRole("button", {name:c.recheck,exact:true}).click();
        const information = page.locator(".workflow-information");
        await expect(information).toHaveText(`${workflowCopy[locale].label}: ${workflowCopy[locale][observedWorkflow]}`);
        await expect(information.getByRole("button")).toHaveCount(0);

        await page.getByRole("button", {name:c.recheck,exact:true}).click();
        await expect(page.getByText(c.failedCheck,{exact:true})).toBeVisible();
        await expect(information).toContainText(workflowCopy[locale][observedWorkflow]);
        await page.getByRole("button", {name:c.continue,exact:true}).click();
        await expect(page.locator(".workflow-information")).toContainText(workflowCopy[locale][observedWorkflow]);
        if (locale === "en") {
          await page.getByRole("checkbox",{name:/Create the ADORE labels/}).uncheck();
          await page.getByRole("button",{name:c.create,exact:true}).click();
          await expect(page.getByRole("heading",{name:c.completion,exact:true})).toBeVisible();
          const saved = await (await page.request.get(`/api/v1/projects/${name}/config`)).json();
        }
      } finally {
        await page.request.patch("/api/v1/me/preferences",{headers:{"X-CSRF-Token":me.csrf},data:{language:"en"}});
      }
    });
  }
}

test("malformed workflow preview and probe responses never display successful evidence", async ({page}) => {
  test.setTimeout(120_000);
  await enter(page); await verification(page, "direct-corrupt-evidence");
  for (const workflow of [undefined, null, "other", true]) {
    await page.route("**/setup-preview",async route=>{
      const response = await configurationResponse(await route.fetch(), page.request), value = await response.json();
      if (workflow === undefined) delete value.workflow; else value.workflow = workflow;
      await route.fulfill({json:value});
    });
    await page.locator(".verify-action").getByRole("button",{name:"Recheck environment",exact:true}).click();
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator(".workflow-information")).toHaveCount(0);
    await expect(page.getByRole("button",{name:"Continue",exact:true})).toBeDisabled();
    await page.unroute("**/setup-preview");
  }
  await page.locator(".verify-action").getByRole("button",{name:"Recheck environment",exact:true}).click();
  for (const workflow of [undefined, null, "other", true]) {
    await page.route("**/setup-check",async route=>{
      const response = await configurationResponse(await route.fetch(), page.request), value = await response.json();
      if (workflow === undefined) delete value.workflow; else value.workflow = workflow;
      await route.fulfill({json:value});
    });
    await page.getByRole("button",{name:"Recheck environment",exact:true}).click();
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.locator(".workflow-information")).toHaveCount(0);
    await expect(page.getByText(/Verified — the reported/)).toHaveCount(0);
    await page.unroute("**/setup-check");
  }
});

test("label creation can be skipped and its failure keeps the project", async ({ page }) => {
  test.setTimeout(90_000);
  const ensures: string[] = [];
  page.on("request", request => { if (request.url().endsWith("/labels/ensure")) ensures.push(request.url()); });
  await enter(page); await verification(page, "labels-skip");
  await validate(page);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("checkbox", { name: /Create the ADORE labels in the repository/ }).uncheck();
  await page.getByRole("button", { name: "Create project with pickup stopped", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Enrollment complete", exact: true })).toBeFocused();
  await expect(page.getByRole("region", { name: "Labels in the repository" })).toHaveCount(0);
  expect(ensures).toEqual([]);
  // A repository whose labels cannot be read: the project stays created and the error is shown.
  await page.goto("/projects/new");
  await verification(page, "labels-fail");
  await validate(page);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: "Create project with pickup stopped", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Enrollment complete", exact: true })).toBeFocused();
  await expect(page.getByRole("region", { name: "Labels in the repository" }).getByRole("alert")).toBeVisible();
  const projects = await (await page.request.get("/api/v1/projects")).json();
  expect(projects.map((item: { name: string }) => item.name)).toEqual(expect.arrayContaining(["labels-skip", "labels-fail"]));
});

test("the environment step chooses where the executor runs", async ({ page }) => {
  await page.route("**/api/v1/executor-runtimes", route => route.fulfill({json:{commands:["docker","podman"]}}));
  await enter(page); await repository(page, "env-choice");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("heading", { name: "AI access", exact: true })).toBeVisible();
  await expect(page.getByLabel(/^Runs in/)).toHaveCount(0);
  await page.getByLabel(/^Model \*/).fill("openai-codex/gpt-6-sol");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Environment", exact: true })).toBeVisible();
  const runsIn = page.getByLabel(/^Runs in/);
  const image = page.getByLabel(/^Executor image/);
  await expect(runsIn).toHaveValue("container");
  await expect(page.getByLabel(/^Container runtime/)).toHaveValue("docker");
  // Images come from the server; Pi is the only agent, so its image is proposed
  // instead of the old default and there is no agent to choose.
  await expect(page.locator("#enroll-image-options option")).toHaveCount(3);
  await expect(page.getByLabel(/^Executor \*/)).toHaveCount(0);
  await expect(image).toHaveValue("adore-executor-base:pi-0.87.1");
  await image.fill("missing-image:1");
  await expect(page.getByText(/not on the ADORE server/)).toBeVisible();
  await image.fill("adore-executor-base:pi-0.87.1");
  await expect(page.getByText(/not on the ADORE server/)).toHaveCount(0);
  // A runtime the server cannot list falls back to a typed image.
  await page.getByLabel(/^Container runtime/).selectOption("podman");
  await expect(page.getByText(/could not be listed/)).toBeVisible();
  await page.getByLabel(/^Container runtime/).selectOption("docker");
  // Installed on the server swaps the container fields for the native ones.
  await runsIn.selectOption("local");
  await expect(image).toHaveCount(0);
  await expect(page.locator("#enroll-executor_command")).toHaveCount(0);
  await expect(page.getByLabel("Project tools PATH (optional)")).toBeVisible();
  await expect(page.getByText(/adore pi install and adore pi verify/)).toBeVisible();
  await runsIn.selectOption("container");
  // Credential names are optional in the form.
  await expect(page.getByLabel("Credential environment references", { exact: false })).toHaveValue("");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Eligibility, reviewers and limits", exact: true })).toBeVisible();
});

async function fixture(page: Page, mode = "failed") {
  const response = await page.request.post("/__e2e__/enrollment?mode=" + mode,
    { headers: { "X-ADORE-E2E": "local-test" } });
  expect(response.ok()).toBeTruthy();
  return (await response.json()).clone as string;
}
async function repository(page: Page, name = "e2e-valid") {
  await fixture(page);
  // The project ID is derived from the repository name; the clone path is the proposed one.
  await page.getByLabel("Repository URL", { exact: false }).fill(`ssh://git@forge.e2e.invalid:2222/offline/${name}.git`);
  await page.getByRole("button", { name: "Read repository", exact: true }).click();
  await expect(page.getByRole("region", { name: "Detected from the repository" })).toBeVisible();
  await page.getByLabel("Display name", { exact: false }).fill("Offline service");
  return await page.getByLabel("Local clone path", { exact: false }).inputValue();
}


/** AI access (model), then Environment (extra credential names); ends on Environment. */
async function environment(page: Page) {
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByLabel(/^Model \*/).fill("fixture-model");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByText(enrollmentFlowCopy.en.extras, {exact:true}).click();
  await page.getByLabel("Credential environment references", { exact: false }).fill("LOCAL_API_KEY");
}
async function verification(page: Page, name = "e2e-valid") {
  const clone = await repository(page, name);
  await environment(page);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByLabel("Reviewers", { exact: false }).fill("fixture-reviewer");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Verification", exact: true })).toBeFocused();
  return clone;
}
const validate = async (page: Page) => {
  await expect(page.getByRole("button", {name:"Continue",exact:true})).toBeEnabled();
  await expect(page.locator(".verify-action").getByRole("button", {name:"Recheck environment",exact:true})).toBeEnabled();
};

test("native enrollment reports the Node failure under Pi on the server", async ({ page }) => {
  await enter(page);
  await repository(page, "e2e-native-node");
  await environment(page);
  await page.getByLabel(/^Runs in/).selectOption("local");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  const previewResponse = page.waitForResponse(response => response.url().endsWith("/setup-preview"));
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByText(/Pi and Node installations on the server/)).toHaveCount(0);
  await validate(page);
  const preview = await (await configurationResponse(await previewResponse, page.request)).json();
  const checks = { git: true, forge_cli: true, forge_auth: true, container_runtime: true,
    executor_cli: false };
  await page.route("**/setup-check", route => route.fulfill({ json: {
    status: "failed", workflow: "not-inspected", auth_bound: false, draft_revision: preview.revision,
    revision: preview.config_revision, evidence_token: "e".repeat(64),
    checked_at: "2026-01-01T00:00:00Z", required_checks: Object.keys(checks), checks,
    local_probe: { ready: false, reason: "node-incompatible", exit_code: 0, node_version: "v24.18.0" },
  } }));
  await page.getByRole("button", { name: "Recheck environment", exact: true }).click();
  const piCheck = page.getByRole("listitem").filter({ has: page.getByText("Pi on the server", { exact: true }) });
  await expect(piCheck).toContainText("Failed");
  await expect(piCheck).toContainText("Managed Pi requires Node 22.23.4 or later in the 22.x line.");
  await expect(piCheck).toContainText("Found Node v24.18.0.");
  await expect(piCheck).not.toContainText("exit code");
  await expect(page.getByText(/disposable executor container|Coding agent in image|Use a local image/)).toHaveCount(0);
});

test("complete reviewed draft creates once with stopped pickup and honest failed checks", async ({ page }, info) => {
  test.setTimeout(90_000);
  let previewBody: Record<string, unknown> = {};
  let submitted: Record<string, unknown> = {};
  let creates = 0;
  page.on("request", request => {
    if (request.url().endsWith("/setup-preview")) previewBody = request.postDataJSON();
  });
  await page.route("**/setup-create", async route => {
    creates++; submitted = route.request().postDataJSON();
    await new Promise(resolve => setTimeout(resolve, 250));
    await route.continue();
  });
  await enter(page);
  const clone = await verification(page);
  await validate(page);
  await page.getByRole("button", { name: "Recheck environment", exact: true }).click();
  await expect(page.getByText(/Failed — correct/).first()).toBeVisible();
  await fixture(page, "partial");
  await page.getByRole("button", { name: "Recheck environment", exact: true }).click();
  await expect(page.getByText(/Failed — correct/).first()).toBeVisible();
  await expect(page.getByText("Git", {exact:true}).locator("..")).toContainText("Passed");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Review and create", exact: true })).toBeFocused();
  await expect(page.locator(".enrollment-review")).toContainText(["Offline service", "LOCAL_API_KEY"]);
  await expect(page.getByText(clone, { exact: true })).toHaveCount(2);
  await page.screenshot({ path: info.outputPath("enrollment-review-desktop.png"), fullPage: true });
  await page.getByRole("button", { name: "Create project with pickup stopped", exact: true }).evaluate(node => {
    (node as HTMLButtonElement).click(); (node as HTMLButtonElement).click();
  });
  await expect(page.getByRole("heading", { name: "Enrollment complete", exact: true })).toBeFocused();
  expect(creates).toBe(1);
  const { revision, evidence_token, ...submittedDraft } = submitted;
  expect(evidence_token).toMatch(/^[0-9a-f]{64}$/);
  expect(revision).toMatch(/^[0-9a-f]{64}$/);
  expect(submittedDraft).toEqual(previewBody);
  await expect(page.getByText(/Activation is a separate administrator action/)).toBeVisible();
  const projects = await (await page.request.get("/api/v1/projects")).json();
  const created = projects.find((item: { name: string }) => item.name === "e2e-valid");
  expect(created.paused).toBe(true); expect(created.pickup_state).toBe("stopped");
  expect(created.verification.status).toBe("failed");
});

test("field summary focus, malformed fields, collision and invalid server clone recover", async ({ page }) => {
  let previewName = "";
  page.on("request", request => { if (request.url().endsWith("/setup-preview")) previewName = request.postDataJSON().name; });
  await enter(page);
  await fixture(page);
  const continueButton = page.getByRole("button", { name: "Continue", exact: true });
  const readButton = page.getByRole("button", { name: "Read repository", exact: true });
  const opacity = (button: typeof readButton) => button.evaluate(el => Number(getComputedStyle(el).opacity));
  // Until the repository is read, Read repository is the primary action and Continue looks disabled.
  await expect(continueButton).toBeDisabled();
  expect(await opacity(continueButton)).toBeLessThan(0.7);
  await expect(readButton).toHaveClass(/\bprimary\b/);
  await expect(continueButton).not.toHaveClass(/\bprimary\b/);
  // A taken ID is never offered: the repository alpha derives alpha-2.
  await page.getByLabel("Repository URL", { exact: false }).fill("ssh://git@forge.e2e.invalid:2222/offline/alpha.git");
  await readButton.click();
  await expect(page.getByRole("region", { name: "Detected from the repository" })).toBeVisible();
  // After a successful read the roles swap.
  await expect(continueButton).toBeEnabled();
  await expect(continueButton).toHaveClass(/\bprimary\b/);
  await expect(readButton).toHaveClass(/\bghost\b/);
  expect(await opacity(continueButton)).toBe(1);
  // Editing the URL asks for a new read, so the roles swap back.
  const url = page.getByLabel("Repository URL", { exact: false });
  await url.fill("ssh://git@forge.e2e.invalid:2222/offline/alpha-edited.git");
  await expect(readButton).toHaveClass(/primary/);
  await expect(continueButton).toBeDisabled();
  await url.fill("ssh://git@forge.e2e.invalid:2222/offline/alpha.git");
  await readButton.click();
  await expect(continueButton).toBeEnabled();
  await expect(page.getByRole("region", { name: "Detected from the repository" })).toContainText("alpha-2");
  const clonePath = page.getByLabel("Local clone path", { exact: false });
  const proposed = await clonePath.inputValue();
  await page.getByLabel("Display name", { exact: false }).fill("");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("alert")).toBeFocused();
  await page.getByRole("button", { name: /^Display name — Correct/ }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Display name", { exact: false })).toBeFocused();
  await page.getByLabel("Display name", { exact: false }).fill("Service");
  await page.getByLabel("Custom location", { exact: true }).check();
  await clonePath.fill("relative/clone");
  await environment(page);
  // Reviewers are optional.
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByLabel("Reviewers", { exact: false })).toHaveValue("");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button",{name:"Recheck environment",exact:true}).click();
  await expect(page.getByRole("alert")).toContainText("setup_field_invalid");
  expect(previewName).toBe("alpha-2");
  await page.getByRole("button",{name:/Local clone path — Correct/}).click();
  await expect(page.getByLabel("Local clone path",{exact:false})).toBeFocused();
  await page.getByLabel("Local clone path",{exact:false}).fill(proposed);
  for(let i=0;i<4;i++) await page.getByRole("button",{name:"Continue",exact:true}).click();
  await validate(page);
});

test("Back and review changes retain values and invalidate dependent checks", async ({ page }) => {
  await enter(page); await verification(page, "e2e-back");
  await validate(page);
  await page.getByRole("button", { name: "Recheck environment", exact: true }).click();
  await expect(page.getByText(/Failed — correct/).first()).toBeVisible();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await page.getByRole("button", { name: "Change — Repository and identity", exact: true }).click();
  await expect(page.getByLabel("Display name", { exact: false })).toHaveValue("Offline service");
  await page.getByLabel("Display name", { exact: false }).fill("Changed display");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByLabel(/^Model \*/)).toHaveValue("fixture-model");
  await page.getByRole("button", { name: "Back", exact: true }).click();
  await expect(page.getByLabel("Display name", { exact: false })).toHaveValue("Changed display");
  for (let i = 0; i < 4; i++) await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByText(/Stale — the draft changed/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Continue", exact: true })).toBeDisabled();
  await validate(page);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.locator(".enrollment-review")).toContainText(["Changed display"]);
});

test("pending preview becomes stale on upstream edit; corrupt or stale readiness cannot claim success", async ({ page }) => {
  await enter(page); await verification(page, "e2e-stale");
  await validate(page);
  let release!: () => void;
  let announce!: () => void;
  const gate = new Promise<void>(resolve => { release = resolve; });
  const received = new Promise<void>(resolve => { announce = resolve; });
  let held=false;
  await page.route("**/setup-preview", async route => {
    if(held) return route.continue();
    held=true;
    // Hold stale delivery after the actual worker releases the enrollment resource.
    const response=await configurationResponse(await route.fetch(),page.request);
    announce();await gate;
    await route.fulfill({status:response.status(),json:await response.json()}).catch(()=>undefined);
  });
  await page.getByRole("button", { name: "Recheck environment", exact: true }).click();
  await received;
  await page.getByRole("button", { name: "Back", exact: true }).click();
  await expect(page.getByLabel("Maximum executor launches", { exact: false })).toHaveValue("40");
  await page.getByLabel("Maximum executor launches", { exact: false }).fill("8");
  release();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("button", { name: "Continue", exact: true })).toBeDisabled();
  await page.unroute("**/setup-preview");
  await validate(page);
  await page.route("**/setup-check", route => route.fulfill({ status: 409, contentType: "application/json",
    body: JSON.stringify({ detail: { code: "stale_config_revision" } }) }));
  await page.getByRole("button", { name: "Recheck environment", exact: true }).click();
  await expect(page.getByRole("alert")).toBeFocused();
  await page.unroute("**/setup-check");
  await page.route("**/setup-check", async route => {
    const response = await configurationResponse(await route.fetch(), page.request);
    const value = await response.json();
    await route.fulfill({ json: { ...value, status: "verified", checks: { ...value.checks, git: false } } });
  });
  await page.getByRole("button", { name: "Recheck environment", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText(/unexpected_response|unexpected response/i);
  await expect(page.getByText(/Verified — the reported/)).toHaveCount(0);
});

test("draft loss warning protects shell, history and refresh; draft never enters browser storage", async ({ page }) => {
  await enter(page); await repository(page, "e2e-memory");
  page.once("dialog", dialog => dialog.dismiss());
  await page.getByRole("navigation", { name: "Primary navigation", exact: true }).getByRole("link", { name: "Projects", exact: true }).click();
  await expect(page.getByLabel("Repository URL", { exact: false })).toHaveValue(/offline\/e2e-memory/);
  const historyDialog = page.waitForEvent("dialog");
  await page.evaluate(() => history.back());
  await (await historyDialog).dismiss();
  await expect(page).toHaveURL(/\/projects\/new$/);
  await expect(page.getByLabel("Repository URL", { exact: false })).toHaveValue(/offline\/e2e-memory/);
  const keys = await page.evaluate(() => ({ local: { ...localStorage }, session: { ...sessionStorage } }));
  expect(JSON.stringify(keys)).not.toContain("e2e-memory");
  let refreshWarned = false;
  page.once("dialog", dialog => { refreshWarned = dialog.type() === "beforeunload"; return dialog.accept(); });
  await page.reload();
  expect(refreshWarned).toBe(true);
  await expect(page.getByRole("heading", { name: "Repository and identity", exact: true })).toBeVisible();
  await expect(page.getByLabel("Repository URL", { exact: false })).toHaveValue("");
});

test("Dev is denied setup routes and sees no enrollment controls", async ({ page }) => {
  await enter(page, "developer");
  await expect(page.getByRole("heading", { name: "Repository and identity", exact: true })).toHaveCount(0);
  const me = await (await page.request.get("/api/v1/me")).json();
  for (const route of ["setup-preview", "setup-check", "setup-create"]) {
    const response = await page.request.post("/api/v1/projects/" + route, {
      headers: { "X-CSRF-Token": me.csrf }, data: { name: "denied" } });
    expect(response.status()).toBe(403);
  }
});

test("390px keyboard guidance and review wrap in both themes", async ({ page }, info) => {
  await enter(page); await verification(page, "e2e-mobile");
  await validate(page); await page.getByRole("button", { name: "Continue", exact: true }).click();
  for (const theme of ["light", "dark"]) {
    await page.evaluate(value => document.documentElement.dataset.theme = value, theme);
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
    const change = page.getByRole("button", { name: "Change — Environment", exact: true });
    await change.focus(); await page.keyboard.press("Enter");
    await expect(page.getByRole("heading", { name: "Environment", exact: true })).toBeFocused();
    await expect(page.getByLabel(/^Executor image/)).toBeVisible();
    await page.screenshot({ path: info.outputPath("enrollment-environment-" + theme + "-390.png"), fullPage: true });
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await page.screenshot({ path: info.outputPath("enrollment-review-" + theme + "-390.png"), fullPage: true });
  }
});

test("failed creation requires a deliberate new review and never automatically resubmits", async ({ page }) => {
  await enter(page); await verification(page, "e2e-create-failure"); await validate(page);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  let attempts = 0;
  await page.route("**/setup-create", route => {
    attempts++;
    return route.fulfill({ status: 503, contentType: "application/json",
      body: JSON.stringify({ detail: { code: "project_creation_failed" } }) });
  });
  await page.getByRole("button", { name: "Create project with pickup stopped", exact: true }).click();
  await expect(page.getByRole("alert")).toBeFocused();
  await expect(page.getByRole("heading", { name: "Enrollment complete", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Create project with pickup stopped", exact: true })).toHaveCount(0);
  expect(attempts).toBe(1);
  await page.getByRole("alert").getByRole("button", { name: "Validate setup", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Verification", exact: true })).toBeFocused();
});

for (const locale of ["en", "fr", "de", "ro"] as Locale[]) {
  test("enrollment guidance preserves locale " + locale, async ({ page }) => {
    await page.goto("/");
    await page.getByLabel("Username", { exact: false }).fill("admin");
    await page.getByLabel("Password", { exact: false }).fill("admin");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Overview", exact: true })).toBeVisible();
    const me = await (await page.request.get("/api/v1/me")).json();
    try {
      await page.request.patch("/api/v1/me/preferences", {
        headers: { "X-CSRF-Token": me.csrf }, data: { language: locale } });
      await page.goto("/projects/new");
      await expect(page.getByRole("heading", { name: enrollmentCopy[locale].steps[0], exact: true })).toBeVisible();
      for (const text of [enrollmentCopy[locale].urlHelp, enrollmentCopy[locale].identity, enrollmentCopy[locale].login])
        await expect(page.getByText(text, {exact:true})).not.toBeVisible();
      await expect(page.getByLabel(enrollmentCopy[locale].url, { exact: false })).toBeVisible();
    } finally {
      // Browser contexts share this server-side account preference.
      const restored = await page.request.patch("/api/v1/me/preferences", {
        headers: { "X-CSRF-Token": me.csrf }, data: { language: "en" },
      });
      expect(restored.ok()).toBeTruthy();
    }
  });
}


test("subscription enrollment needs no API key and automatically selects the detected WSL runtime", async ({page}) => {
  const runtime = "wsl -d Ubuntu --exec docker";
  await page.route("**/api/v1/executor-runtimes", route => route.fulfill({json:{commands:[runtime]}}));
  await enter(page); await repository(page, "subscription-wsl");
  await page.getByRole("button", {name:"Continue",exact:true}).click();
  await page.getByLabel(/^Provider/).selectOption("chatgpt");
  await expect(page.getByLabel(/Model authentication/)).toHaveCount(0);
  await expect(page.locator("#enrollment-credential-note")).toHaveCount(0);
  await page.getByLabel(/^Model \*/).fill("gpt-6.1-sol");
  await page.getByRole("button",{name:"Continue",exact:true}).click();
  await expect(page.getByLabel("Credential environment references",{exact:false})).not.toBeVisible();
  await expect(page.getByLabel("Container runtime",{exact:true})).toHaveValue(runtime);
  await page.getByRole("button",{name:"Continue",exact:true}).click();
  await page.getByRole("button",{name:"Continue",exact:true}).click();
  await expect(page.getByText(enrollmentCopy.en.effects,{exact:true})).not.toBeVisible();
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});


test("clean enrollment validates once on entry and keeps a single manual recheck", async ({page}, info) => {
  await enter(page); await repository(page, "clean-enrollment");
  for (const text of [enrollmentCopy.en.identity, enrollmentCopy.en.login, enrollmentCopy.en.urlHelp])
    await expect(page.getByText(text,{exact:true})).not.toBeVisible();
  await expect(page.locator("#enrollment-clone-note, #enrollment-branch-help")).toHaveCount(0);
  await environment(page);
  const credentials=page.locator(".enrollment-credentials"), columns=page.locator(".enrollment-grid");
  const box=await credentials.boundingBox(), preceding=await columns.boundingBox();
  expect(box!.y - (preceding!.y + preceding!.height)).toBeGreaterThanOrEqual(20);
  const summary=await credentials.locator("summary").boundingBox();
  const label=await credentials.locator("label").boundingBox();
  expect(label!.y - (summary!.y + summary!.height)).toBeGreaterThanOrEqual(14);
  await expect(page.getByText(enrollmentCopy.en.credentials,{exact:true})).not.toBeVisible();
  await page.screenshot({path:info.outputPath("clean-agent-and-model.png"),fullPage:true});
  await page.getByRole("button",{name:"Continue",exact:true}).click();
  for (const text of [enrollmentCopy.en.rules, enrollmentCopy.en.limits])
    await expect(page.getByText(text,{exact:true})).not.toBeVisible();
  let previews=0, checks=0;
  page.on("request", request => {
    if(request.url().endsWith("/setup-preview")) previews++;
    if(request.url().endsWith("/setup-check")) checks++;
  });
  await page.getByRole("button",{name:"Continue",exact:true}).click();
  await validate(page);
  expect(previews).toBe(1); expect(checks).toBe(1);
  await expect(page.locator(".verify-action button")).toHaveCount(1);
  await page.getByRole("button",{name:"Recheck environment",exact:true}).click();
  await validate(page); expect(previews).toBe(2); expect(checks).toBe(2);
  await page.getByRole("button",{name:"Continue",exact:true}).click();
  for(const text of [enrollmentCopy.en.reviewHelp,enrollmentCopy.en.createEffect])
    await expect(page.getByText(text,{exact:true})).not.toBeVisible();
  await expect(page.getByText(/^Environment verification:/)).toHaveCount(0);
  await page.locator(".enrollment-defaults summary").click();
  await expect(page.getByText(enrollmentCopy.en.defaultsHelp,{exact:true})).not.toBeVisible();
});

test("leaving automatic validation ignores a stale check and validates the changed draft",async({page})=>{
  let checks=0, release!:()=>void, announce!:()=>void;
  const gate=new Promise<void>(resolve=>{release=resolve;});
  const received=new Promise<void>(resolve=>{announce=resolve;});
  await page.route("**/api/v1/projects/setup-check",async route=>{
    checks++;
    if(checks===1){announce();await gate;await route.fulfill({json:{stale:"must be ignored"}});}
    else await route.continue();
  });
  try{
    await enter(page);await verification(page,"validation-race");await received;
    await expect(page.getByRole("button",{name:"Recheck environment",exact:true})).toBeDisabled();
    await page.getByRole("button",{name:"Back",exact:true}).click();
    await page.getByLabel("Reviewers",{exact:false}).fill("another-reviewer");
    await page.getByRole("button",{name:"Continue",exact:true}).click();
    await validate(page);expect(checks).toBe(2);
    const response=page.waitForResponse(r=>r.url().endsWith("/setup-check"));
    release();await response;
    await page.unrouteAll({behavior:"wait"});
    await expect(page.getByRole("alert")).toHaveCount(0);
    await expect(page.getByRole("button",{name:"Continue",exact:true})).toBeEnabled();
  }finally{release();}
});


/** The server signs out of ChatGPT and the offline device code waits `seconds` before approval. */
async function chatgptFixture(page: Page, seconds: number) {
  const me = await (await page.request.get("/api/v1/me")).json();
  await configurationResponse(await page.request.delete("/api/v1/chatgpt-sign-in", { headers: { "X-CSRF-Token": me.csrf } }), page.request);
  expect((await page.request.post(`/__e2e__/chatgpt?approve_after=${seconds}`, { headers: { "X-ADORE-E2E": "local-test" } })).ok()).toBe(true);
}

test("AI access signs in to ChatGPT by device code and never blocks Continue", async ({ page }, info) => {
  test.setTimeout(90_000);
  const c = chatgptCopy.en;
  await enter(page);
  try {
    await chatgptFixture(page, 30);
    await repository(page, "chatgpt-access");
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await expect(page.getByRole("heading", { name: "AI access", exact: true })).toBeVisible();
    const panel = page.locator("#chatgpt-sign-in"), status = panel.locator("[data-chatgpt-status]");
    await expect(panel).toHaveCount(0);
    await expect(page.locator("#enrollment-credential-note")).toBeVisible();
    await page.getByLabel(/^Provider \*/).selectOption("chatgpt");
    await expect(status).toHaveText(c["not-signed-in"]);
    await expect(panel).toContainText(c.enrollmentHint);
    // Not signed in: Continue still opens the next step.
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Environment", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Back", exact: true }).click();
    await panel.getByRole("button", { name: c.start, exact: true }).click();
    await expect(panel.getByLabel(c.code, { exact: true })).toHaveValue("ABCD-1234");
    await expect(panel.getByRole("link", { name: c.link, exact: true })).toHaveAttribute("href", "https://auth.openai.com/codex/device");
    await expect(panel).toContainText(c.waiting);
    await page.screenshot({ path: info.outputPath("enrollment-ai-access-device-code.png"), fullPage: true });
    // Opening OpenAI's page in a new tab does not ask to discard the draft.
    let dialogs = 0;
    page.on("dialog", dialog => { dialogs++; void dialog.dismiss(); });
    const popup = page.waitForEvent("popup");
    await panel.getByRole("link", { name: c.link, exact: true }).click();
    await (await popup).close();
    expect(dialogs).toBe(0);
    // Pending: Continue opens the next step and the sign-in keeps waiting.
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Environment", exact: true })).toBeVisible();
    const server = await configurationResponse(await page.request.get("/api/v1/chatgpt-sign-in"), page.request);
    expect((await server.json()).pending).toBe(true);
    // Back again: the panel shows the same code from the server's status.
    await page.getByRole("button", { name: "Back", exact: true }).click();
    await expect(panel.getByLabel(c.code, { exact: true })).toHaveValue("ABCD-1234");
    // A quick approval signs the server in within the same step.
    expect((await page.request.post("/__e2e__/chatgpt?approve_after=2", { headers: { "X-ADORE-E2E": "local-test" } })).ok()).toBe(true);
    await panel.getByRole("button", { name: c.cancel, exact: true }).click();
    await expect(status).toHaveText(c["not-signed-in"]);
    await panel.getByRole("button", { name: c.start, exact: true }).click();
    await expect(status).toHaveText(c["signed-in"], { timeout: 15_000 });
    await expect(panel.getByRole("status")).toHaveText(c.signedIn);
    await expect(page.getByRole("heading", { name: "AI access", exact: true })).toBeVisible();
  } finally { await chatgptFixture(page, 4); }
});

test("a failed sign-in check corrects in AI access with the sign-in panel focused", async ({ page }) => {
  test.setTimeout(90_000);
  await enter(page);
  try {
    await chatgptFixture(page, 4);
    await repository(page, "chatgpt-check");
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await page.getByLabel(/^Provider \*/).selectOption("chatgpt");
    for (let i = 0; i < 3; i++) await page.getByRole("button", { name: "Continue", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Verification", exact: true })).toBeVisible();
    await validate(page);
    const signIn = page.locator(".enrollment li").filter({ has: page.getByText("ChatGPT sign-in", { exact: true }) });
    await expect(signIn).toContainText("Failed");
    await expect(signIn).toContainText(enrollmentCopy.en.checkHelp.executor_sign_in);
    await signIn.getByRole("button", { name: "Correct this step", exact: true }).click();
    await expect(page.getByRole("heading", { name: "AI access", exact: true })).toBeVisible();
    await expect(page.locator("#chatgpt-sign-in")).toBeFocused();
    for (let i = 0; i < 3; i++) await page.getByRole("button", { name: "Continue", exact: true }).click();
    await validate(page);
    const git = page.locator(".enrollment li").filter({ has: page.getByText("Git", { exact: true }) });
    await git.getByRole("button", { name: "Correct this step", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Repository and identity", exact: true })).toBeVisible();
  } finally { await chatgptFixture(page, 4); }
});

test("an ended session during enrollment returns to the sign-in form", async ({ page }) => {
  await enter(page);
  await page.getByLabel("Repository URL", { exact: false }).fill("https://gitlab.example/group/project.git");
  // Only the wizard's own request learns the session ended; App confirms it with /me.
  const ended = { status: 401, json: { detail: { code: "authentication_required" } } };
  await page.route("**/api/v1/projects/repository-source", route => route.fulfill(ended));
  await page.route("**/api/v1/me", route => route.fulfill(ended));
  await page.getByRole("button", { name: "Read repository", exact: true }).click();
  await expect(page.getByLabel("Username", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign in", exact: true })).toBeVisible();
});

test("a missing ADORE-managed image is reported as prepared at creation, not as a failed check", async ({ page }) => {
  await page.route("**/api/v1/executor-images?*", route => route.fulfill({ json: {
    runtime: new URL(route.request().url()).searchParams.get("runtime"), available: true, images: ["other:1"] } }));
  await enter(page);
  const previewResponse = page.waitForResponse(response => response.url().endsWith("/setup-preview"));
  await verification(page, "e2e-managed-image");
  await validate(page);
  const preview = await (await configurationResponse(await previewResponse, page.request)).json();
  const checks = { git: true, forge_cli: true, forge_auth: true, container_runtime: true, executor_cli: false,
    egress_proxy: true };
  await page.route("**/setup-check", route => route.fulfill({ json: {
    status: "failed", workflow: "not-inspected", auth_bound: false, draft_revision: preview.revision,
    revision: preview.config_revision, evidence_token: "e".repeat(64),
    checked_at: "2026-01-01T00:00:00Z", required_checks: Object.keys(checks), checks,
  } }));
  await page.getByRole("button", { name: "Recheck environment", exact: true }).click();
  const imageCheck = page.getByRole("listitem").filter({ has: page.getByText("Coding agent in image", { exact: true }) });
  await expect(imageCheck).toContainText("Prepared when the project is created");
  await expect(imageCheck).not.toContainText("Failed");
  await expect(imageCheck.getByRole("button")).toHaveCount(0);
  await expect(page.locator(".verify-action [role=status]")).not.toContainText("Failed");
  // The network proxy image is built at creation too.
  await page.unroute("**/setup-check");
  await page.route("**/setup-check", route => route.fulfill({ json: {
    status: "failed", workflow: "not-inspected", auth_bound: false, draft_revision: preview.revision,
    revision: preview.config_revision, evidence_token: "e".repeat(64), checked_at: "2026-01-01T00:00:00Z",
    required_checks: Object.keys(checks), checks: { ...checks, executor_cli: true, egress_proxy: false },
  } }));
  await page.getByRole("button", { name: "Recheck environment", exact: true }).click();
  const proxyCheck = page.getByRole("listitem").filter({ has: page.getByText("Network proxy image", { exact: true }) });
  await expect(proxyCheck).toContainText("Prepared when the project is created");
  await expect(page.getByText(/Dockerfile/)).toHaveCount(0);
});
