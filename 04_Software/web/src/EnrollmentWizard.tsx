import { settingDefault, settingLimit, validSettingNumber, settingConstraints } from "./settingLimits.ts";
import { azureCopy } from "./azureDevops";
import { postProjectRoute } from "./projectRoutes";
import { useEffect, useRef, useState, type FormEvent } from "react";
import type { Locale, MessageKey } from "./i18n";
import { ApiError, describeError } from "./errors";
import { enrollmentCopy } from "./enrollmentCopy";
import { localCopy } from "./localExecution";
import { setupCopy } from "./setupCopy";
import { ContainerRuntimePicker } from "./ContainerRuntimePicker";
import { enrollmentFlowCopy } from "./enrollmentFlowCopy";
import { CloneLocation } from "./HostFolderPicker";
import { localFailureText, validLocalProbe, type LocalProbe } from "./localDiagnostics";
import { proposeImage, readServerImages, type ServerImages } from "./serverImages";
import { forgeLabelsCopy, LabelReportView, validLabelReport, type LabelReport } from "./ForgeLabels";
import { settingDisplayLabel } from "./settingLabels";
import { settingPurpose, settingVisible, PURPOSE_GROUPS } from "./settings";
import { pipelineFailureValue, publicationValue, settingsCopy } from "./settingsCopy";
import { HelpLink } from "./HelpCenter";
import { applyConnectionChange, CUSTOM, CHATGPT, DEFAULT_OPENAI_MODEL, DEFAULT_OPENAI_THINKING, ENDPOINT_APIS, connectionCopy, providerModels, providerThinking, thinkingCopy, providerName, providerVariable, readProviderCatalog, validEndpointUrl, type Connection, type ProviderCatalog } from "./agentConnection";
import { CONTEXT_TOPICS } from "./help/topics.ts";
import { readinessKeys, validReadinessMeasurement, validWorkflow, type RepositoryWorkflow } from "./readiness";
import { readinessCheckLabel, WorkflowInformation } from "./ReadinessEvidence";
import { EnvironmentProgress } from "./EnvironmentProgress";
import { ChatGptSignIn } from "./ChatGptSignIn";
import { chatgptCopy, type ChatGptActions } from "./chatgptCopy";
import { environmentCopy, environmentFailure, prepareEnvironment, type EnvironmentProgress as Progress } from "./environmentPreparation";

type Draft = {
  clone_url: string; name: string; display_name: string; description: string; kind: string; repo: string;
  organization: string; project: string; area_path: string;
  repo_path: string; target_branch: string; login: string; provider: string; model: string; thinking: string;
  endpoint_base_url: string; endpoint_api: string;
  runtime: string; image: string; auth_mode: string; env_keys: string; reviewers: string;
  execution_backend: string; local_path: string;
  ready_label: string; approval_label: string; max_iterations: string;
  max_wall_clock_seconds: string; max_cost_usd: string; max_files_touched: string;
};
type FieldName = keyof Draft;
type Finding = { code: string; field: string; remediation: string };
type Preview = { structural_valid: boolean; issues: Finding[]; revision: string | null;
  config_revision: string | null; review: Record<string, unknown> | null;
  workflow?: RepositoryWorkflow; defaults?: { key: string; value: unknown }[] };
type Verification = { status: "failed" | "partial" | "verified"; draft_revision: string; revision: string; local_probe?: LocalProbe;
  checked_at: string; workflow: RepositoryWorkflow; evidence_token: string; required_checks: string[]; auth_bound: boolean; checks: Record<string, boolean | null> };
type Created = { id: string; name: string; display_name: string; pickup_state: string; paused: boolean };
/** What Read repository found for a repository URL; nothing is written on the server yet. */
type Detected = { url: string; kind: string | null; login: string; repo: string; organization?: string; project?: string; default_branch: string | null;
  branches: string[]; name: string; display_name: string; repo_path: string; clone: "new" | "existing" };
