# Component: Web frontend

## Purpose and source ownership

Cancelled jobs offer workflow-aware Restart in Jobs and Tickets. Confirmation
retains history; durable admission opens the fresh job. Previous/New job links
navigate within the current project context. Failed-job abandonment and Retry
remain separate actions. System status groups the storage label, availability
badge and measured capacity together below the worker list at all widths.

`04_Software/web/` contains the React/TypeScript interface. Vite produces the
same-origin assets in `04_Software/adore/web/static/`, included in the wheel.
`App.tsx` owns the authenticated shell; `routes.ts` owns route interpretation.
The API remains authoritative for authorization, configuration and job actions.
See [Web API](Component_Web_API.md) for server boundaries and
[Web interface](../01_Documentation/Web_Interface.md) for operating instructions.

## Azure DevOps Services

Azure Services uses localized enrollment organization/project/Area Path fields,
repository settings and complete process-name list editors (`azure-names`).
`azureDevops.ts` centralizes four-locale scope/auth/tag terminology and list
validation. Azure Repository access renders external-auth guidance instead of a
token form. Label helper results distinguish verified on-attachment names from
created catalog labels. PR and ticket URL/status models remain provider-neutral.
See [Azure DevOps component](Component_Azure_DevOps.md), Node settings contracts
and focused enrollment browser coverage.

## Navigation and scope

The sidebar exposes Overview, Projects, Jobs, Tickets, Statistics, Administration
and My account according to the user's role. The project hub exposes Summary,
Settings, Jobs, Tickets, Statistics, History and Access according to grants.
Project capacity appears in Summary. Global Jobs retains its capacity view.

Jobs and Tickets are separate workspaces, both with all-authorized-project or
single-project scope. Jobs retains search, filters, column sorting and pagination.
Tickets reads automatically on entry and scope changes; Read tickets remains
available for manual refresh. Ticket number, project, title, labels and status
sort before pagination, both globally and in Project → Tickets. Actions is not
a sortable column. Changing a selection fences pending requests for the old scope.

`JobWorkspace.tsx`, `TicketWorkspace.tsx`, `PagedTable.tsx` and `SortHeader.tsx`
own these views. Scope, filters, sorting, page and open detail state survive
ordinary refreshes and returning from a job. Composite job identity is project ID
plus run ID; a run ID alone cannot select a job across projects.

Ticket lists appear as each authorized project finishes. Status requests run one at a time
per operation, with separate notices for concurrent tickets and a 30-second deadline.
Network origins without randomUUID use cryptographic random bytes for UUID v4 command keys.
An independently validated job detail remains available across unrelated list errors.
Usage failures hide the affected amounts. Failed batches never retain old amounts.

## Job details presentation

`JobDetails.tsx` exposes exactly three tabs: Activity, Agent sessions and Job
details. On narrow screens the title precedes the command row and activity
rows wrap into two lines. Short histories omit the pager. Jobs awaiting
clarification, approval or review explain the next action.
The compact status line shows lifecycle, stage, workflow and project. Job actions
remain separate from saved activity. Budgets and consumption form a vertical
right-hand panel; they measure consumed work and do not imply stage progress.

- A refused PR/MR comment (`comment_problem`) is a notice above the tabs' content, so it shows on every tab.
- Activity uses a paged table with a visible-row limit. A session link opens the
  matching Agent sessions attempt only when the saved event identifies it.
- Agent sessions displays retained prompts, assistant replies, readable reasoning
  and tool calls/results. Session label, selector and live status share a compact
  row. A live attempt is labelled once. Historical sessions remain readable.
- Job details combines job/branch identity, counters, retained outcome and collapsed operational diagnostics. Missing source coverage
  appears only when relevant; there is no Usage coverage row. There is no separate Artifacts tab
  and no duplicate Original recorded events table.
