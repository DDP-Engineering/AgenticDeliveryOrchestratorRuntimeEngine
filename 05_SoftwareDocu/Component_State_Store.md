# State Store Component

## 1. Purpose

`adore/state.py` persists the local source of operational truth and append-only
audit log. The closed run-state schema is `1`.

## 2. Responsibilities

- atomically save/load run state and ticket snapshots;
- append/read JSONL events;
- own pause, short admission/operator lock files and per-run kernel locks;
- own per-run `cancel.request` markers used by the web worker and conductor;
- own validated `handoff-request.json` markers for operator ownership transfer;
- expose fail-closed stale-lock reclamation for cleanup: only a readable local
  lock whose PID is provably gone may be removed;
- derive stable run IDs (`derive_run_id`: `<platform>-<repo with / as ->-<ticket>`)
  and match exactly one project's run IDs (`run_id_pattern`, digits-only ticket
  part with an optional positive `-rN` execution generation);
- preserve active/historical task ids, stage/path/type, counters, incidents,
  outbox, validation evidence, candidate fingerprint, approval and MR state;
- report corrupt runs without silently reinitializing them;
- omit state removed between listing enumeration and file open, without
  suppressing unrelated I/O failures or changing direct-load errors.

Read-only ticket batches resolve generations from one directory inventory.
Admission rechecks the selected family. The supervisor uses one run inventory
for valid states and invalid identities, refusing dispatch on corruption.

## 3. Data Contract

`latest_run_id(base)` validates retained members of a ticket family and returns
the highest generation, refusing corrupt, linked or misbound history. Cancelled
restarts keep the old directory/IO unchanged and allocate a fresh identity.
`restarted-from` / `restart-admitted` journal entries link the executions without
another stored schema, migration or moving private session files. Normal Start
still refuses an existing family. Explicit deletion can remove old generations.

Every `state.json` contains `schema_version: 1`. Missing/wrong schema, unknown
keys and missing keys raise `StateError`; there are no migrations, so state of
another ADORE build is refused rather than filled in with defaults.
`StateStore.load` appends `(run '<id>'; delete <run dir> to remove it)` to
every refusal. Outbox/failure/task histories are lists and validation evidence is
an object.
The schema also carries a verified remote checkpoint commit and a checkpoint
error; malformed commit digests fail closed. `handoff-pending` and `handed-off`
are explicit lifecycle states. `handed-off` is terminal for metrics while
cleanup protects its worktree.
Every record contains `workflow`, exactly `aegis` or `direct`. The constructor's
`aegis` default is for new in-memory callers only: a persisted missing, nontext
or unknown workflow is refused with the run directory to delete, never repaired.
An AEGIS record may name `frame`, `specify`, `design`, `build`, `validate`, `done`
or the shared reset pointer `publishing`. A direct record may name only `build`,
`validate`, `done` or `publishing`, with `active_task_id = null` and `task_ids = []`.
Direct AEGIS task bindings or AEGIS-only stages raise `StateError`. Any other
stage, including the removed `deliver` stage, fails closed as unknown.
`published_fingerprint` records the candidate fingerprint of the last
publication that reached review.

Writes use temporary-file replacement. JSONL is append-only; a torn trailing
line may be skipped because `state.json`, not the log, drives decisions.

An optional private `clarification.json` contains exactly run_id and `rounds`: every
round of answers that the job accepted, oldest first, until the job is deleted. A round has
`round` (the value of `clarification_rounds`), `after` and `through` (comment cursors),
`ticket` (`content_hash` when it was accepted), `edited` (the agent knew an older ticket)
and `answers` (`author` and `text`, together at most 64 KiB UTF-8). Each `after` is the
`through` of the round before. The saved cursor equals `after` of the last round while it is
pending and `through` once acknowledged. `save_clarification` adds a round and replaces the
file atomically. `clarifications` returns all rounds and `pending_clarification` the last one
while it is pending. Malformed, linked, oversized or mismatched records raise `StateError`.
The questions are not repeated here: the journal event `parked` has them with the same `round`.

An optional `diagnosis.json` holds the last
[failure diagnosis](Component_Failure_Diagnosis.md). `save_diagnosis` needs no job
lock. It replaces the file atomically, never creates the job's folder and returns
False when the job was deleted. The worker and the web API write open records through it too. `load_diagnosis` refuses an oversized (more
than 128 KiB) or malformed file; the diagnosis module checks the fields.
Because a diagnosis can write while a job is deleted, `delete_run` tries again, at
most three times, when the folder is not empty.

## 4. Workflow Integration

The conductor selects `workflow` from the allocated pinned worktree before its
first claim save. Clarification, Retry, reset and review never redetect or mutate
it. Direct runs have no task bindings; reset rejects AEGIS-only direct stages
before mutation.

