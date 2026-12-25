# Persisted Web Job Reads

## 1. Purpose

`adore/web/jobs.py` builds a complete, authorized global job projection for
the HTTP API from retained local run sources. It supplies job evidence for
administrator and project-assigned developer clients.

`adore/web/executor_evidence.py` reads the executor diagnostics shown in a job's
detail. `read_executor_output` returns the latest host-normalized stdout/stderr
snapshot that the journal references, or an explicit missing answer. It never
reads raw executor IO, scripts, prompts, transcripts or configuration.

## 2. Responsibilities

The API owns principal and project-grant resolution. The projection owns strict
source validation, composite identity, actual evidence, UTC ordering and an
optimistic source revision. It reads current and archived profile history.
The existing conductor owns lifecycle, state updates and operational recovery;
statistics owns usage measurement. Job reads invoke no external command.

## 3. Implementation Overview

`read_jobs(profiles, items)` receives already authorized profiles and captures
the profile metadata, complete run-directory inventory and exact state, ticket
and journal bytes. It validates all selected records, reinspects sources and
returns ordered rows plus a SHA-256 revision. The API rechecks selected profiles
and grants before returning any results. A failed selected project aborts a strict list read.
Single-job details, output and sessions verify only the exact authorized job and
recheck its sources and project grants independently of unrelated history. The projection does not call the forgiving `StateStore.list_runs`
or operational `read_journal` reader.

## 4. Dependencies

Standard-library JSON, datetimes, URL parsing and hashing; existing `Profile`,
`ProfileStore` and `RunState.from_dict`. HTTP authentication and errors are
provided by `app.py`. There is no new runtime dependency or persisted schema.

## 5. Inputs And Outputs

`GET /api/v1/jobs-page` accepts `project_id`, `q`, `status_group`, `attention`, `overview`,
`limit`, `offset`, `snapshot`, `sort` (`activity`, `ticket`, `project`, `status`;
default `activity`) and `order` (`asc`/`desc`; default newest activity first,
otherwise ascending); every matched job is sorted before paging, unknown values
last, and other `sort`/`order` values return 422. Other query parameters are ignored. `project_id` is an immutable 32-hex
identity. `q` is a trimmed case-insensitive substring of 1–80 characters;
search covers project name/display name, run ID, ticket number/actual title,
lifecycle, stage and outcome. `limit` is 1–100 or `all`, default 25; offset
is nonnegative. `attention=true` selects clarification, approval, in-review,
failed, stale and handoff-pending. Whitespace-only search text returns 422.

The response contains `items`, matching `total`, `counts`, `groups`, `limit`,
`offset`, `complete: true`, `snapshot` and
`snapshot_semantics: "optimistic-source-revision"`. Counts and groups describe
the authorized, project-filtered, searched population before status-group and
attention selection. Archived jobs are included and each row carries `project_archived`.

With `overview=true&attention=true`, the result includes `active_items` from the
same verified population, independent of the attention page offset.
With `overview=true`, each authorized project is validated independently.
Projects with `run_state_corrupt` contribute no rows or counts. Their IDs appear
in `unreadable_projects` when present, and paging applies to the combined verified
rows. The revision binds readable project revisions and unreadable IDs. A change
in coverage invalidates continuations. A second capture rechecks the complete
scope for changes during the read. Other errors still fail the request.

`GET /api/v1/jobs/{project_id}/{run_id}` returns
`{job, complete: true, snapshot}` for the composite identity. Its strict read
validates the selected job and rechecks its evidence. An unassigned or absent
project returns 404 `project_not_found`; an absent run returns 404 `run_not_found`.
Project `/projects/{name}/runs`, `runs-page` and run-detail routes serve the
project workspace alongside this composite global projection.

## 6. Data Contracts

Each list job exposes `project_id`, project labels/archive flag, `run_id`, ticket
number/actual title/URL, MR URL, exact `lifecycle`, `stage`, `workflow`, `outcome`,
stage/review counters, `created_at`, `updated_at`, `last_activity_at`, `waiting`,
`evidence_url`, `coverage` and `consumption`. Empty outcomes remain empty.
No stage implies completion, waiting, a reviewer or a next action.

Validated same-family journal links expose nullable `previous_run_id` and
`restarted_run_id` for retained execution navigation. Cancelled Restart uses the
exact `state_revision`; the UI opens `admitted_run_id` after durable admission,
including acknowledgement returned immediately by the POST. Tickets resolves
the highest validated execution generation and carries the cancelled state's
revision for confirmation. Earlier cancelled executions remain independently
readable. Malformed history links refuse the projection rather than becoming URLs.

`last_activity_at` is the latest valid persisted state update or journal event
timestamp, normalized to UTC. Missing timestamps are null. Ordering is that
instant descending, missing values last, then project ID and run ID ascending.
Thus equal instants with different original timezone offsets tie deterministically.

