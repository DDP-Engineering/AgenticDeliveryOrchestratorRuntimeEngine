# Component: Orchestrator

## Purpose and ownership

`04_Software/adore/orchestrator.py` conducts selected forge tickets through an
agent-driven workflow, bounded recovery and configured review publication.
The conductor owns ticket selection, lifecycle, budgets, checkpoints, approval,
publication and cleanup. The executor owns code reasoning and repository checks.
ADORE never merges. Host Git/forge credentials stay outside executor environments.

`adore/selection.py` holds the pickup eligibility rules that the conductor, the
start result and the web ticket views share. `ineligibility` names the first
unmet rule in a fixed order (`INELIGIBILITY_REASONS`); `start_blocker` and
`start_preparation` say whether an explicit Start may proceed and which labels
it has to add first.

Eligible pickup fetches the configured remote target and validates AEGIS version,
schema and file type at the exact fetched commit. The new worktree starts from
that same commit. Empty pickup cycles perform no admission fetch. Direct skips
AEGIS inspection, explicit AEGIS requires a payload, and auto selects Direct
when the payload is absent. The host reads Git objects without running the
companion. A governed job performs the runtime protocol probe in its executor.
Restart checks the candidate's target before cleanup. Retry and continuation
preserve their saved workflow. The delivery base stays the named target ref
for ordinary runs and the reviewed commit for recipe-based runs.

## Workflow and durable state

Cancelled Restart uses the exact confirmed latest generation, verifies owned
cleanup while retaining state/metrics/IO, and reserves the replacement execution
slot across cleanup and admission. It uses normal manual ticket/workflow policy
and writes predecessor/successor journal links before acknowledging admission.
A pending required cancellation notification refuses restart before cleanup so
its later delivery cannot overwrite the fresh ticket status. A failed history
write stops the new job. Failed abandonment keeps its existing
destructive semantics; Retry retains its own execution identity and conversation.
Abandoning a failed generation pins admission to that generation even while older
cancelled executions remain; a retained predecessor link is restored after cleanup.

Lifecycle is separate from stage: working, parked-clarification,
awaiting-approval, publishing, in-review, failed, done, cancelled, stale,
handoff-pending and handed-off. AEGIS follows its one stage order;
Direct uses build, conductor-owned validate and done, with no AEGIS task IDs.
The publishing reset pointer is not an executor stage.

Each launch restarts a bounded Pi process in the job's exact private conversation.
AEGIS journals and ADORE state remain authoritative for workflow progression;
Pi retains implementation context across stages, partial work and corrections.
The first prompt includes the ticket. Later prompts omit unchanged ticket content
and historical Log replay; changed ticket content is resent until acknowledged.
Existing independent AEGIS reviews retain separate contexts.
The conductor reads validated AEGIS task progression but does not edit journals.
Direct uses retained implementation-completion evidence instead of a journal.
See [State store](Component_State_Store.md),
[AEGIS client](Component_Aegis_Client.md) and
[Executor launcher](Component_Executor_Launcher.md).

Every job has a closed pinned execution plan, including containers with no
preparation recipe. Provision records exact resource identity before binding
commands. Preparation and optional system-package authority are explicit;
ordinary Retry cannot silently change a plan or repeat partial setup.
`job_configuration.py` projects the validated saved execution policy into a scoped
configuration for Retry, conduct and reconciliation, restoring project defaults afterward.
Production worktree, backend, Pi and credential selection use that job policy. Current
approval/forge identity and budgets are not restored from execution snapshots.
Budget rereads normalize saved execution fields, while rejecting other drift and invalid types.
Direct success with no new edits checks cumulative candidate changes from the Git merge
base, including retained commits and pending files. Empty candidates and bookkeeping-only
work still fail NO_CHANGES; resumed completion needs no artificial product edit.
See [Preparation](Component_Preparation.md) and
[Execution](Component_Execution.md).

## Azure DevOps Services

Azure Services uses this same conductor, passing explicit platform scope to the
forge factory. Before entering review, creation/adoption/retry invokes the
idempotent `Forge.link_ticket` hook; failure preserves publication retry rather
than reporting in-review without the source association. Other adapters keep
the default no-op. Approval, polling, replay, review rounds and human-merge Git
cleanup are unchanged. See [Azure DevOps component](Component_Azure_DevOps.md).

## Admission and concurrency

Shared selection requires an open eligible ticket, ready labels, no hold/exclude,
no conflicting existing run and the configured priority/readiness criteria.
Automatic polling respects pickup pause. Manual Start requests one eligible
ticket even while automatic pickup is paused; it does not bypass other rules.