Direct `validation_evidence` carries sanitized bounded `summary`, conductor-owned
`implementation = completed` and an observed `changed_files` count. There is no
independent verification-result field in the current completion evidence. Summary text is saved before file removal; the transient
isolation receipt is never serialized. The completion marker permits checkpoint
recovery at validate without replaying successful implementation. Missing
completion returns recovery to build; summary alone does not authorize approval.
This evidence claims no strict verification success.

The conductor saves before every remote notification, after every counter or
lifecycle change, and at every stage boundary. Explicit retry resets only the
active failure counter; active work and history remain cumulative.

The ticket snapshot and its `content_hash` are refreshed together when a fresh
clarification-resume or approval observation detects title/body drift. The
journal records the observation; it does not itself invalidate the candidate.

`acquire_lock()` and `reclaim_stale_lock()` never steal live, different-host,
unreadable, or wrong-shape lock records. Those records remain held with unknown
ownership until a human verifies the process and state.

`request_cancel()` creates an idempotent marker only for a nonterminal run.
Pending or completed human handoff refuses new cancellation requests.
Invalid run IDs and nonempty, symlinked or otherwise malformed markers raise
`StateError`. The conductor clears
the marker after normal cancellation; the marker never changes `state.json`
without that conductor decision.
`request_handoff()` writes an exact run identity and timestamp atomically.
Malformed or foreign handoff markers raise `StateError`; the conductor clears
the marker after durable ownership transfer.

## 5. Validation and Tests

`tests/test_state.py` covers schema-1 round trips, task history, refusal
rejection, corrupt state, refusal of a run at a stage this build does not
conduct (`test_run_at_a_stage_this_build_does_not_conduct_is_refused`) and of
state missing a current key (`test_state_missing_a_current_key_is_refused`),
workflow round trips and immutable-on-read refusal of missing/unknown workflows,
direct task bindings and AEGIS-only direct stages (the `test_workflow_round_trip`,
`test_missing_workflow_refuses_without_repair`,
`test_corrupt_workflow_refuses_without_repair`,
`test_direct_task_binding_refuses_without_repair` and
`test_direct_aegis_stage_refuses_without_repair` cases),
snapshots, JSONL, locking, public stale reclamation,
unknown-lock fail-closed behavior, pause and cleanup support.
`test_run_listing_tolerates_concurrent_disappearance` deletes an enumerated
state file or run directory at open for both `list_runs()` and `invalid_runs()`:
remaining valid runs stay readable, corrupt runs remain reported and unchanged,
and direct `load()` still raises `FileNotFoundError` for missing state.
`test_run_listing_propagates_unrelated_io_errors` preserves permission errors;
listings do not retry, repair state or treat missing files as corrupt runs.

## Preparation evidence

Schema 1 carries a closed `execution` record. An empty record is refused; disabled preparation is represented by a complete plan and not-required status. Plan/policy fingerprints, actual IDs, sequential outcomes, bounded attempt/history records and complete success are validated on load. State JSON rejects duplicate/non-finite fields. Corruption raises `StateError`. Plan and step artifacts are immutable and checked by the conductor on reuse. See `tests/test_state.py` and `tests/test_preparation_lifecycle.py`.

## Native execution contract

Schema-1 execution state accepts the closed native resource with not-required status, zero attempts and empty preparation evidence. PIDs/scopes remain separate authoritative control records. Corrupt/unknown native fields fail closed; container records keep their own resource validation.

See [Local execution](../01_Documentation/Local_Execution.md) and
[Local execution component](Component_Local_Execution.md). Focused native proof:
`04_Software/tests/test_local_execution.py`.

## Agent-controlled system packages

A container execution record with not-required recipe status may bind exact container/image IDs independently of system-package permission. It records authority and resource identity, not installed-package success; malformed identities and unauthorized resource fields fail closed. See [Package permissions](Component_Package_Permissions.md) and the operator dependency-installation guide.

## Cumulative active-work contract

`RunState.active_work_seconds(now)` returns cumulative working seconds from the
effective `active_started_at` anchor: working jobs use the supplied aware timestamp,
inactive jobs use `updated_at`. `StateStore.save` rereads existing state and moves
the anchor forward by the inactive interval before subsequent inactive saves or
resume. Thus retries, answers and revisions retain consumed work while excluding
waiting; notification and polling saves do not accumulate inactive time. `save(run, worked=True)`
counts the time since the last save as work: an AI review runs while its job is in review. No stored
field or schema changes. Iterations must be a nonnegative integer; saved clock
fields must be aware ISO timestamps, or `StateError` refuses the state.

Proof: `test_state.py` covers working/parked/repeated-save/retry time and corrupt
clock evidence; conductor tests cover clarification, approval invalidation and
review resumption without resetting consumed time.