`waiting` contains availability, reason, next_action, responsible_role,
responsible_person, evidence_url and source. Real parked questions provide the
reason when its journal timestamp is at or after the current `parked_at`;
missing correlation and older questions stay unknown. A saved comment ID and ticket URL support `answer_question_on_ticket`.
Saved candidate digests, presentation time and approval comment ID support
`review_candidate_on_ticket`. `in-review` with a saved MR URL supports
`review_draft_on_forge`. Roles are human_responder, human_approver or
human_reviewer respectively, supported by these observed references. Named
responsibility is null: existing snapshots do not identify an assigned person.
Other waiting evidence stays unknown. GitLab comment links use `#note_ID`;
GitHub/Gitea use `#issuecomment-ID`; unknown platforms retain the actual ticket URL.
Source markers identify the saved state field or parked journal event.

Coverage distinguishes missing/present ticket and journal files and unknown/observed
title and last activity. Empty titles are unknown. Consumption is
`{availability: "unknown"}`; absence is never a zero measurement. The composite
API detail URL locates the safe local evidence view without disclosing host paths.

Strict composite detail additionally exposes `timeline`: saved events in append
order with only normalized UTC `ts` (or null), redacted `event`, and validated
persisted `stage` (or null). Missing stages remain unknown. The timeline is not
added to list rows. Malformed recorded stage/executor identities in a journal,
including an event naming the removed `deliver` stage, fail closed
(`run_journal_corrupt`) before any result is returned.