Selection/probes occur outside the short admission transaction. The selected run
lock plus admission lock recheck identity, uniqueness, pause and capacity and
reserve an execution-slot kernel lock. No Git, forge or executor call holds the
short admission lock. Allocation then pins the worktree/workflow and saves state,
ticket and picked evidence before Start acknowledgement or forge claim effects.

`poll_once(..., admit_only=True)` records a queued dispatch without reconciling
other runs. `conduct_run` validates the exact configuration revision and current
dispatch record, consumes initial authority once and starts the active clock
before execution effects. A queued job's `execution_pending` keeps active time
at zero; uncertain started dispatch requires explicit recovery.

Capacity includes active reservations, handoff-pending, unsettled parked cleanup
and held execution-slot locks, including initialization/Restart boundaries before
state exists. Settled human waits consume no executor slot. Retry, clarification,
review revision and approval invalidation reserve capacity before execution.
A lower configured or valid reviewed pending ceiling blocks new reservations
without cancelling active jobs. Staged increases do not grant capacity.

Each production conductor has its own configuration, backend, executor, secrets,
IO and diagnostics. Run lifecycle scopes also acquire durable worker ownership
when worker-bound. Child identity and heartbeat, command/project authority and
run-owner generation fence writes and external effects. Foreign live or uncertain
owners are preserved before cancellation, stale handling or outbox replay.
See [Resource locks](Component_Resource_Locks.md),
[Worker processes](Component_Worker_Processes.md) and
[Project capacity](Component_Project_Capacity.md).

## Stage execution, evidence and checkpoints

Prompts are composed from the fixed licensed catalog, ticket context, bounded
recovery context and authorized human instructions. AEGIS prompts ask the agent
to finish its stage through AEGIS. Direct asks the agent to implement and select
appropriate repository checks. Neither workflow delegates publication or merging
to Pi. See [Prompts](Component_Prompts.md).

The conductor launches one bounded attempt in the same conversation, records normalized operational
diagnostics, session archives and telemetry availability, then interprets questions,
exit/authoritative timeout, stage progress and integrity checks. Questions park the
job without consuming stage failures. Direct checkpoints retained work before posting
the question, publishing it when progress publication is enabled. A local checkpoint failure
retains the work and stops the job; publication failures follow the existing bounded
retry and notification policy.
A stage checkpoint uses the configured agent
Git identity even when the host clone has no global identity. Its failure stops
execution at the observed stage and preserves the worktree.

Target merge commits use that same configured identity. Only index-proven content
conflicts consume `INTEGRATION_CONFLICT` recovery and relaunch the executor.
Other merge failures become terminal `GIT_INTEGRATION` evidence with the worktree
retained, rather than asking Pi to repair the server's Git configuration.

Progress checkpoint publication is independently configurable. It is lease-bound
to the owned ticket branch and never opens a review by itself. Foreign/replaced
refs refuse publication; target branches are never progress-pushed.