The parked-poll counter is a strictly nonnegative integer; positive values confirm parked cleanup was completed, so corrupt values fail with StateError at load.

## Optional writer authority

StateStore.before_write is an optional caller-supplied fence. JSON writes (including the final atomic replacement), journal appends, pause/resume, cancellation/handoff markers and run deletion call it before mutation. The worker-bound CLI installs the current operation/project owner check; ordinary standalone CLI leaves it unset. A lost owner cannot overwrite saved run state or append journal evidence. The run-state schema remains unchanged.

## Admission, execution and lifecycle locks

`run_lock(run_id)` is an exclusive nonblocking OS lock on a stable file under
`locks_root`; Windows byte-range locking and POSIX flock release it on process death.
The same store/thread may nest a run scope. Independent stores/threads remain
exclusive. Persistent lock-file presence never proves a live owner; files are
not unlinked or reclaimed during ordinary execution.

`admission_lock()` combines short local exclusion with the existing operator
lock. Execution slots are acquired under admission before initialization and
remain held through cleanup. `execution_slots()` observes actual kernel locks,
including Restart reservations whose old run state has already been removed.
Capacity admission does not wait for run locks or launch external commands.
Project destruction holds its explicit full barrier through authorized cleanup.

`dispatch.json` has one closed current schema: `schema = 1`, the lowercase
64-character SHA-256 `config_revision`, and `status` (`queued` or `started`).
`save_dispatch` creates it once and consumes queued authority atomically before
initial execution. `load_dispatch` refuses missing, linked, oversized, corrupt,
unknown-key or other-schema data with `StateError` naming the file to inspect or
delete. Audit lines cannot grant execution authority. Explicit Retry owns
recovery; no earlier dispatch format is read or converted.

State deletion and terminal-metric deletion share the short admission boundary
with statistics rebuilding. The preceding resource cleanup uses only the run
lock.

Current state requires `execution_pending` as a strict boolean. A newly admitted
job sets it true with zero executor/task progress, so every state reader reports
zero active time until dispatch. StateStore treats that interval as inactive on
all saves, including Cancel. Activation clears and saves the flag/clock before
consuming dispatch authority or performing a forge/provisioning effect. A true
flag with executor/task progress is corrupt; a missing field is refused with the
run directory to delete, without repair or conversion.


## Concurrent resource ownership

`project_barrier()` excludes admission and acquires every known lifecycle and
execution scope before yielding. This includes reservations whose run state is
terminal or already removed. Profile-contained state places stable kernel files under the server home
identified by its path, in `resource-locks/state/<canonical-state-root-hash>/`.
External state keeps `<state root>/locks`. Windows profile deletion therefore
cannot unlink held kernel inodes. Do not
remove these files while the server/runs are active. Admission reentrancy covers
its entire kernel and operator scope. JSON publication uses unique temporary
files and fencing immediately before replacement. Journals remain in each run's
own directory and each live conductor holds that run's lifecycle lock.

Focused proof: `04_Software/tests/test_shared_resources.py` and the component’s existing offline contracts.


## Diagnostic and lifecycle boundaries

Offline tests automatically isolate ADORE home, including persistent kernel
lock metadata. No operator identity database, profile data or service is used.


Kernel lock placement depends only on the canonical state-root path. Profile-contained
state uses the server home identified by the `profiles/<profile>/...` path layout,
with locks outside the deletable profile. External state keeps `<state root>/locks`.
Changing ambient ADORE home cannot split ownership. A clone containing retained state
is kept during optional clone removal.

## Concurrent storage access

StateStore.load and atomic JSON publication retry Windows sharing/access/lock
conflicts (winerror 5/32/33 or Windows CRT EACCES without winerror) at most six times with 10/20/40/80/100 ms waits.
Other I/O errors retain their existing behavior. Exhausted sharing conflicts
raise StateStorageError (a StateError subtype) naming the path; no state is recreated and an unpublished
replacement is removed. Each delayed publication rechecks before_write, so an
owner revoked during a wait cannot publish. Corrupt JSON is never retried as
valid data. Public focused proof: test_state_sharing_contention_is_bounded_and_preserves_evidence
and test_state_sharing_retry_rechecks_writer_authority in tests/test_state.py.
list_runs/invalid_runs propagate storage unavailability instead of omitting a
reserved job as corrupt. Public proof also includes
test_state_listing_propagates_exhausted_sharing_denial and the admission
regression test_admission_refuses_storage_loss_between_capacity_scans.

## Required execution record

Persisted and newly saved runs require the closed execution record, including its validated pinned plan. The empty mapping is refused with explicit affected-run removal guidance. Not-required preparation has zero attempts and empty steps/history, with reprepare false; a container resource can be pinned independently of system-package permission. Local resource validation remains backend-specific. No stored record is completed or rewritten by the application.
