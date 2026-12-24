import { commandKey } from "./polling";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, describeError } from "./errors";
import type { Locale, MessageKey } from "./i18n";
import { operationResultText } from "./ticketCopy";
import { jobCopy, directCopy, workflowStageLabel } from "./jobCopy";
import { SessionView } from "./SessionView";
import { JobDetails } from "./JobDetails";
import { JobDiagnosis } from "./JobDiagnosis";
import { JobVerification } from "./JobVerification";
import { commandAllowed, IncompleteJobs, readJobDetail, readJobPage, readExecutorOutput, type ExecutorOutput, type Job, type JobPage } from "./jobModel";
import { recoveryCopy } from "./recoveryCopy";
import type { Workflow } from "./WorkflowChoice";
import { DataFeedback, StatusBadge } from "./Presentation";
import { startStatusPolling } from "./polling";
import { outcomeText } from "./operationReason";
import { formatRoute } from "./routes";
import { SortHeader } from "./SortHeader";
import { readConsumption, consumptionIdentity } from "./statistics";
import type { JobConsumption } from "./metrics";
import { JobAmounts } from "./StatisticsEvidence";
import { workerCopy } from "./projectStatus";
import { statisticsCopy } from "./statisticsCopy";
import { useSnapshot } from "./useSnapshot";
import { RefreshStatus } from "./RefreshStatus";

export type JobProject = { id: string; name: string; display_name?: string; archived: boolean; paused: boolean };
type Request = <T>(path: string, method?: string, body?: unknown, csrf?: string, signal?: AbortSignal) => Promise<T>;
type Props = {
  mode: "overview" | "jobs" | "history"; locale: Locale; projects: JobProject[]; scope: string; run?: string; runProject?: string;
  csrf: string; request: Request; t: (key: MessageKey) => string; refresh: number;
  onOpen: (project: string, run: string) => void; onClose: () => void;
  fixedScope?: boolean; viewState?: Record<string, Filters>; viewRevisions?: Record<string,{key:string;snapshot:string}>; viewKey?: string;
  summaryHeader?: (evidence: JobPage | null) => ReactNode;
  admin: boolean;
};
type ReadState = "loading" | "ready" | "error" | "incomplete" | "changed";
type Operation = { id: number; status: "pending" | "running" | "succeeded" | "failed" | "uncertain"; result?: string; reason?: string; detail?: string; admitted_run_id?: string };
type JobSort = "ticket" | "project" | "status" | "activity";
export type Filters = { q: string; group: string; size: 10 | 25 | 50 | "all"; sort: JobSort; descending: boolean; offset: number };
const initialFilters = (mode: Props["mode"]): Filters => ({ q: "", group: mode === "history" ? "terminal" : "", size: 10, sort: "activity", descending: true, offset: 0 });
const lifecycleKeys: Record<string, MessageKey> = {
  working: "working", publishing: "publishingStatus", "parked-clarification": "parkedClarificationStatus",
  "awaiting-approval": "awaitingApprovalStatus", "in-review": "inReviewStatus", "handoff-pending": "handoffPendingStatus",
  "handed-off": "handedOffStatus", done: "done", failed: "failed", cancelled: "cancelled",
};
const label = (value: string, keys: Record<string, MessageKey>, t: Props["t"]) => keys[value] ? t(keys[value]) : value;
const readOperation = (value: unknown): Operation => {
  const operation = value as Operation;
  if (operation?.admitted_run_id !== undefined &&
    (typeof operation.admitted_run_id !== "string" || !/^(?:[A-Za-z0-9][A-Za-z0-9._-]{0,159})?$/.test(operation.admitted_run_id))) throw new ApiError("unexpected_response");
  if (!operation || !Number.isSafeInteger(operation.id) || operation.id < 1 ||
    !["pending", "running", "succeeded", "failed", "uncertain"].includes(operation.status) ||
    [operation.result, operation.reason, operation.detail].some(value => value !== undefined && typeof value !== "string")) throw new ApiError("unexpected_response");
  return operation;
};