/** Mirror the bounded Git short-ref contract before displaying server choices. */
const validBranch = (name: unknown): name is string => typeof name === "string" && name.length > 0 && name.length <= 1024
  && name !== "@" && !/^[-/]|[/.]$/.test(name) && !/[\x00-\x20\x7f~^:?*\[]/.test(name)
  && !["..", "//", "@{", "\\", "\ufffd"].some(part => name.includes(part))
  && name.split("/").every(part => !part.startsWith(".") && !part.endsWith(".lock"));
const validDetected = (value: unknown): value is Detected => {
  const item = value as Detected;
  return !!item && typeof item.url === "string" && (item.kind === null || ["gitlab", "github", "gitea", "azure_devops"].includes(item.kind))
    && (item.kind !== "azure_devops" || typeof item.organization === "string" && typeof item.project === "string")
    && typeof item.login === "string" && typeof item.repo === "string" && (item.default_branch === null || typeof item.default_branch === "string")
    && Array.isArray(item.branches) && item.branches.length <= 10_000 && item.branches.every(validBranch)
    && new Set(item.branches).size === item.branches.length
    && (item.default_branch === null || item.branches.includes(item.default_branch))
    && /^[a-z0-9][a-z0-9._-]{0,63}$/.test(item.name) && typeof item.display_name === "string" && typeof item.repo_path === "string"
    && ["new", "existing"].includes(item.clone);
};
/** A default value as Settings shows it. */
function shownValue(key: string, value: unknown, locale: Locale): string {
  if (key === "delivery.draft") return publicationValue(value, locale) ?? String(value);
  const failure = key === "review.on_pipeline_failure" ? pipelineFailureValue(value, locale) : null;
  if (failure !== null) return failure;
  if (value === "" || value === null || value === undefined) return "—";
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

/** Read-only list of the settings that keep ADORE's defaults, grouped like Settings. */
function DefaultSettings({ defaults, locale, backend }: {
  defaults?: { key: string; value: unknown }[]; locale: Locale; backend: string;
}) {
  const c = enrollmentCopy[locale];
  // Same visibility as Settings for this project's backend.
  const rows = (Array.isArray(defaults) ? defaults : []).filter(item => typeof item?.key === "string" && settingVisible(item.key, false, backend));
  if (!rows.length) return null;
  return <details className="enrollment-review enrollment-defaults">
    <summary>{c.defaultsTitle} ({rows.length})</summary>
    {PURPOSE_GROUPS.map(group => {
      const items = rows.filter(item => settingPurpose(item.key) === group);
      return items.length > 0 && <section key={group}><h4>{settingsCopy[locale][group as keyof typeof settingsCopy.en] as string}</h4>
        <dl>{items.map(item => <div key={item.key}><dt>{settingDisplayLabel(item.key, locale)}</dt><dd>{shownValue(item.key, item.value, locale)}</dd></div>)}</dl></section>;
    })}
  </details>;
}

/** Locale-neutral example values shown in empty fields. */
const examples: Partial<Record<string, string>> = { clone_url: "https://github.com/owner/repository",
  organization: "https://dev.azure.com/contoso", project: "Payments", area_path: "Payments\\Backend",
  login: "gitea-main", repo_path: "/home/adore/repos/payments", target_branch: "main", model: DEFAULT_OPENAI_MODEL,
  endpoint_base_url: "http://192.168.1.20:1234/v1",
  reviewers: "alice, bob", env_keys: "OPENAI_API_KEY" };
class SetupError extends ApiError {
  constructor(code: string, readonly findings: Finding[]) { super(code); }
}
const initial: Draft = { organization: "", project: "", area_path: "", clone_url: "", name: "", display_name: "", description: "", kind: "gitlab", repo: "", repo_path: "",
  execution_backend: "container", local_path: "",
  target_branch: "main", login: "", provider: "openai", model: DEFAULT_OPENAI_MODEL, thinking: DEFAULT_OPENAI_THINKING, endpoint_base_url: "", endpoint_api: "",
  runtime: "docker", image: "adore-executor-base:1.0.0",
  auth_mode: "api-key", env_keys: "", reviewers: "", ready_label: "agent-ready", approval_label: "agent-approved",
  max_iterations: settingDefault("budgets.max_iterations"), max_wall_clock_seconds: settingDefault("budgets.max_wall_clock_seconds"), max_cost_usd: settingDefault("budgets.max_cost_usd"), max_files_touched: settingDefault("budgets.max_files_touched") };
/** Fields per step: 1 repository and identity, 2 AI access, 3 environment, 4 rules and limits, 5 check, 6 review. */
const fields: FieldName[][] = [[], ["clone_url", "display_name", "name", "description", "kind", "repo", "organization", "project", "area_path", "login", "repo_path", "target_branch"],
  ["provider", "model", "thinking", "endpoint_base_url", "endpoint_api"],
  ["execution_backend", "runtime", "image", "local_path", "auth_mode", "env_keys"],
  ["ready_label", "approval_label", "reviewers", "max_iterations", "max_wall_clock_seconds", "max_cost_usd", "max_files_touched"], []];
const CHECK = 5, REVIEW = 6;
/** The wizard has no status poll of its own for the sign-in panel to hold. */
const holdNothing = () => undefined;
const numeric = ["max_iterations", "max_wall_clock_seconds", "max_cost_usd", "max_files_touched"] as const;
const digest = (value: unknown): value is string => typeof value === "string" && /^[0-9a-f]{64}$/.test(value);
const isFindings = (value: unknown): value is Finding[] => Array.isArray(value) && value.every(item =>
  item && typeof item.code === "string" && typeof item.field === "string" && typeof item.remediation === "string");
const payload = (draft: Draft): Omit<Draft, typeof numeric[number] | "env_keys"> & {
  env_keys: string[]; max_iterations: number; max_wall_clock_seconds: number; max_cost_usd: number; max_files_touched: number;
} => ({ ...draft, env_keys: draft.auth_mode === "existing" ? [] :
  draft.env_keys.split(",").map(value => value.trim()).filter(Boolean),
  max_iterations: Number(draft.max_iterations), max_wall_clock_seconds: Number(draft.max_wall_clock_seconds),
  max_cost_usd: Number(draft.max_cost_usd), max_files_touched: Number(draft.max_files_touched) });
/** Draft fields that make up the agent connection, by their connection name. */
/** The network proxy image ADORE builds itself (`branding.EGRESS_PROXY_IMAGE`). */
const EGRESS_PROXY_IMAGE = "adore-egress-proxy:1.0.0";
const connectionFields: Partial<Record<FieldName, keyof Connection>> = { provider: "provider", model: "model", thinking: "thinking",
  endpoint_base_url: "base_url", endpoint_api: "api" };
/** One connection edit applied with the shared change rules, returned as draft fields. */
const connectionDraft = (draft: Draft, field: keyof Connection, value: string): Pick<Draft, "provider" | "model" | "thinking" | "endpoint_base_url" | "endpoint_api"> => {
  const next = applyConnectionChange({ provider: draft.provider, model: draft.model, thinking: draft.thinking,
    base_url: draft.endpoint_base_url, api: draft.endpoint_api }, { [field]: value });
  return { provider: next.provider, model: next.model, thinking: next.thinking, endpoint_base_url: next.base_url, endpoint_api: next.api };
};
const fieldFor = (path: string): FieldName | undefined => {
  const aliases: Record<string, FieldName> = { "executor.env_keys": "env_keys", "worktree.repo_path": "repo_path",
    "platform.repo": "repo", "container.runtime": "runtime", "container.image": "image",
    "executor.model": "model", "executor.thinking": "thinking", "executor.provider": "provider", "executor.endpoint.base_url": "endpoint_base_url",
    "executor.endpoint.api": "endpoint_api", "executor.endpoint": "endpoint_base_url",
    "delivery.reviewers": "reviewers", "delivery.target_branch": "target_branch" };
  const first = path.split(".")[0], last = path.split(".").at(-1) ?? path;
  return aliases[path] ?? (path in initial ? path as FieldName : first in initial ? first as FieldName :
    last in initial ? last as FieldName : undefined);
};

/** Validate the whole response before any default or candidate is applied. */
const validPreview = (value: Preview, draft: Draft): boolean => {
  return !!value && typeof value.structural_valid === "boolean" && isFindings(value.issues)
    && value.structural_valid === (value.issues.length === 0)
    && (!value.structural_valid || validWorkflow(value.workflow) && digest(value.revision) && digest(value.config_revision)
      && !!value.review && value.review.name === draft.name && value.review.display_name === draft.display_name
      && ["config_path", "store_root", "worktree_root"].every(key => typeof value.review?.[key] === "string"));
};

/** The same evidence contract applies to manual checks and refreshed post-build checks. */
function validVerification(value: Verification, draft: Pick<Draft, "provider" | "execution_backend">, preview: Preview): boolean {
  const expected = [...readinessKeys,
    ...(draft.provider === CHATGPT ? ["executor_sign_in"] : []), ...(draft.execution_backend === "container" ? ["egress_proxy"] : [])];
  return !!value && ["failed", "partial", "verified"].includes(value.status) && value.draft_revision === preview.revision
    && value.revision === preview.config_revision && value.auth_bound === false && digest(value.evidence_token) && typeof value.checked_at === "string"
    && Number.isFinite(Date.parse(value.checked_at)) && !!value.checks
    && (draft.execution_backend !== "local" || validLocalProbe(value.local_probe, value.checks.executor_cli === true))
    && validReadinessMeasurement(value, expected)
    && [...value.required_checks].sort().join() === [...expected].sort().join();
}

/** Mounted memory-only enrollment; server owns canonical setup and stopped publication. */
export function EnrollmentWizard({ locale, csrf, t, onCancel, onOpen, onCreated, registerGuard, chatgpt }: {
  locale: Locale; csrf: string; t: (key: MessageKey) => string; onCancel: () => void;
  onOpen: (id: string) => void; onCreated: () => void;
  registerGuard: (guard: (() => boolean) | null) => void;
  /** The server's ChatGPT sign-in routes, shown in AI access while ChatGPT is the provider. */
  chatgpt?: ChatGptActions;
}) {
  const c = enrollmentCopy[locale], flow = enrollmentFlowCopy[locale];
  const [draft, setDraft] = useState<Draft>(initial);
  // Enrollment starts at Repository and identity; the clone requirement is that step's clone-path help.
  const [step, setStep] = useState(1);
  // Step 1 reads a repository URL; an existing clone is reused when its path is the clone path.
  const [detected, setDetected] = useState<Detected | null>(null);
  const [detecting, setDetecting] = useState(false);
  // Tagged images on the server for the chosen runtime (suggestions, never a limit).
  const [images, setImages] = useState<ServerImages | null>(null);
  const [catalog, setCatalog] = useState<ProviderCatalog | null>(null);
  const proposedImage = useRef("");
  const selectedBranch = useRef<{ url: string; branch: string } | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [verification, setVerification] = useState<Verification | null>(null);
  const [stale, setStale] = useState(false);
  const [reviewed, setReviewed] = useState<{ draft: ReturnType<typeof payload>; preview: Preview } | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [failure, setFailure] = useState<unknown>(null);
  const [environment, setEnvironment] = useState<Progress | null>(null);
  const [busy, setBusy] = useState<"preview" | "probe" | "create" | null>(null);
  const [created, setCreated] = useState<Created | null>(null);
  // Create the project's labels in the repository right after creation (on by default).
  const [createLabels, setCreateLabels] = useState(true);
  const [labelResult, setLabelResult] = useState<{ report?: LabelReport; error?: unknown } | null>(null);
  const generation = useRef(0);
  const operation = useRef<"preview" | "probe" | "create" | null>(null);
  const dirty = useRef(false);
  const alive = useRef(true);
  const heading = useRef<HTMLHeadingElement>(null);
  const summary = useRef<HTMLDivElement>(null);
  const focusTarget = useRef<string | null>(null);

  const guard = () => {
    if (operation.current === "create") { heading.current?.focus(); return false; }
    if (!dirty.current) return true;
    if (!window.confirm(c.loss)) return false;
    dirty.current = false;
    return true;
  };
  useEffect(() => {
    registerGuard(guard);
    const unload = (event: BeforeUnloadEvent) => {
      if (dirty.current || operation.current === "create") { event.preventDefault(); event.returnValue = ""; }
    };
    // Capture links from project context as well as the shared shell.
    const click = (event: MouseEvent) => {
      const link = (event.target as Element).closest?.("a[href]") as HTMLAnchorElement | null;
      // A link opening a new tab (such as the ChatGPT sign-in page) leaves the draft in place.
      if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || link.target === "_blank" ||
        link.getAttribute("href")?.startsWith("#")) return;
      if (!guard()) { event.preventDefault(); event.stopPropagation(); }
    };
    window.addEventListener("beforeunload", unload);
    document.addEventListener("click", click, true);
    return () => {
      registerGuard(null); window.removeEventListener("beforeunload", unload);
      document.removeEventListener("click", click, true);
    };
  }, [locale, registerGuard]);
  useEffect(() => { alive.current = true; return () => { alive.current = false; generation.current++; }; }, []);
  useEffect(() => { if (created) heading.current?.focus(); }, [created]);
  useEffect(() => {
    const target = focusTarget.current;
    const element = target ? document.getElementById(target) : null;
    focusTarget.current = null;
    if (element) { element.closest("details")?.setAttribute("open", ""); element.focus(); }
    else heading.current?.focus({ preventScroll: true });
  }, [step]);
  useEffect(() => { if (findings.length || failure) summary.current?.focus(); }, [findings, failure]);

  const move = (next: number, field?: FieldName) => {
    if (operation.current === "create") return;
    if (operation.current) { generation.current++; operation.current = null; setBusy(null); }
    focusTarget.current = field ? "enroll-" + field : null;
    setStep(next);
    if (next === step) {
      if (field) { const element=document.getElementById("enroll-" + field); element?.closest("details")?.setAttribute("open", ""); element?.focus(); }
      else heading.current?.focus();
    }
  };
  const correct = (finding: Finding) => {
    const field = fieldFor(finding.field);
    const target = field ? fields.findIndex(group => group.includes(field)) : CHECK;
    move(Math.max(1, target), field);
  };
  /** A failed check opens the step that fixes it; the sign-in check focuses the sign-in panel. */
  const correctCheck = (key: string) => {
    if (["git", "forge_cli", "forge_auth"].includes(key)) { move(1); return; }
    if (key !== "executor_sign_in") { move(3); return; }
    move(2);
    focusTarget.current = "chatgpt-sign-in";
  };
  const change = (field: FieldName, value: string) => {
    setEnvironment(null);
    dirty.current = true; generation.current++;
    if (preview || verification || reviewed) setStale(true);
    setPreview(null); setVerification(null); setReviewed(null); setFindings([]); setFailure(null);
    operation.current = null; setBusy(null);
    const prefilled = field === "clone_url" && detected ? detected.display_name : null;
    if (field === "clone_url") { setDetected(null); selectedBranch.current = null; }
    if (field === "target_branch") selectedBranch.current = { url: draft.clone_url.trim(), branch: value };
    setDraft(current => ({ ...current, [field]: value,
      ...(prefilled !== null && current.display_name === prefilled ? { display_name: "" } : {}),
      // A new URL needs a new read and a new derived ID.
      ...(field === "clone_url" ? { name: "", repo: "", repo_path: "", target_branch: "" } : {}),
      ...(connectionFields[field] ? connectionDraft(current, connectionFields[field], value) : {}) }));
  };
  const validateLocal = (groups: number[]) => {
    const errors: Finding[] = [];
    for (const key of groups.flatMap(index => fields[index])) {
      if (["description", "login", "local_path", "name", "thinking"].includes(key)
          || key === "reviewers" && !draft.reviewers.trim()
          || key === "env_keys" && !draft.env_keys.trim()
          || key === "repo"
          || ["organization", "project", "area_path"].includes(key) && draft.kind !== "azure_devops"
          || key === "auth_mode" && draft.execution_backend === "local"
        || key.startsWith("local_") && draft.execution_backend !== "local"
          || ["runtime", "image"].includes(key) && draft.execution_backend === "local"
          || key === "env_keys" && draft.auth_mode === "existing"
          || key.startsWith("endpoint_") && draft.provider !== CUSTOM) continue;
      const value = draft[key];
      let valid = !!value.trim();
      if (key === "clone_url") valid = !!detected && detected.url === value;
      if (key === "target_branch") valid = !!detected?.branches.includes(value);
      if (key === "kind") valid = ["gitlab", "github", "gitea", "azure_devops"].includes(value);
      if (key === "organization") valid = /^https:\/\/dev\.azure\.com\/[A-Za-z0-9][A-Za-z0-9-]{0,49}$/.test(value);
      if (key === "area_path") valid = value.startsWith(draft.project + "\\") && value.length > draft.project.length + 1;
      if (key === "name") valid = /^[a-z0-9][a-z0-9._-]{0,63}$/.test(value);
      if (key === "display_name") valid = value === value.trim() && value.length > 0 && value.length <= 120 &&
        !/[\p{Cc}\p{Cf}]/u.test(value);
      if (key === "env_keys") valid = value.split(",").every(name => /^[A-Z][A-Z0-9_]{0,63}$/.test(name.trim()));
      if (key === "model") valid = /^[A-Za-z0-9~][A-Za-z0-9._:/@+~-]{0,199}$/.test(value);
      if (key === "endpoint_base_url") valid = validEndpointUrl(value);
      if (key === "endpoint_api") valid = ENDPOINT_APIS.includes(value);
      if (numeric.includes(key as typeof numeric[number])) {
        const number = Number(value); valid = !!value.trim() && Number.isFinite(number) &&
          validSettingNumber(`budgets.${key}`, number, draft.provider);
      }
      if (!valid) errors.push({ code: "invalid_input", field: key, remediation: c.invalid });
    }
    setFindings(errors); setFailure(null);
    return errors.length === 0;
  };
  const call = (path: string, body: unknown): Promise<unknown> => postProjectRoute(path, body, csrf,
    (code, issues) => new SetupError(code, isFindings(issues) ? issues : []));
  const reject = (cause: unknown) => {
    setFailure(cause);
    setFindings(cause instanceof SetupError ? cause.findings : []);
  };
  useEffect(() => {
    if (step !== 3 || draft.execution_backend !== "container") return;
    let active = true;
    setImages(null);
    void readServerImages(draft.runtime).then(value => { if (active) setImages(value); });
    return () => { active = false; };
  }, [step, draft.execution_backend, draft.runtime]);
  useEffect(() => {
    if (step !== 2 || catalog) return;
    let active = true;
    void readProviderCatalog().then(value => { if (active) setCatalog(value); });
    return () => { active = false; };
  }, [step, catalog]);
  useEffect(() => {
    // Replace only the built-in default or an earlier proposal, never a typed image.
    if (!images?.available || ![initial.image, "", proposedImage.current].includes(draft.image)) return;
    const next = proposeImage(images.images, "pi");
    // A proposal is not a user edit: it keeps confirmations and is skipped once a preview exists.
    if (next && next !== draft.image && !preview) { proposedImage.current = next; setDraft(current => ({ ...current, image: next })); }
  }, [images]);
  const readRepository = async () => {
    if (detecting) return;
    if (!draft.clone_url.trim()) { setFindings([{ code: "invalid_input", field: "clone_url", remediation: c.readFirst }]); return; }
    const token = generation.current;
    setDetecting(true); setDetected(null); setFailure(null); setFindings([]);
    try {
      const value = await call("repository-source", { url: draft.clone_url.trim() });
      if (!alive.current || token !== generation.current) return;
      if (!validDetected(value) || value.url !== draft.clone_url.trim()) throw new ApiError("unexpected_response");
      dirty.current = true; generation.current++;
      if (preview || verification || reviewed) setStale(true);
      setPreview(null); setVerification(null); setReviewed(null);
      setDetected(value);
      const selected = selectedBranch.current;
      const keepBranch = selected?.url === value.url && value.branches.includes(selected.branch);
      if (!keepBranch) selectedBranch.current = null;
      setDraft(current => ({ ...current, clone_url: value.url, name: value.name, repo: value.repo, repo_path: value.repo_path,
        kind: value.kind ?? "", login: value.login,
        organization: value.organization ?? "", project: value.project ?? "", area_path: "",
        target_branch: keepBranch && selected ? selected.branch : value.default_branch ?? "",
        display_name: current.display_name.trim() ? current.display_name : value.display_name }));
    } catch (cause) { if (alive.current && token === generation.current) reject(cause); }
    finally { if (alive.current) setDetecting(false); }
  };
  const runValidation = async () => {
    if (operation.current || !validateLocal([1, 2, 3, 4, CHECK])) return;
    const token = generation.current;
    operation.current = "probe"; setBusy("probe"); setFailure(null); setReviewed(null);
    setPreview(null); setVerification(null);
    try {
      const candidate = await call("setup-preview", payload(draft)) as Preview;
      if (!alive.current || token !== generation.current) return;
      if (!validPreview(candidate, draft)) throw new ApiError("unexpected_response");
      setPreview(candidate); setFindings(candidate.issues); setStale(false);
      if (!candidate.structural_valid || !candidate.revision) return;
      const value = await call("setup-check", { ...payload(draft), revision: candidate.revision }) as Verification;
      if (!alive.current || token !== generation.current) return;
      if (!validVerification(value, draft, candidate)) throw new ApiError("unexpected_response");
      setVerification(value);
    } catch (cause) { if (alive.current && token === generation.current) reject(cause); }
    finally { if (alive.current && token === generation.current) { operation.current = null; setBusy(null); } }
  };
  // Each visit checks this exact draft once; retries are an explicit user action.
  useEffect(() => { if (step === CHECK) void runValidation(); }, [step]);
  const confirm = async () => {
    if (operation.current || !reviewed?.preview.revision) return;
    operation.current = "create"; setBusy("create"); setFailure(null); setFindings([]);
    const token = generation.current;
    try {
      const body = { ...reviewed.draft, revision: reviewed.preview.revision };
      setEnvironment(null);
      await prepareEnvironment(() => call("setup-environment", body), setEnvironment,
        () => alive.current && token === generation.current);
      // Builds can outlive the original evidence token. Refresh measured evidence
      // after preparation rather than publishing stale missing-image checks.
      let fresh = verification;
      if (verification) {
        fresh = await call("setup-check", body) as Verification;
        if (!validVerification(fresh, reviewed.draft, reviewed.preview)) throw new ApiError("unexpected_response");
        if (!alive.current || token !== generation.current) return;
        setVerification(fresh);
      }
      const value = await call("setup-create", { ...body, ...(fresh ? { evidence_token: fresh.evidence_token } : {}) }) as Created;
      if (!alive.current || token !== generation.current) return;
      if (!value || !/^[0-9a-f]{32}$/.test(value.id) || value.name !== reviewed.draft.name ||
        value.display_name !== reviewed.draft.display_name || !value.paused || value.pickup_state !== "stopped")
        throw new ApiError("unexpected_response");
      dirty.current = false; setCreated(value); onCreated();
      if (createLabels) {
        // A label failure is shown; the project stays created.
        // The project exists now; a changed clone source must not block its labels.
        void call(encodeURIComponent(value.id) + "/labels/ensure", {})
          .then(result => { if (alive.current) setLabelResult(validLabelReport(result) ? { report: result } : { error: new ApiError("unexpected_response") }); })
          .catch(cause => { if (alive.current) setLabelResult({ error: cause }); });
      }
    } catch (cause) { if (alive.current && token === generation.current) {
      if (!environmentFailure(cause)) setReviewed(null);
      reject(cause);
    } }
    finally { if (alive.current && token === generation.current) { operation.current = null; setBusy(null); } }
  };
  const labels: Record<FieldName, string> = {
    execution_backend: c.runsIn, local_path: localCopy[locale].path,
    clone_url: c.url, name: c.id, display_name: c.display, description: t("description"), kind: t("forge"), repo: t("repository"),
    organization: azureCopy[locale].organization, project: azureCopy[locale].project, area_path: azureCopy[locale].area_path,
    login: "Gitea tea login", repo_path: t("clonePath"), target_branch: t("targetBranch"),
    provider: connectionCopy[locale].provider, model: connectionCopy[locale].model, thinking: thinkingCopy[locale].label,
    endpoint_base_url: connectionCopy[locale].baseUrl, endpoint_api: connectionCopy[locale].api,
    runtime: t("runtime"), image: t("image"),
    auth_mode: t("authMode"), env_keys: c.env, reviewers: t("reviewers"), ready_label: c.ready, approval_label: c.approval,
    max_iterations: c.iterations, max_wall_clock_seconds: c.seconds, max_cost_usd: c.cost, max_files_touched: c.files,
  };
  const helpId = (key: FieldName) => ["clone_url", "kind", "target_branch", "repo", "repo_path"].includes(key) ? "url" :
    ["name", "display_name", "description"].includes(key) ? "identity" : key === "login" ? "login" :
    ["env_keys", "auth_mode"].includes(key) ? "credentials" : ["provider", "model", "thinking", "endpoint_base_url", "endpoint_api"].includes(key) ? "agent"
    : fields[3].includes(key) ? "environment" :
    numeric.includes(key as typeof numeric[number]) ? "limits" : "rules";
  const modelOptions = providerModels(draft.provider, catalog);
  const control = (key: FieldName) => {
    if (["organization", "project", "area_path"].includes(key) && draft.kind !== "azure_devops") return null;
    if (key === "auth_mode" || key === "login" && draft.kind !== "gitea"
        || key.startsWith("local_") && draft.execution_backend !== "local"
        || ["runtime", "image"].includes(key) && draft.execution_backend === "local"
        || key.startsWith("endpoint_") && draft.provider !== CUSTOM) return null;
    if (key === "repo_path" && detected) return <CloneLocation key={key} value={draft.repo_path} automatic={detected.repo_path}
      label={labels.repo_path} locale={locale} onChange={path=>change("repo_path",path)}
      invalid={findings.some(item=>fieldFor(item.field)==="repo_path")}/>;
    if (key === "runtime") return <div className="enrollment-field" key={key}>
      <label htmlFor="enroll-runtime">{labels.runtime}<span aria-hidden="true"> *</span></label>
      <ContainerRuntimePicker id="enroll-runtime" value={draft.runtime} label={labels.runtime}
        descriptionId="" locale={locale} disabled={busy === "create"}
        autoSelect onChange={value => change("runtime", value)} />
    </div>;
    const options: Partial<Record<FieldName, string[]>> = { kind: [...(draft.kind ? [] : [""]), "gitlab", "github", "gitea", "azure_devops"],
      target_branch: detected ? [...(detected.default_branch ? [detected.default_branch] : []),
        ...detected.branches.filter(branch => branch !== detected.default_branch)] : undefined,
      // A cloned WSL-wrapped runtime stays selectable instead of silently showing docker.
      execution_backend: ["container", "local"], runtime: ["docker", "podman", ...(draft.runtime && !["docker", "podman"].includes(draft.runtime) ? [draft.runtime] : [])],
      auth_mode: ["api-key"],
      provider: [...new Set([draft.provider, CUSTOM, CHATGPT, ...(catalog?.providers.map(item => item.id) ?? [])])].filter(Boolean),
      endpoint_api: ENDPOINT_APIS, thinking: ["", ...providerThinking(draft.provider, draft.model, catalog)] };
    const error = findings.some(item => fieldFor(item.field) === key);
    const common = { id: "enroll-" + key, value: draft[key],
      "aria-describedby": [
        ["display_name", "description"].includes(key) ? "enrollment-help-identity" : "",
        error ? "error-" + key : "",
      ].filter(Boolean).join(" ") || undefined,
      "aria-invalid": error || undefined, onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => change(key, event.target.value) };
    return <div className="enrollment-field" key={key}>
      <label htmlFor={common.id}>{labels[key]}{!["description", "login", "local_path", "reviewers", "env_keys", "thinking"].includes(key) && <span aria-hidden="true"> *</span>}</label>
      {options[key] ? <select {...common} required={key === "target_branch"}
        disabled={key === "target_branch" && !detected?.branches.length}>
        {key === "target_branch" && !draft.target_branch && <option value="" disabled>{setupCopy[locale].chooseBranch}</option>}
        {options[key]?.map(value => <option value={value} key={value}>{key === "target_branch" && value === detected?.default_branch ? `${value} (${setupCopy[locale].defaultBranch})`
        : value === "" ? (key === "thinking" ? thinkingCopy[locale].default : c.chooseForge)
        : key === "execution_backend" ? (value === "local" ? c.installed : c.container) : key === "provider" ? providerName(value, catalog, locale) : value}</option>)}</select> :
        <input {...common} type={numeric.includes(key as typeof numeric[number]) ? "number" : "text"}
          step={key === "max_cost_usd" ? "any" : "1"} min={settingLimit(`budgets.${key}`, draft.provider)?.minimum} max={settingLimit(`budgets.${key}`, draft.provider)?.maximum} autoComplete="off"
          placeholder={(key === "display_name" ? c.exampleDisplay : key === "description" ? c.exampleDescription : examples[key]) ? t("examplePrefix") + " " +
            (key === "display_name" ? c.exampleDisplay : key === "description" ? c.exampleDescription : examples[key]) : undefined}
          maxLength={key === "reviewers" ? settingConstraints.reviewers * 256 : key === "endpoint_base_url" ? settingConstraints.endpoint_length : ["ready_label", "approval_label", "display_name"].includes(key) ? settingConstraints.label_length : key === "name" ? 64 : 1024}
          list={key === "image" && images?.available ? "enroll-image-options" : key === "model" && modelOptions.length ? "enroll-model-options" : undefined} />}
      {key === "model" && modelOptions.length > 0 && <datalist id="enroll-model-options">{modelOptions.map(name => <option value={name} key={name} />)}</datalist>}
      {key === "image" && images?.available && <datalist id="enroll-image-options">{images.images.map(name => <option value={name} key={name} />)}</datalist>}
      {key === "target_branch" && detected && (!detected.branches.length || !detected.default_branch) &&
        <p className="field-hint">{!detected.branches.length ? setupCopy[locale].noBranches : setupCopy[locale].noDefaultBranch}</p>}
      {key === "image" && images && (!images.available ? <p className="field-hint">{c.imagesUnavailable}</p>
        : draft.image.trim() && !images.images.includes(draft.image.trim()) && <p className="field-hint" role="status">{
          draft.image.trim() === initial.image ? environmentCopy[locale].automatic : c.imageMissing}</p>)}
      {error && <p className="field-hint" id={"error-" + key}><strong>{c.invalid}</strong></p>}
    </div>;
  };
  const workflow = verification?.workflow ?? preview?.workflow ?? "not-inspected";
  // ADORE builds its own default executor image and the network proxy image when the
  // project is created, so before that their absence is expected, not a failed prerequisite.
  const absent = (image: string) => draft.execution_backend !== "local" && !!images?.available && !images.images.includes(image);
  const awaitsPreparation = (key: string, result: boolean | null) => result === false
    && (key === "executor_cli" ? draft.image.trim() === initial.image && absent(initial.image)
      : key === "egress_proxy" && absent(EGRESS_PROXY_IMAGE));
  const onlyPreparation = !!verification && verification.status === "failed"
    && Object.entries(verification.checks).every(([key, result]) => result !== false || awaitsPreparation(key, result));
  const status = stale ? c.stale : !verification ? c.unverified : onlyPreparation ? c.preparedStatus
    : verification.status === "failed" ? c.failedCheck : verification.status === "partial" ? c.partial : c.verified;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (step >= CHECK || step === 1 && (detecting || !detected) || !validateLocal([step])) return;
    move(step + 1);
  };
  if (created) return <section className="panel enrollment enrollment-complete" role="status">
    <h2 tabIndex={-1} ref={heading}>{c.completion}</h2>
    <p><strong>{created.display_name}</strong> · {created.name}</p><p>{c.stopped}</p>
    {createLabels && <section className="forge-labels" aria-label={forgeLabelsCopy[locale].result}>
      <h3>{forgeLabelsCopy[locale].result}</h3>
      {!labelResult ? <p className="muted">{forgeLabelsCopy[locale].working}</p>
        : labelResult.report ? <LabelReportView report={labelResult.report} locale={locale} />
        : <p className="alert" role="alert">{describeError(locale, labelResult.error)}</p>}
    </section>}
    <button className="primary" onClick={() => onOpen(created.id)}>{c.open}</button>
  </section>;
  return <section className="panel enrollment">
    <nav aria-label={c.stepsLabel}><ol className="enrollment-steps">{c.steps.map((label, index) =>
      <li key={index} aria-current={index + 1 === step ? "step" : undefined}>
        <span>{index + 1}. {label}</span>
      </li>)}</ol></nav>
    <div className="heading-with-help"><h2 tabIndex={-1} ref={heading}>{c.steps[step - 1]}</h2><HelpLink topic={CONTEXT_TOPICS.addProject} locale={locale} /></div>
    {(failure || findings.length > 0) && <div ref={summary} tabIndex={-1} role="alert" className="enrollment-errors">
      <h3>{c.errorTitle}</h3>{!!failure && <p>{describeError(locale, failure)} {c.failed}</p>}
      <ul>{findings.map((item, index) => <li key={index}>
        <button className="text-button" onClick={() => correct(item)}>{fieldFor(item.field) ?
          labels[fieldFor(item.field)!] : c.steps[CHECK - 1]} — {c.correction}</button>
        <p>{item.code === "project_exists" ? c.idExists :
          item.code === "reserved_project_name" ? c.idReserved :
          item.code === "invalid_input" ? c.invalid : fieldFor(item.field) ?
            (helpId(fieldFor(item.field)!) === "url" ? c.urlHelp : c[helpId(fieldFor(item.field)!) as "identity" | "login" |
              "environment" | "credentials" | "rules" | "limits"] ?? connectionCopy[locale].invalid) : c.failed}</p>
        <span> · {item.code}</span>
      </li>)}</ul>
      {!findings.length && step !== CHECK && <button className="text-button" onClick={() => move(CHECK)}>{c.validate}</button>}
    </div>}
    <form onSubmit={submit} noValidate>
      <fieldset disabled={busy === "create"} className="enrollment-fields">
        {step < CHECK && <>
          {step === 1 ? <>
            <div className="enrollment-field enrollment-url">
              <label htmlFor="enroll-clone_url">{c.url}<span aria-hidden="true"> *</span></label>
              <div className="inline-field">
                <input id="enroll-clone_url" value={draft.clone_url} autoComplete="off" maxLength={512}
                  placeholder={t("examplePrefix") + " " + examples.clone_url}
                  aria-describedby="enrollment-help-url"
                  aria-invalid={findings.some(item => fieldFor(item.field) === "clone_url") || undefined}
                  onChange={event => change("clone_url", event.target.value)}
                  onKeyDown={event => { if (event.key === "Enter") { event.preventDefault(); void readRepository(); } }} />
                <button type="button" className={detected ? "ghost" : "primary"} onClick={() => void readRepository()} disabled={detecting} aria-busy={detecting}>{detecting ? c.reading : c.read}</button>
              </div>
              <p id="enrollment-help-url" className="field-hint">{c.urlHint}</p>
            </div>
            <p id="enrollment-help-identity" className="field-hint">{c.identityHint}</p>
            {detected && <section className="enrollment-review detected-source" aria-label={c.detected}>
              <h3>{c.detected}</h3>
              <dl>
                <div><dt>{t("repository")}</dt><dd>{draft.repo}</dd></div>
                <div><dt>{c.id}</dt><dd>{draft.name}</dd></div>
              </dl>
            </section>}
            <p className="visually-hidden" role="status">{detected ? c.detected : ""}</p>
            {detected && <>{detected.kind === null && <p role="note">{c.forgeUnknown}</p>}
              <div className="enrollment-grid">{(["display_name", "description", "kind", "organization", "project", "area_path", "login", "repo_path", "target_branch"] as FieldName[]).map(control)}</div>
              </>}
          </> : step === 2 ? <>
            <p className="field-hint">{c.aiAccessHint}</p>
            <div className="enrollment-grid">{fields[2].map(control)}</div>
            {![CHATGPT, CUSTOM].includes(draft.provider) && providerVariable(draft.provider, catalog) &&
              <p className="field-hint" id="enrollment-credential-note">{c.keyLater.replace("{variable}", providerVariable(draft.provider, catalog)!)}</p>}
            {draft.provider === CHATGPT && chatgpt && <ChatGptSignIn {...chatgpt} locale={locale}
              setPollBlocked={holdNothing} hint={chatgptCopy[locale].enrollmentHint} />}
          </> : step === 3 ? <>
            <div className="enrollment-grid">{(["execution_backend", "runtime", "image", "local_path"] satisfies FieldName[]).map(control)}</div>
            {draft.execution_backend === "local" && <p className="field-hint">{localCopy[locale].account}. {localCopy[locale].agentFix}</p>}
          </> : <div className="enrollment-grid">{fields[step].filter(key=>!key.startsWith("local_")).map(control)}</div>}
          {step === 3 && <details className="enrollment-credentials"><summary>{flow.extras}</summary>
            {control("env_keys")}
          </details>}

        </>}
        {step === CHECK && <>
          {!failure && <WorkflowInformation workflow={workflow} locale={locale} />}
          <div className="verify-action">
            <button type="button" className="ghost" disabled={!!busy} onClick={() => void runValidation()}>{c.recheck}</button>
            <span role="status"><span className={"action-result " + (stale ? "warn" : !verification ? "muted"
              : onlyPreparation ? "warn" : verification.status === "failed" ? "fail" : verification.status === "partial" ? "warn" : "ok")}>{status}</span></span>
          </div>
          {verification && <><p>{c.checked}: {new Date(verification.checked_at).toLocaleString(locale)}</p><ul>{Object.entries(verification.checks).filter(([key]) => draft.execution_backend !== "local" || key !== "container_runtime").map(([key, result]) =>
            {
              const nativeExecutor = draft.execution_backend === "local" && key === "executor_cli";
              const guidance = nativeExecutor ? localFailureText(locale, verification.local_probe)

                : c.checkHelp[key as keyof typeof c.checkHelp];
              if (awaitsPreparation(key, result)) return <li key={key}>
                <strong>{readinessCheckLabel(locale, key)}</strong>: ◷ {c.checkPrepared}</li>;
              return <li key={key}>
                <strong>{nativeExecutor ? c.localExecutor : readinessCheckLabel(locale, key)}</strong>: {result === true ? "✓" : result === false ? "✕" : "?"} {result === true ? c.checkPassed : result === false ? c.checkFailed : c.notChecked}
                {result !== true && guidance && <p>{guidance}</p>}
                {result !== true && <button type="button" className="text-button" onClick={() => correctCheck(key)}>{c.correction}</button>}
              </li>;
            })}</ul></>}
        </>}
        {step === REVIEW && reviewed && <>
          {!failure && <WorkflowInformation workflow={workflow} locale={locale} />}
          {reviewed.draft.execution_backend === "local" && <section className="enrollment-review"><h3>{localCopy[locale].title}</h3><p>{localCopy[locale].notice}</p><p>{localCopy[locale].machine}: {String((reviewed.preview.review?.local_execution as Record<string, unknown>)?.machine ?? "—")} · {localCopy[locale].account}: {String((reviewed.preview.review?.local_execution as Record<string, unknown>)?.account ?? "—")}</p></section>}
          {fields.slice(1, CHECK).map((group, index) => <section className="enrollment-review" key={index}>
            <h3>{c.steps[index]}</h3><button type="button" className="text-button" onClick={() => move(index + 1)}>{c.change} — {c.steps[index]}</button>
            <dl>{group.filter(key => (key !== "auth_mode" && (key !== "env_keys" || reviewed.draft.env_keys.length > 0) && (key !== "clone_url" || !!reviewed.draft.clone_url)) && (!key.startsWith("endpoint_") || reviewed.draft.provider === CUSTOM) && (reviewed.draft.execution_backend === "local" ? !["runtime", "image"].includes(key) : !key.startsWith("local_"))).map(key => <div key={key}><dt>{labels[key]}</dt><dd>{key === "provider" ? providerName(String(reviewed.preview.review?.provider ?? ""), catalog, locale) : key === "execution_backend" ? (reviewed.draft.execution_backend === "local" ? c.installed : c.container) : key === "thinking" && !reviewed.draft.thinking ? thinkingCopy[locale].default : (Array.isArray(reviewed.preview.review?.[key]) ?
              (reviewed.preview.review?.[key] as string[]).join(", ") : String(reviewed.preview.review?.[key] ?? "")) || "—"}</dd></div>)}
              {(index === 0 ? [["branch_template", c.branches]] : index === 1 ? (reviewed.preview.review?.credential_variable ? [["credential_variable", c.credentialVariable]] : []) :
                index === 3 ? [["hold_label", c.hold], ["exclude_label", c.exclude]] : []).map(([key, label]) =>
                  <div key={key}><dt>{label}</dt><dd>{String(reviewed.preview.review?.[key] ?? "—")}</dd></div>)}
            </dl>
          </section>)}
          <section className="enrollment-review"><h3>{c.paths}</h3><dl>{["config_path", "store_root", "worktree_root", "repo_path"].map(key =>
            <div key={key}><dt>{{ config_path: c.configFile, store_root: c.jobState,
              worktree_root: c.worktrees, repo_path: t("clonePath") }[key]}</dt>
              <dd>{String(reviewed.preview.review?.[key] ?? "—")}</dd></div>)}</dl></section>
          <p className="enrollment-digest">{c.revision}: {reviewed.preview.revision}</p>
          <DefaultSettings defaults={reviewed.preview.defaults} locale={locale} backend={reviewed.draft.execution_backend} />
          <label className="forge-labels-option"><input type="checkbox" checked={createLabels} aria-describedby="forge-labels-note"
            onChange={event => setCreateLabels(event.target.checked)} />
            <span>{forgeLabelsCopy[locale].option}</span></label>
          <p className="field-hint" id="forge-labels-note">{forgeLabelsCopy[locale].optionNote}</p>
        </>}
      </fieldset>
      {busy && (!environment || environment.status === "ready") && <p role="status">{c.busy} {c.checkingHelp}</p>}
      <EnvironmentProgress value={environment} locale={locale} />
      <div className="enrollment-actions">
        {step > 1 && <button type="button" className="ghost" disabled={busy === "create"} onClick={() => move(step - 1)}>{c.back}</button>}
        {draft.kind === "azure_devops" && <aside className="muted"><p>{azureCopy[locale].help}</p><p>{azureCopy[locale].auth}</p></aside>}
        {/* From a URL, the wizard cannot continue until the repository has been read. */}
        {/* Until the repository is read, Read repository is the primary action. */}
        {step < CHECK && <button className={step === 1 && !detected ? "ghost" : "primary"} type="submit"
          disabled={step === 1 && (detecting || !detected?.branches.length || !draft.target_branch)}>{c.continue}</button>}
        {/* Every step reads Back, Continue (Create on the last step), Cancel in one row. */}
        {step === CHECK && <button type="button" className="primary" disabled={!!busy || !preview?.structural_valid} onClick={() => {
          if (!preview?.structural_valid || !preview.revision || !validateLocal([CHECK])) return;
          setReviewed({ draft: payload(draft), preview: structuredClone(preview) }); move(REVIEW);
        }}>{c.continue}</button>}
        {step === REVIEW && reviewed && <button type="button" className="primary" onClick={() => void confirm()} disabled={!!busy}>{c.create}</button>}
        <button type="button" className="ghost" disabled={busy === "create"} onClick={() => { if (guard()) onCancel(); }}>{c.cancel}</button>
      </div>
    </form>
  </section>;
}