Detail also has `comment_problem`: null, or `since` and the masked `reason` of the oldest comment that the forge
refuses while the job is in review (see [refused comments](Component_Verification.md#refused-comments)).

HTTP(S) source links require valid host/port and exclude credentials, query/fragment,
controls and backslashes, including percent-decoded forms. Free text redacts
(`adore/redaction.py`, shared with the [failure diagnosis](Component_Failure_Diagnosis.md))
common token/password/secret/API-key/authorization assignments, also with escaped
quotes, Basic/Bearer credentials, an Authorization scheme with its value, forge and
provider tokens and signed tokens (JWT). Descriptions, authors, arbitrary journal values, financial payloads,
outbox bodies, worktree paths and general validation payloads are excluded. The
projection below contains only the recorded agent attempt.

`workflow` is the recorded `aegis` or `direct` value in authorized list and detail
reads. Missing/unknown/nontext workflows and direct AEGIS task bindings return
503 `run_state_corrupt`, never an inferred value. Jobs uses that saved value for
workflow labels and direct-stage presentation; repository readiness cannot replace it.

Direct details expose only the closed `direct = {attempt}` object. The attempt
comes from the last recorded stage launch, never from budget or failure counters.
The projection exposes agent attempts without independent command/result/output
verification panels; repository checks belong to the agent.

`_direct_evidence` consumes the same captured run/events as `_view`, before filters,
counts or paging. Collection readers validate events in a single pass, retaining the last parked
event and activity, plus restart links. Only exact job detail builds a timeline
and Direct attempt object. Both reads still verify the complete source snapshot.
AEGIS details omit `direct`. Direct execution stages are build/validate/done.
The failed `publishing` recovery pointer is also readable, and a `reset` event may
record `publishing` even after Retry has completed. Other events cannot introduce
that execution stage. Malformed saved state/result produces `run_state_corrupt`,
malformed attempts/events produce `run_journal_corrupt`. No source is repaired,
engine helper invoked, stored field added or execution behavior changed.

Schema-1 state is validated without adding fields or writing defaults. Ticket
and journal files may be absent; malformed files, duplicate JSON keys,
non-finite constants, parser depth failures, invalid Unicode scalars, torn JSONL records, invalid projected types, mismatched
ticket/run identity and nonempty malformed timestamps fail closed. An empty
`created_at` or `updated_at` is `run_state_corrupt`, because every save stamps
both. Operational
journal recovery retains its existing tolerance for torn lines.

Typed `JobReadError` exposes only a code: 503 `run_state_corrupt`,
`run_journal_corrupt`, `job_evidence_corrupt` or profile integrity codes;
409 `job_snapshot_changed` for observed source changes. Errors contain no
source bytes or partial totals. Invalid query bounds return 422.

## 7. Workflow Integration

Global pages sort and page an in-memory projection of verified rows. Clients
pass the returned `snapshot` on continuations. A change to included sources or
profile metadata, or a change in authorization or Overview coverage, invalidates
the continuation. Restart at offset zero. Search and page parameters share the
same source revision. Project-scoped revisions cover the selected profile.
A deleted profile is unavailable; an archived profile retains history. An absent
runs root is an empty collection; unreadable sources and orphan run folders
are integrity errors. No source is repaired or reset by reading.

## 8. Usage

After session authentication, request `/api/v1/jobs-page?limit=25&q=build`.
For the next slice, send `offset=25&snapshot=<returned digest>` with the same
filters. A 409 indicates that the local sources changed; reload the first slice.
Use `project_id=<immutable ID>` for the same model within a single authorized project.

## 9. Validation And Tests

Existing `04_Software/tests/test_web_jobs.py`, `test_web_paging.py`,
`test_web_rbac.py`, `test_web_executor_session.py` and `test_state.py` cover
public projection, source/grant races, corrupt evidence and session boundaries
using offline injected collaborators. Frontend consumers are documented in
[Web frontend](Component_Web_Frontend.md#job-details-presentation).

## 10. Limitations

The revision is optimistic and content-based, not a durable frozen snapshot or
a multi-file transaction. A host write after final reinspection appears on the
next read. Each request scans all authorized selected history twice; memory and
IO scale with retained sources. Read-time file absence cannot recover deleted
history. Named responsibility and usage remain unknown until actual persisted
contracts supply that evidence. The action workspace consumes this projection; Statistics supplies separate
measured duration and usage contracts.

## Detail metadata, preparation and budgets

Detail includes a bounded nullable recorded branch and nullable 40/64-hex
published checkpoint. It never runs Git/forge commands to infer missing values.
The published commit is not the candidate content fingerprint. `state_revision`
binds confirmed Restart to exact validated state bytes. Stable execution identity
drift requires a fresh job; successful restart may preserve an unproven occupied
remote branch while selecting a fresh generation.

Preparation projection exposes only status, attempts, image, fingerprint and
ordered timestamp/exit/timeout/cancel summaries. A job without recipe selection
has null preparation, although its saved execution plan is still required.
Source scripts, raw streams and full policy stay outside the projection.

`read_job_budget` binds counters and current configured limits to state/config
revisions and rechecks both. Detail budget contains launches/max_launches,
active_seconds/max_active_seconds, config_revision, availability and reason.
Missing/corrupt current limit configuration yields unavailable/null limits rather
than defaults; retained valid counters remain visible. Corrupt state is refused,
and concurrent replacement is job_snapshot_changed. No external command or
financial value is needed for this budget read. Statistics consumption is separate.

## Operational executor output

The executor-output route reads only the last host-generated diagnostics reference
from the validated event, including relative file, SHA-256 and attempt. The reader
checks a stable regular unlinked owned snapshot, exact current schema/identity,
context, digest and normalized streams. It does not open raw conversation archives.
Missing provenance/files is explicitly missing; corrupt evidence is 503 and a
changing source is 409. Grants are rechecked before release, with no-store output.
Snapshots are bounded to 150 KiB JSON, 500 diagnostic records and 64 KiB per stream.

A session of the [AI review](Component_Verification.md) has the stage or context `verify`.
In the timeline only its `stage-launch` has the stage `verify` and its own attempt number, which link the
event to the session. Its other events have neither, because the job stays at its stage
`done`, in review. The latest attempt of a Direct job stays the one of the
implementation. The archives `verify-attempt-N` are agent sessions like those of a stage, with the
same access rules, live and after the end.

Event stage comes from its saved context/destination, never today's job stage
applied to unrelated old events. A later launch marker can mark the previous
completed output as stale. Operational output and literal session text are
separate contracts, with distinct redaction policies.

## Recorded agent sessions

`04_Software/adore/web/executor_session.py` supplies list_sessions and read_session.
GET composite jobs/.../sessions and its attempt child authorize through the same
strict job snapshot and recheck grants. Reads accept only the selected run's exact
owned archive/live files, with regular-file, link/reparse/hardlink and parent
identity checks. Both responses are Cache-Control: no-store.

Archives describe physical exit/timeout and completion time. Start time is null
unless actually recorded. JSONL reads project retained prompts, assistant text,
readable reasoning and tool call/results; system/delta/agent_end records are omitted.
Literal agent text is not redacted. Structured costs are administrator-only.
Optional message timestamps are validated when present; absence does not make
an otherwise readable record malformed. Invalid records become bounded notices,
not reconstructed conversation text.

Read_session takes cursor=0, limit=200 and include_cost=False by default. Cursors
name complete LF-line starts. A pending partial tail is not projected. Page item
limits cap source items at 200; one assistant source item can have up to three
typed text/reasoning/usage parts. Text remains whole within the 16 MiB item bound;
records beyond its envelope become notices. Files over 64 MiB are not scanned.
Normal pages scan up to 4 MiB between records; skipping an oversized line remains
bounded by the source ceiling. The typed adore_output_truncated record is recognized;
a similarly named arbitrary property is not sufficient marker evidence.

## Live ownership and archive handoff

The current live attempt reads io/output.jsonl only with a working lifecycle,
valid current live.json and held agent-session kernel lock. A marker, stale output,
PID or mtime alone grants no liveness. The launcher owns marker publication/removal
and immutable archive allocation through the end of archival.

Live pages add continuity, a digest of the stable file/launch identity and consumed
prefix built from parsed bytes and verified against the file. Appends are allowed;
replacement, truncation, equal-length rewrite or lifecycle/marker change returns
session_ended with archive_id and no items. Partial tails retain their cursor.
The route can resolve the retained archive ID after marker removal. Oversized
sources yield a notice and stop reads. No earlier recording format is converted.

The browser owns visible-only polling, progressive history loading, selection,
maximization and composer state; see [Web frontend](Component_Web_Frontend.md).
Durable queued/live message acknowledgement belongs to
[Instructions](Component_Instructions.md). Outgoing prompt records alone do not
establish delivery. Activity links require a unique recorded stage/attempt and
matching launch interval; ambiguous or unrelated events have no inferred link.