A question is journaled as `parked` with its round before it is posted, so a post that succeeds
only later cannot lose it. Before resuming, add the accepted answers to the saved rounds and journal `resumed` with
their round, both under the admission lock. Advance the comment cursor on a successful launch result or a follow-up question. A retry
before acknowledgment replays the saved answers, so delivery is at least once. An
[AI review](Component_Verification.md#questions-and-answers) reads all rounds.
Over 64 KiB of saved or quoted UTF-8 text stays parked under the original deadline.
Settled clarification waits and unchanged review observations do not rewrite activity.
The last allowed launch may finish validation. Revalidation requires another available launch.
File measurement retries only Git reads under the infrastructure limit. An unavailable
or invalid count blocks work. Direct records completed implementation before measuring
and reuses the final post-integration count for both the budget and handoff evidence.
Clarification forwards all new human replies. The latest 20 limit applies only to review history.

Direct success requires product changes and no blocking questions. The conductor
retains a sanitized summary and completed implementation marker, checkpoints and
integrates the target, then binds clean candidate/target evidence. A durable
completion marker can finish recovery without repeating a successful launch.
AEGIS completion records the agent's done journal, task identity, deviations and
bounded log evidence against the clean candidate/target. Jobs of one project share a clone, so another
job can fetch a newer target while the agent validates. A candidate that does not contain the target
that the clone knows is not recorded: the agent returns the task to validate, where ADORE integrates
the target. Direct records the target commit it integrated. When the clone knows a newer one by then, it
integrates that one too, once and without a launch; the next freshness check finds what moves later.
Retry asks for the return again when it failed, whether or not the project uses human approval.

ADORE runs no independent repository verification command and does not rerun an
AEGIS strict suite after agent completion. Agent-selected checks and recorded
workflow completion supply the evidence. Candidate/target drift invalidates
publication authority and routes back through fresh workflow-appropriate work.

## Approval, publication and review

When human approval is required, presentation records the exact candidate and
requires a fresh approval-label transition. When disabled, complete workflow
evidence and current candidate/target freshness are still mandatory. Publication
uses host credentials to push the validated candidate and open/update the
configured draft or ready MR/PR. It adopts a matching existing open review before
creating one. No Pi session or AEGIS stage runs during publication.

With `[verifier]` enabled, a [second model](Component_Verification.md) reviews each published version once,
while the job is `in-review`, and comments its verdict on the MR/PR. The verdict is advice: approval and
publication never wait for it, and it never ends the job.

Human revision labels, configured failed-pipeline revision and changes requested by the AI review share the
bounded review-round budget. A human request wins if several occur; otherwise one revision handles the
failed pipeline and the review of the same version. AEGIS creates a fresh task before consuming the label;
Direct revises without a task. Every round returns through completion evidence and the project approval
policy. `revision-started` records the trigger `revise-label`, `pipeline-failed` or `ai-review`.
The notice of an automatic round promises no commits; it says that a comment follows when the version stays as it is.
A stored summary that lacks its beginning says so and starts at a whole word. A round of any kind that
publishes the version it started from gets [one comment](Component_Verification.md#a-round-without-a-change)
with the agent's report. After it, a failed pipeline of
that version starts no repair (`left_unchanged`), unless an AI review starts a correction that handles both.

A revision label after the last round, or without the budget for a whole revision, gets one comment and is
removed (`_revision_refusal`, `_refuse_revision`); the job stays in review, and the label works again after
the limit was raised. No automatic repair or correction starts without that budget (`_revision_shortage`). The discussion that a requested revision
gets is what people wrote: ADORE's own comments are left out before the newest 20 are taken.

Human merge is observed before source-ticket closure, in review and while a revision waits for approval.
It finishes the job;
configured source-branch deletion uses the last published commit lease and verified
review/branch ownership. Unverified deletion retains the branch/worktree with a
warning. A closed unmerged review keeps its remote branch. Closing the ticket
while waiting otherwise cancels through the normal lifecycle boundary.

## Recovery, cancellation and handoff

Stage failures are bounded independently of transient infrastructure retries.
Accepted stage progress resets the current stage-failure count. Retry preserves
consumed work/history; active work, launches, cost and file budgets remain
cumulative across human waits and revisions. Waiting time is excluded. Current
operational limits are reread at their defined boundaries without changing the
pinned execution identity.

Timeout classification uses the runner's authoritative flag, not stderr wording
or exit 124 alone. Failed identity/timeout recovery blocks further execution.
A stale working owner becomes an explicit failure only after exclusive ownership
is proven. Interrupted publication becomes STALE_PUBLISHING and never causes
automatic duplicate publication or failed-checkpoint pushing.

A failure that deserves a [model diagnosis](Component_Failure_Diagnosis.md#automatic-start-and-requests)
gets `"diagnosis": true` in its journal event (`stage-failed`, `immediate-failure` or
`notification-blocked`), only while `[diagnosis] enabled` is on. The conductor starts nothing
itself. With the switch off the event is the same as before.

Mandatory notifications are durable before forge transport. Undelivered comments
block further code work and are replayed within bounded recovery. Terminal status
notification failure does not replace the saved terminal lifecycle/outcome.

Cancellation is a request until the owned conductor handles it and confirms
teardown. Bounded interruption and final resource settlement precede release.
Human handoff is durable before stopping/writing Git; handed-off work remains
protected. Handoff takes precedence over concurrent cancellation at a boundary.
Instruction acknowledgement/outbox replay uses the same run locks and ownership;
see [Instructions](Component_Instructions.md).

Cleanup verifies current lifecycle and exact project/run/path/resource ownership.
Active, failed, corrupt, foreign, stateless-unproven and human-owned resources are
protected. Explicit Cancel/Delete/Restart owns destructive release; Restart
revalidates the confirmation's state revision and preserves unproven remote refs.
Shared caches/images are retained. A refused cleanup after human merge keeps done
with retained-resource evidence rather than claiming removal.
See [Isolation](Component_Isolation.md) and
[Clone cleanup](Component_Clone_Cleanup.md).

## Validation coverage and limits

Existing offline coverage includes `04_Software/tests/test_orchestrator.py`,
`test_run_concurrency.py`, `test_preparation_lifecycle.py`, `test_retry_revalidation.py`,
`test_drift_recovery.py`, `test_web_ownership.py`, `test_shared_resources.py`,
`test_verification.py` and `test_verification_aegis.py`.
External commands are injected. Specialized components document their trust-boundary
coverage. No deployment/setup tests are required by this component.

External forge/Git effects and local saves are not one transaction. Durable
checkpoints, outbox and ownership evidence bound recovery; uncertain effects need
explicit operator attention. Stored formats have one current schema and are never
converted or automatically recreated.