- `JobDiagnosis.tsx` stands under the outcome in Job details, also while a retried job works. It
  shows the [failure diagnosis](Component_Failure_Diagnosis.md) or its state, says when the result
  belongs to an earlier failure, and offers Diagnose again while the API allows it. It is absent
  when there is neither a record nor something to start. `diagnosisModel.ts` refuses every other
  shape. All texts of the model are rendered as plain React text, never as Markdown or a link.
  The panel reads again every five seconds while a diagnosis waits or runs, or may still start.
- `JobVerification.tsx` stands after it and shows the [AI review](Component_Verification.md#job-page) of the
  published version: the state or the verdict, the reviewed commit, the model, the revision rounds made
  before, the time and the summary, then the blocking findings and the notes. A line above the verdict says
  whether the agent will correct this or works on it now, why there is no correction, that a revision left the
  version unchanged, or that the result is for an earlier version. The panel always says that a model can be wrong and that ADORE ran no repository
  tests. Every state has a sign and a text besides its color. Without a review there is no panel. An error
  stays inside the panel. A damaged or foreign record removes the last result; after another failed read it
  stays, and without one there is no panel. `verificationModel.ts` refuses every other shape, and all texts
  are plain React text. The panel reads again when the job changes, and every five seconds only while there
  is no result yet or after an error.

### Agent sessions

`SessionView.tsx` and `sessionModel.ts` validate responses, retain attempt
selection and progressively load complete-line cursor pages. Reasoning and tools
can be expanded; messages use a flat layout. Optional message timestamps are
shown only when recorded. The conversation has bounded height and internal
scrolling; appended records do not expand the page indefinitely.

Maximize uses the page area for the session. Restore or Escape returns to normal
layout while retaining the selected attempt, loaded conversation and draft.
The session selector aligns with the conversation area. Live status is separate
from the attempt label and can name the current tool or thinking state.

Live reads poll every three seconds only while the job works or is in review and the view is
selected, visible and following the live attempt. Hidden views fence in-flight responses and keep
accepted history pages. Explicit history selection stops following. At completion
the view loads the archive or follows the next launch; it never splices bytes
from different attempts into one transcript.

`InstructionComposer.tsx` provides Message to the agent with Send now and Queue
message to its right. Empty drafts and historical selections cannot submit.
Between launches, following the current job keeps Queue message available.
A job in review has no composer. While an AI review is live, a note says that it gets no messages and how to
ask for changes on the PR/MR. A message that is still queued when the job no longer works says that no session received it.

A session of the AI review has the stage `verify` and its own name in the selector. Its author is
AI reviewer, and its texts are shown without Markdown, because they repeat ticket, diff and findings.
The draft remains local until submission; acknowledgement updates the durable
instruction status. See [Instructions](Component_Instructions.md) for delivery
semantics and crash boundaries. Green primary buttons and outlined secondary
buttons reflect the action's role; disabled controls remain visibly disabled.

## Project enrollment and settings

Guided setup resolves repository source, validates the proposed configuration,
reviews environment/model prerequisites and publishes the checked candidate.
Raw TOML import and source-bundle ZIP import/export remain distinct operations.
There is no browser portable-settings JSON import/export panel; the administrator
API is described in [Portable settings](Component_Portable_Settings.md).

Settings uses per-row editors and a retained proposed-change review. Drafts are
bound to project and session identity. Applying changes rechecks the base revision
and safe execution boundary; navigation cannot apply another project's draft.
The effective state folder is read-only. Statistics database location is
informational; metrics output paths are configured in TOML/CLI.

The **Failure diagnosis** switch turns the automatic start on and stands with the recovery settings. Its model,
reasoning effort and time limit appear only while the switch is on, also before it is
saved. Turning it off drops their unsaved drafts, so a hidden value can neither be
saved nor block Save. The offered levels follow the model being edited; the server
validates the saved pair.

The **AI review** switch works the same way and stands with the publication settings.
It shows model, reasoning effort and time limit of the
[AI review](Component_Verification.md). Changing the switch asks for confirmation as a change of
the publication policy.

Agent and model configures Pi, provider/model, an optional OpenAI-compatible
endpoint, thinking level, internet access, web search, credential names and
execution environment. Provider credentials are private Save/Disconnect inputs;
saved values are never returned. The provider's required key is selected
implicitly, while additional variables use an explicit names-only allowlist.
ChatGPT subscription uses `ChatGptSignIn.tsx` and the server-owned sign-in.
Explicit Test AI connection may contact the configured model.

Container projects select a runtime and locally available image. Project-specific
image builds are external; retained recipes support review and source export.
Local projects use managed Pi under the server account and optional project tools
PATH. The interface distinguishes host networking from the container internet
policy. See [Project images](Component_Project_Images.md),
[Local execution](Component_Local_Execution.md) and
[Model connection](Component_Model_Connection.md).

Repository connection, readiness, branch-name preview, pending configuration,
publication approval and reviewer-list editing use the server's reviewed
contracts. Stopping pickup prevents automatic new admissions; it does not stop
active jobs. Start explicitly requests one eligible ticket even when pickup is
paused. Confirmation is required for destructive restart/delete actions.

Restart results distinguish an explicit refusal from an unconfirmed operation in
all four locales. An unconfirmed result asks the operator to refresh Jobs/Tickets
and check for a new job; it does not assert that cleanup failed or no job exists.

## Rendering, preferences and request ownership

`forgeMarkdown.ts` renders forge Markdown through the pinned Markdown/GFM
libraries. Source links and images pass their own URL checks; HTML and repository
text do not become executable markup. Plain/Markdown body mode is an account
preference. Project grants determine which data may be requested.

English, French, German and Romanian catalogs supply interface copy.
Light/dark/system theme, language and account preferences remain account-scoped.
`HelpCenter.tsx` renders the matching four-locale Markdown topic catalog;
`help/README.md` defines its format. About reads release identity, the running build (`buildInfo.ts`) and translated
release notes from the server. See [Release notes](Component_Release_Notes.md).

Request generations bind responses to the current account, project, scope and
revision. A late response cannot repopulate a previous view. Loading, empty and
failed states are distinct. Refused refreshes withhold unverifiable totals;
selected session history and editor drafts retain their own accepted state.
Transient notifications do not replace persistent errors or confirmation.

### Non-destructive revalidation

`useSnapshot.ts` owns context-keyed, abortable, single-flight reads for job lists,
job details, lifetime consumption, audit pages and manual account rereads.
`RefreshStatus.tsx` supplies four-locale Refresh/Retry, a last-success timestamp
and an announced stale warning only on failed informational refreshes. Success
stamps are not live regions. Manual clicks coalesce; operation revision changes
abort older reads and revalidate without removing the same-context snapshot.
Requests have a 30-second deadline (10 seconds for audit), abort on context exit,
and fence late completions. `polling.ts` also races cancellation against transports
that ignore AbortSignal, so a stalled read releases its single-flight slot.
Jobs and History group displayed run IDs by project and fetch lifetime usage in
batches of up to 32. Detail selects one run. Overview requests no consumption.
Snapshot keys include the displayed identities. A missing, extra or duplicate
job invalidates its project response without clearing valid projects.

Identical validated data retains object identity; usage buckets must have unique
date/executor/model identities before their stable row keys are rendered.

`useReporting.ts` coordinates metrics and usage as one reporting cohort, with
separate single-flight source reads. Selected metrics retains its 15-second
cadence; global metrics and usage retain 30 seconds. Faster metrics results stage
until usage has also completed; publication waits for both in-flight sources and
matching canonical scopes. Neither new source is combined with a source from the
previous displayed cohort. A failed source invalidates the entire pending cohort.
Manual Refresh/Retry refuses to start another pair while either source is in
flight, including after its counterpart has finished. Automatic source timers
remain independent and keep their existing per-source single-flight guards.
Project Statistics requests only that project's sources, including for admins.
The Summary and Quality project comparisons combine column filters and sort
the resulting rows before pagination. The shared rows-per-page and navigation
controls stay visible. A filter or sort change returns to page one and keeps
the selected page size.
Context keys include principal/session, role, authorized project identity, scope,
period, time zone and grouping. Context changes immediately hide old data/exports.

Transient network failures and unstructured HTTP 502/503/504 may retain only
informational same-context snapshots, with stale feedback and last-success time.
Authentication, access, missing identity, malformed evidence and paging/integrity
failures discard affected data. Job commands are disabled with failed list/detail
evidence. Accounts and job-detail authority do not use stale retention. Account
rereads keep rows/forms while pending but disable affected actions; changed account
authority invalidates membership reviews and removed reset targets. Configuration
and Access keep their existing fail-closed readers and dirty/mutation guards.
Operation-triggered settings revalidation follows the guarded background path,
not initial-load setup. A blocked revalidation is deferred until dirty/mutation
guards release, and supersedes an older in-flight settings read. Metadata reads
coalesce per session generation and overview mode; mutation completion aborts an
older catalog read and requests a replacement, fenced by request identity.
Audit, Access and statistics tables are not keyed by a refresh counter or sort
direction; stable row keys preserve valid disclosures,
paging, focus and scroll. Server job snapshot conflicts still require explicit
first-page reload. Executor-output provenance/conflict handling is unchanged.

Other refreshing surfaces retain their existing readers and cadences: project
metadata 15 seconds, worker readiness 5 seconds, storage 30 seconds, pending
operations 2 seconds and finite ChatGPT sign-in 1 second. Hidden-tab timers pause;
visible-tab events revalidate through the same single-flight readers. Tickets,
comments, executor output and connectivity checks retain their explicit reads.

Semantic navigation, current-page markers, keyboard focus, labels, associated
field help and error states are maintained with the controls that own them.
Dates are formatted for the selected locale; missing evidence is not rendered as
successful progress or zero consumption. Financial views follow role checks.
Literal authorized session text is distinct from redacted operational output.

## Dependencies and validation coverage

The frontend depends on the checked-in npm lockfile, React, TypeScript, Vite and
the server API. Build automation is in `02_Tools/build/`; application source and
frontend contract/browser tests remain in `04_Software/web/`.

Existing `web/tests/` cover route, job/session, instruction, sorting, preferences,
settings and help contracts. Existing `web/e2e/` journeys cover authentication,
enrollment, project access, Jobs/Tickets, recovery and settings against controlled
local APIs/workers. Test locations are relative to `04_Software/`.
Deployment/environment setup scripts have no product test workflow.
`e2e/refresh.spec.ts` holds periodic responses in both Statistics scopes and all
four tabs, exercises independent completion order, export/focus and Usage
paging/sort/scroll continuity, changed values, duplicate/hidden-tab reads,
transport-stale recovery, corrupt evidence, Jobs/History/detail consumption and
manual audit/account draft continuity. Existing statistics, audit, jobs, settings,
access, sessions and account suites cover context fencing and authority failures.
Run `npm test`, `npm run typecheck` and `npm run test:e2e` from `04_Software/web`.
`npm run build` updates the committed application assets.

## Limitations

The browser projects retained evidence; it does not recover deleted transcripts
or infer unrecorded stages. Archived conversations are read-only. Live refresh is
bounded polling rather than text-delta streaming. Native execution uses the host
account's permissions; the interface cannot provide a host sandbox.

## Shared workflow choice

WorkflowChoice loads authorized new-job defaults and payload presence, validates the response and waits for it before enabling submission. TicketWorkspace always opens confirmation and sends the selected aegis/direct value in both scopes. JobDetails uses the same validated capability response for two explicit Restart buttons. JobWorkspace uses a short native confirmation, including the selected mode, and sends that mode with the saved state revision; no page-level confirmation panel is rendered. Retry has no selector or workflow override. Four-locale workflowCopy and settingHelp cover labels, defaults, unavailable AEGIS and the Direct instruction boundary.

Ticket Start confirmation uses a wrapping flex row for Workflow, required Priority
and the Start/Cancel actions in both global and project scopes. WorkflowChoice
suppresses its helper paragraphs there; loading/error states and disabled AEGIS
options still apply. Job actions removes Retry/Restart helper paragraphs and keeps
its compact mode buttons together. Label mutations
and the explicit selected-workflow request contract are unchanged.