/** Own complete scoped jobs and observed evidence; the server owns permissions and command execution. */
export function JobWorkspace(props: Props) {
  const { mode, locale, projects, scope, run, csrf, request, t, refresh, onOpen, onClose, fixedScope } = props;
  const copy = jobCopy[locale];
  const directText = directCopy[locale];
  const workflowText = (job: Job) => job.workflow === "direct" ? directText.direct : "AEGIS";
  const compactOverview = mode === "overview";
  const [filters, setFilters] = useState<Filters>(() => props.viewState?.[props.viewKey || mode] || initialFilters(mode));
  useEffect(()=>{if(props.viewState)props.viewState[props.viewKey || mode]=filters;},[filters,props.viewKey]);

  const [operation, setOperation] = useState<Operation | null>(null);
  const [operationError, setOperationError] = useState<unknown>(null);
  const [commandStatusError, setCommandStatusError] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const submitLock = useRef(false);
  const operationProject = useRef("");
  const mounted = useRef(true);
  const commandGeneration = useRef(0);
  const [reload, setReload] = useState(0);

  const revision = useRef(props.viewRevisions?.[props.viewKey || mode] || { key: "", snapshot: "" });
  const [worker, setWorker] = useState("checking");
  const [workerComponents,setWorkerComponents]=useState<Array<"supervisor"|"configuration">>([]);
  const ids = projects.map(item => item.id).sort().join(",");
  const { offset, ...selection } = filters;
  const baseKey = JSON.stringify([scope, mode, selection, ids, csrf, props.admin]);
  const renderKey = JSON.stringify([baseKey, offset]);
  const detailScope = props.runProject || scope;
  const detailKey = `${detailScope}/${run || ""}`;
  const readState = (data: unknown, failure: unknown): ReadState => data ? "ready" : failure instanceof IncompleteJobs ? "incomplete" :
    failure instanceof ApiError && failure.code === "job_snapshot_changed" ? "changed" : failure ? "error" : "loading";
  const listing = useSnapshot(offset > 0 && revision.current.key !== baseKey ? null : renderKey, async signal => {
    const query = new URLSearchParams({ limit: String(filters.size), offset: String(offset) });
    if (scope) query.set("project_id", scope);
    if (compactOverview) { query.set("overview", "true"); query.set("attention", "true"); }
    for (const [key, value] of Object.entries({ q: filters.q.trim(), status_group: filters.group })) if (value) query.set(key, value);
    if (!compactOverview) { query.set("sort", filters.sort); query.set("order", filters.descending ? "desc" : "asc"); }
    if (offset > 0) query.set("snapshot", revision.current.snapshot);
    const authorized = ids.split(",").filter(id => !scope || id === scope);
    const page = readJobPage(await request(`/jobs-page?${query}`, "GET", undefined, undefined, signal), authorized, compactOverview);
    if (page.offset !== offset) throw new ApiError("unexpected_response");
    let activePage: JobPage | null = null;
    if (compactOverview) {
      const active = page.active_items;
      if (!Array.isArray(active)) throw new IncompleteJobs();
      activePage = readJobPage({ ...page, items: active, total: page.groups.active,
        limit: page.groups.active, offset: 0 }, authorized, true);
      const identities = new Set(page.items.map(row => JSON.stringify([row.project_id, row.run_id])));
      if (activePage.items.length !== activePage.total || activePage.items.some(row =>
        !["working", "publishing"].includes(row.lifecycle) ||
        identities.has(JSON.stringify([row.project_id, row.run_id])))) throw new ApiError("unexpected_response");
    }
    return { page, activePage };
  }, 15000, refresh + reload);
  const state = readState(listing.data, listing.failure), failure = listing.failure;
  const visible = listing.data?.page ?? null, activePage = listing.data?.activePage ?? null;
  const unreadable = visible?.unreadable_projects ?? [];
  useEffect(() => {
    if (offset > 0 && revision.current.key !== baseKey) { setFilters(current => ({ ...current, offset: 0 })); return; }
    if (visible) {
      revision.current = { key: baseKey, snapshot: visible.snapshot };
      if (props.viewRevisions) props.viewRevisions[props.viewKey || mode] = revision.current;
    }
  }, [baseKey, offset, visible]);
  const detailRead = useSnapshot(run && detailScope && ids.split(",").includes(detailScope) ? JSON.stringify([detailKey, ids, csrf, props.admin]) : null,
    async signal => readJobDetail(await request(`/jobs/${encodeURIComponent(detailScope)}/${encodeURIComponent(run!)}`, "GET", undefined, undefined, signal), detailScope, run!),
    15000, refresh + reload, false);
  const detailState = readState(detailRead.data, detailRead.failure), detailFailure = detailRead.failure;
  const visibleDetail = detailRead.data;
  const displayed = run ? (visibleDetail ? [visibleDetail] : []) : visible?.items ?? [];
  const byProject = new Map<string, string[]>();
  for (const job of displayed) {
    const runs = byProject.get(job.project_id) ?? [];
    runs.push(job.run_id);
    byProject.set(job.project_id, runs);
  }
  const requested = [...byProject].sort(([a], [b]) => a.localeCompare(b));
  for (const [, runs] of requested) runs.sort();
  const consumptionKey = compactOverview || !requested.length ? null :
    JSON.stringify([requested, renderKey, detailKey]);
  const consumption = useSnapshot(consumptionKey, async signal => {
    const lifetime = { from: "", through: "", timezone: "UTC", granularity: "day" } as const;
    const values = await Promise.allSettled(requested.map(async ([id, runs]) => {
      if (!ids.split(",").includes(id)) throw new ApiError("unexpected_response");
      const rows: JobConsumption[] = [];
      // Bound the URL and keep only one batch per project in flight on Show all.
      for (let start = 0; start < runs.length; start += 32) {
        const batch = runs.slice(start, start + 32);
        const query = new URLSearchParams({ timezone: "UTC", granularity: "day" });
        for (const key of batch) query.append("run_id", key);
        const body = await request(`/projects/${encodeURIComponent(id)}/usage?${query}`, "GET", undefined, undefined, signal);
        rows.push(...(readConsumption(body, id, lifetime, props.admin, batch).jobs ?? []));
      }
      return rows;
    }));
    const failed: string[] = [];
    const jobs: Record<string, JobConsumption> = {};
    values.forEach((value, index) => {
      if (value.status === "rejected") failed.push(requested[index][0]);
      else for (const row of value.value) jobs[consumptionIdentity(row)] = row;
    });
    if (failed.length === requested.length && values[0]?.status === "rejected") throw values[0].reason;
    return { jobs, failed };
  }, 30000, refresh + reload, false);
  const statisticsText = statisticsCopy[locale];
  const consumptionView = (job: Job, full = false) => {
    const failed = !!consumption.failure || consumption.data?.failed.includes(job.project_id);
    if (!consumption.data || consumption.data.failed.includes(job.project_id)) return <>
      <DataFeedback state={failed ? "error" : "loading"} t={t} />
      {failed && <button className="ghost" aria-disabled={consumption.reading} onClick={() => void consumption.refresh()}>{copy.refreshConsumption}</button>}</>;
    const usage = consumption.data.jobs[consumptionIdentity(job)];
    return usage ? <JobAmounts job={usage} locale={locale} admin={props.admin} t={t} compact={!full} /> : <span>{statisticsText.unavailable}</span>;
  };
  const date = (value: string | null) => value ? new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "medium" }).format(new Date(value)) : copy.unknown;
  const change = (key: keyof Filters, value: string | number) => setFilters(current => ({ ...current, [key]: value, offset: 0 }));
  const busy = submitting || !!detailRead.failure ||
    !!visibleDetail && !projects.some(project => project.id === visibleDetail.project_id && !project.archived) ||
    operation !== null && ["pending", "running"].includes(operation.status);

  useEffect(() => { mounted.current = true; return () => { mounted.current = false; commandGeneration.current += 1; }; }, []);
  useEffect(() => { commandGeneration.current += 1; setOperation(null); setOperationError(null); setCommandStatusError(false); submitLock.current = false; setSubmitting(false); }, [scope]);

  useEffect(() => {
    let active = true;
    const check = async (signal: AbortSignal) => {
      try {
        await request("/ready", "GET", undefined, undefined, signal); if (active) setWorker("ready");
      } catch (cause) { if (active) {
        setWorker(cause instanceof ApiError && cause.code === "worker_unavailable" ? "unavailable" : "error");
        setWorkerComponents(cause instanceof ApiError ? cause.components ?? [] : []);
      } }
    };
    const stop = startStatusPolling(check, 5000);
    return () => { active = false; stop(); };
  }, [refresh]);

  useEffect(() => {
    if (!operation || !["pending", "running"].includes(operation.status)) return;
    let active = true;
    const poll = async (signal: AbortSignal) => {
      try {
        const current = readOperation(await request(`/operations/${operation.id}`, "GET", undefined, undefined, signal));
        if (current.id !== operation.id) throw new ApiError("unexpected_response");
        if (!active) return;
        setOperation(current); setCommandStatusError(false);
        if (current.status === "succeeded" && current.admitted_run_id && operationProject.current) {
          onOpen(operationProject.current, current.admitted_run_id);
        }
        if (!["pending", "running"].includes(current.status)) setReload(value => value + 1);
      } catch { if (active) setCommandStatusError(true); }
    };
    const stop = startStatusPolling(poll, 2000);
    return () => { active = false; stop(); };
  }, [operation?.id, operation?.status]);

  const command = async (action: "retry" | "cancel" | "restart", job: Job, selected?: Workflow) => {
    if (submitLock.current || busy || !projects.some(item=>item.id===job.project_id && !item.archived) || !commandAllowed(job, action)) return;
    if (action === "cancel" && !window.confirm(copy.cancelConfirm)) return;
    if (action === "restart" && (!selected || !window.confirm(
      (job.lifecycle === "cancelled" ? recoveryCopy[locale].restartJobConfirm : recoveryCopy[locale].confirm).replace("{ticket}", String(job.ticket_iid)) + "\n" +
      (selected === "aegis" ? recoveryCopy[locale].restartAegis : recoveryCopy[locale].restartDirect)
    ))) return;
    submitLock.current = true; setSubmitting(true); setOperationError(null); setCommandStatusError(false);
    operationProject.current = job.project_id;
    const generation = commandGeneration.current;
    try {
      const current = readOperation(await request(`/projects/${encodeURIComponent(job.project_id)}/operations/${action}`, "POST",
        { run_id: job.run_id, idempotency_key: commandKey(),
          ...(action === "restart" ? { confirmed: true, state_revision: job.state_revision, workflow: selected } : action === "cancel" ? { confirmed: true } : {}) }, csrf));
      if (mounted.current && generation === commandGeneration.current) {
        setOperation(current);
        if (current.status === "succeeded" && current.admitted_run_id) onOpen(job.project_id, current.admitted_run_id);
      }
    } catch (cause) { if (mounted.current && generation === commandGeneration.current) setOperationError(cause); }
    finally { if (mounted.current && generation === commandGeneration.current) { submitLock.current = false; setSubmitting(false); } }
  };
  const feedback = (status: ReadState, cause: unknown) => status === "incomplete" || status === "changed" ?
    <section className="panel data-feedback" role="alert"><div><h2>{status === "incomplete" ? copy.incomplete : copy.changed}</h2><p>{status === "incomplete" ? copy.incompleteHelp : copy.changedHelp}</p><button className="ghost" onClick={() => { revision.current = { key: "", snapshot: "" }; setFilters(current => ({ ...current, offset: 0 })); setReload(value => value + 1); }}>{copy.reload}</button></div></section> :
    <><DataFeedback state={status === "loading" ? "loading" : "error"} t={t} />{cause && status !== "loading" ? <p className="muted">{describeError(locale, cause instanceof ApiError ? cause : new ApiError("unexpected_response"))}</p> : null}</>;
  const actionText = (job: Job) => job.waiting.next_action === "answer_question_on_ticket" ? copy.openQuestion : job.waiting.next_action === "review_candidate_on_ticket" ? copy.openApproval : copy.openReview;
  // Inside a project hub, job links address the hub's Jobs tab so new tabs and copied links stay there.
  const jobHref = (job: Job) => fixedScope ? formatRoute({ view: "projectDetails", project: job.project_id, tab: "jobs", run: job.run_id }) :
    formatRoute({ view: "jobs", project: job.project_id, run: job.run_id });
  const open = (event: React.MouseEvent<HTMLAnchorElement>, job: Job) => { if (event.button === 0 && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) { event.preventDefault(); onOpen(job.project_id, job.run_id); } };
  // A new column starts newest-first for activity and A-Z otherwise; the same column flips direction.
  const sortBy = (key: JobSort) => setFilters(current => ({ ...current, sort: key, descending: current.sort === key ? !current.descending : key === "activity", offset: 0 }));
  const heading = (key: JobSort, label: string) => <SortHeader label={label} sortKey={key} activeKey={filters.sort} descending={filters.descending} onSort={sortBy} />;
  const table = (rows: Job[]) => <div className="table-scroll"><table className="action-jobs-table"><thead><tr>{heading("ticket", t("ticket"))}{heading("project", t("project"))}{heading("status", t("status"))}{heading("activity", t("lastActivity"))}<th>{copy.consumption}</th></tr></thead><tbody>{rows.map(job => <tr key={`${job.project_id}/${job.run_id}`}>
    <td><a className="strong" href={jobHref(job)} onClick={event => open(event, job)}>#{job.ticket_iid} · {job.ticket_title || copy.titleUnknown}</a></td>
    <td>{job.project_display_name}{job.project_archived && <small className="field-hint">{t("archived")}</small>}</td>
    <td><StatusBadge code={job.lifecycle}>{job.lifecycle === "done" ? copy.completed : job.lifecycle === "stale" ? copy.staleJob : label(job.lifecycle, lifecycleKeys, t)}</StatusBadge><small className="field-hint">{t("stage")}: {workflowStageLabel(job.stage, job.workflow, t)}</small><small className="field-hint">{directText.workflow}: {workflowText(job)}</small>{job.waiting.next_action && job.waiting.evidence_url && <a href={job.waiting.evidence_url} target="_blank" rel="noreferrer">{actionText(job)} ↗</a>}</td>
    <td><time dateTime={job.last_activity_at || undefined}>{date(job.last_activity_at)}</time></td><td>{consumptionView(job)}</td>
  </tr>)}</tbody></table></div>;
  const compactTable = (rows: Job[]) => <div className="table-scroll"><table className="overview-jobs-table"><thead><tr><th>{t("jobTerm")}</th><th>{t("status")}</th><th>{copy.details}</th></tr></thead><tbody>{rows.map(job => <tr key={`${job.project_id}/${job.run_id}`}>
    <td><a className="strong" href={jobHref(job)} onClick={event => open(event, job)}>{job.ticket_title || copy.titleUnknown}</a><small className="field-hint">{job.project_display_name} · #{job.ticket_iid}{job.project_archived ? ` · ${t("archived")}` : ""}</small></td>
    <td><StatusBadge code={job.lifecycle}>{job.lifecycle === "stale" ? copy.staleJob : label(job.lifecycle, lifecycleKeys, t)}</StatusBadge></td>
    <td><a className="ghost link-button" href={jobHref(job)} onClick={event => open(event, job)}>{copy.details}</a></td>
  </tr>)}</tbody></table></div>;
  const pager = visible && <div className="table-pagination"><label>{t("rowsPerPage")}<select value={filters.size} onChange={event => change("size", event.target.value === "all" ? "all" : Number(event.target.value))}>{[10, 25, 50].map(size => <option key={size} value={size}>{size}</option>)}<option value="all">{t("all")}</option></select></label><span>{visible.total === 0 ? "0" : `${offset + 1}–${Math.min(offset + visible.items.length, visible.total)}`} / {visible.total}</span><div className="button-row"><button className="ghost" disabled={offset === 0} onClick={() => setFilters(current => ({ ...current, offset: Math.max(0, offset - visible.limit) }))}>{t("previous")}</button><button className="ghost" disabled={offset + visible.items.length >= visible.total || filters.size === "all"} onClick={() => setFilters(current => ({ ...current, offset: offset + visible.limit }))}>{t("next")}</button></div></div>;

  return <div className={`job-workspace${compactOverview ? " overview-workspace" : ""}${props.summaryHeader ? " project-summary-window" : ""}`}>
    <RefreshStatus locale={locale} {...(run ? detailRead : listing)} stale={!run && !!listing.data}
      refresh={() => { void listing.refresh(); if (run) void detailRead.refresh(); if (!compactOverview) void consumption.refresh(); }} />
    {!compactOverview && !!consumption.failure && <RefreshStatus locale={locale} {...consumption} stale={!!consumption.data} />}
    {!run && props.summaryHeader?.(unreadable.length ? null : visible)}
    {/* Scope selection lives with the page; worker status appears only when it needs attention. */}
    {["unavailable", "error"].includes(worker) && <div className="overview-controls"><span className="worker-evidence alert" role="status">{worker === "unavailable" && workerComponents.length ? workerComponents.map(role=>`${workerCopy[locale][role]} · ${workerCopy[locale].missing}`).join("; ") : copy.workerError}</span></div>}
    {!!operationError && <p className="alert" role="alert">{describeError(locale, operationError)}</p>}
    {operation && <div className={`notice command-result command-${operation.status}`} role="status">#{operation.id} · {copy[operation.status === "pending" ? "queued" : operation.status]}{(operation.reason ? outcomeText(locale, operation) : operationResultText(operation.result || "", locale)) && <p>{(operation.reason ? outcomeText(locale, operation) : operationResultText(operation.result || "", locale))}</p>}{operation.status !== "succeeded" && operation.detail && <pre className="operation-detail" tabIndex={0}>{operation.detail}</pre>}{operation.status === "pending" && <p>{t("workerQueueHelp")}</p>}{commandStatusError && <p>{copy.commandError}</p>}</div>}
    {!run && mode !== "overview" && <section className="panel compact"><div className="job-filters job-basic-filters"><label htmlFor="job-search">{copy.search}<input id="job-search" type="search" maxLength={80} value={filters.q} onChange={event => change("q", event.target.value)} /></label><label>{t("status")}<select aria-label={t("status")} value={filters.group} onChange={event => change("group", event.target.value)}><option value="">{t("all")}</option>{["active", "waiting", "review", "terminal"].map(group => <option key={group} value={group}>{group === "active" ? t("activeJobs") : group === "waiting" ? copy.waiting : group === "review" ? t("inReviewStatus") : copy.terminal}</option>)}</select></label></div>
    </section>}
    {run && !visibleDetail && feedback(detailState, detailFailure)}
    {visibleDetail && <JobDetails key={detailKey} job={visibleDetail} locale={locale} t={t} admin={props.admin} busy={busy}
      request={request} onClose={onClose} onCommand={(action, job, workflow) => void command(action, job, workflow)}
      historyHref={identity => jobHref({ ...visibleDetail, run_id: identity })} onOpenHistory={identity => onOpen(visibleDetail.project_id, identity)}
      stageLabel={workflowStageLabel(visibleDetail.stage, visibleDetail.workflow, t)} stageName={stage => workflowStageLabel(stage, visibleDetail.workflow, t)}
      statusLabel={visibleDetail.lifecycle === "done" ? copy.completed : visibleDetail.lifecycle === "stale" ? copy.staleJob : label(visibleDetail.lifecycle, lifecycleKeys, t)}
      directEvidence={visibleDetail.direct ? <DirectEvidenceView evidence={visibleDetail.direct} locale={locale} /> : null}
      sessions={(active,target,toolbarHost,maximized)=><SessionView key={detailKey} project={visibleDetail.project_id} run={visibleDetail.run_id} workflow={visibleDetail.workflow} locale={locale} admin={props.admin} request={request} t={t} active={active} lifecycle={visibleDetail.lifecycle} csrf={csrf} target={target} toolbarHost={toolbarHost} maximized={maximized} />}
      consumption={consumptionView(visibleDetail, true)}
      diagnosis={<JobDiagnosis key={`diagnosis:${detailKey}`} job={visibleDetail} locale={locale} csrf={csrf} request={request} />}
      verification={<JobVerification key={`verification:${detailKey}`} job={visibleDetail} locale={locale} request={request} />}
      output={<ExecutorOutputView key={`output:${detailKey}`} job={visibleDetail} locale={locale} request={request} t={t} />} />}
    {!run && <div className={props.summaryHeader ? "panel summary-job-window" : undefined}>
    <section className="panel" aria-label={mode === "overview" ? copy.attention : mode === "history" ? copy.history : t("jobs")}>
      {mode !== "jobs" && <h2>{mode === "overview" ? copy.attention : copy.history}</h2>}
      {mode === "history" && <p className="muted">{copy.historyHelp}</p>}
      {projects.filter(item => unreadable.includes(item.id)).map(item => <p key={item.id} className="alert" role="alert">
        <strong>{item.display_name || item.name}</strong>{" · "}{describeError(locale, new ApiError("run_state_corrupt"))}
      </p>)}
      {!visible ? feedback(state, failure) : <>{visible.items.length ? compactOverview ? compactTable(visible.items) : table(visible.items) : unreadable.length === 0 && <div className="empty-state" role="status">{mode === "overview" ? copy.noAttention : (selection.q.trim() || selection.group !== initialFilters(mode).group) ? t("noMatchingJobs") : t("noJobs")}</div>}{(!compactOverview || visible.total > 10) && pager}</>}
    </section>
    {compactOverview && visible && activePage && (activePage.items.length > 0 || unreadable.length === 0) && <section className="panel" aria-label={t("activeJobs")}><h2>{t("activeJobs")}</h2>{activePage.items.length ? compactTable(activePage.items) : <div className="empty-state" role="status">{copy.noActive}</div>}</section>}

    </div>}
  </div>;
}


/** Direct jobs display agent attempts; no independent test execution is configured. */
function DirectEvidenceView({evidence, locale}: {evidence: NonNullable<Job["direct"]>; locale: Locale}) {
  const copy = directCopy[locale];
  return <section className="direct-evidence" aria-label={copy.title}>
    <h3>{copy.title}</h3>
    <p>{evidence.attempt === null ? copy.attemptUnavailable : `${copy.attempt}: ${evidence.attempt}`}</p>
  </section>;
}

/** Fetch on demand, discarding completions after the selected job is unmounted. */
function ExecutorOutputView({job, locale, request, t}: {job:Job;locale:Locale;request:Request;t:Props["t"]}) {
  const [state,setState]=useState<"idle"|"loading"|"ready"|"changed"|"error">("idle");
  const [output,setOutput]=useState<ExecutorOutput|null>(null);
  const generation=useRef(0);
  useEffect(()=>()=>{generation.current++;},[]);
  const load=async()=>{
    const current=++generation.current;
    setState("loading");
    try {
      const value=readExecutorOutput(await request(`/jobs/${encodeURIComponent(job.project_id)}/${encodeURIComponent(job.run_id)}/executor-output`),job.project_id,job.run_id);
      if(current===generation.current){setOutput(value);setState("ready");}
    }catch(cause){
      if(current===generation.current){
        if(cause instanceof ApiError && ["authentication_required","password_change_required","project_not_found","run_not_found"].includes(cause.code)) setOutput(null);
        setState(cause instanceof ApiError && cause.code==="job_snapshot_changed"?"changed":"error");
      }
    }
  };
  const copy=jobCopy[locale];
  const stale=output && (state!=="ready" || output.state_revision!==job.state_revision);
  return <section className="executor-output">
    <button className="ghost" disabled={state==="loading"} onClick={()=>void load()}>{copy.executorOutput}</button>
    {state!=="idle" && <p className="field-hint">{copy.outputHelp}</p>}
    {state==="loading" && <p role="status">{t("loadingData")}</p>}
    {state==="error" && <p role="alert">{copy.outputFailed}</p>}
    {state==="changed" && <p role="status">{copy.outputChanged} <button className="text-button" onClick={()=>void load()}>{t("retry")}</button></p>}
    {stale && <p className="notice" role="status">{copy.outputStale}</p>}
    {output?.in_progress && <p role="status">{copy.outputRunning}</p>}
    {output?.availability==="missing" && <p role="status">{copy.outputMissing}</p>}
    {output?.availability==="observed" && <>
      <p className="executor-output-summary">
        <strong>{output.timed_out ? copy.timedOut : output.exit_code===0 ? copy.outputSucceeded : copy.outputUnsuccessful}</strong>
        <span>{t("attempts")}: {output.attempt}</span>
        {output.stage && <span>{t("stage")}: {workflowStageLabel(output.stage,job.workflow,t)}</span>}
        <time dateTime={output.recorded_at}>{new Intl.DateTimeFormat(locale,{dateStyle:"medium",timeStyle:"medium"}).format(new Date(output.recorded_at))}</time>
        <span>{copy.exitCode}: {output.exit_code}</span>
      </p>
      {!output.stderr && <p className="field-hint">{copy.outputNoStderr}</p>}
      {!output.stdout && !output.stderr && <p className="field-hint">{copy.outputEmpty}</p>}
      {(["stdout","stderr"] as const).map(stream=>output[stream] && <details key={stream}>
        <summary>{stream}</summary><pre className="operation-detail" tabIndex={0}>{output[stream]}</pre>
      </details>)}
    </>}
  </section>;
}
