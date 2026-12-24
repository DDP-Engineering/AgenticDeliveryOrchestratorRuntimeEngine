# Component: CLI (`adore/cli.py`)

> Component documentation per `component_documentation_template.md`.
> Source: `04_Software/adore/cli.py`.
> System overview: [Operations guide](../01_Documentation/Operations_Guide.md#system-overview).

## 1. Purpose

The single user-facing entry point: the `adore` command. CLI-first over a
library core - the command surface is thin argparse wiring that delegates to
the `adore` package. An optional web API also exposes selected controls.

`adore/deletion_audit.py` (`DeletionAudit`) keeps the durable record of CLI
deletion attempts outside the job directory, so a receipt outlives the job it
describes. The store is built beside its final name and published in one step;
a symbolic link in its place is refused.

## 2. Responsibilities

- Define the full command surface (lifecycle, operations, statistics, config)
  with stdlib `argparse` only.
- Wire configuration and status commands:
  - `adore config show` - resolved configuration as JSON;
  - `adore config validate` - all validation issues, exit 1 when any;
  - `adore config set <section.key> <value>` - edit one scalar in the resolved
    config file (comments preserved, type inferred), refusing secret-looking
    keys (except ADORE's own non-secret boolean `metrics.capture_tokens`) and writing
    only when the whole result still validates (atomic);
  - `adore status` - config health, store root, pause flag, lock holder, run
    counts by lifecycle, corrupt-run warning;
  - `adore runs` - table of persisted runs (corrupt ones shown as `CORRUPT`);
  - `adore pause` / `adore resume` - toggle the global pickup flag.
- Wire the engine commands (all refuse to start on an invalid
  config): `adore run --loop|--once|--dry-run` (default mode from
  `[polling] mode`; `--once` prints the poll summary as JSON; all `run`
  modes also mirror their output to `<store_root>/adore.log`),
  `adore cancel <run-id>`, `adore retry <run-id>`, `adore handoff <run-id>`,
  `adore logs <run-id>`
  (journal, including executor archive paths when present), and
  `adore delete <run-id> --force` (destructive; refuses without `--force`,
  destructive-action guard). Retry, cancel, delete and reset acquire the selected
  run lock for their mutation; logs remain unlocked.
  `adore diagnose <run-id>` explains a failed run with
  [Failure diagnosis](Component_Failure_Diagnosis.md). It builds no engine and
  takes no lock. It exits 0 only when a completed diagnosis was printed and the
  job still exists. Line breaks in the model's text are indented, so that they
  cannot imitate another output row. When a project's worker started it,
  `follow_owner` cancels the session as soon as that worker stops.
  Handoff queues an exact durable request when that lock is held, then the
  conductor stops at a safe boundary and preserves human-owned work. With an
  idle lock, the CLI completes the transfer directly.
- Wire the metrics commands: `adore stats [--since 30d] [--by
  priority|outcome] [--html] [--rebuild]`, `adore report <run-id>` (live
  journal summary as JSON), `adore export --csv` (all summaries to stdout).
  Report and rebuild return an explicit error on malformed or conflicting
  versioned usage. Rebuild validates every terminal run before writing any
  refreshed summary.
- Wire the operator commands:
  - `adore reset <run-id> --to <stage> --force` - state surgery; refuses
    without `--force` (resetting may repeat orchestration work: executor cost,
    ticket churn), then tells the operator to `adore retry`. It moves only
    ADORE's pointer to `frame`, `specify`, `design`, `build`, `validate` or
    `publishing`, refusing any other target with the run unchanged (a run
    saved at the removed `deliver` stage is already refused when its state
    loads); AEGIS still owns the governed stage. Direct runs accept only
    `build`, `validate` or `publishing`; AEGIS-only targets are refused before
    state mutation;
  - `adore profile delete <name> --force --remove-resources [--remove-clone]` - under the
    project barrier, refuses unfinished or corrupt runs, removes the containers,
    egress resources and worktrees recorded for the project's own runs except
    human-owned ones, then
    deletes the profile and prints a JSON report (an external state root is
    kept and reported);
    With `--remove-clone` (requires `--remove-resources`) the clone decision of
    `adore/clone_cleanup.py` runs before the sweep (an unsafe clone deletes
    nothing), again after `git worktree prune`, and the clone is removed after
    the profile; the report adds `clone_removed` and `clone_retained`;
  - `adore cleanup` - reclaims a provably stale local instance lock and removes
    the selected project's finished and orphaned containers, proxies, networks
    and worktree directories and leaves other projects' resources in place;
    prints a JSON report.
    Corrupt runs are reported and keep their state and resources (deleting them
    is `adore delete <run-id> --force`'s explicit job).
- Wire assisted-config + profiles:
  - `adore init [name] [--force] [--answers FILE]` - the setup wizard
    (delegates to `adore.wizard`); writes a validated runtime-project profile.
  - `adore profile list|show|use|rename|delete|path` - manage profiles
    (`delete` needs `--force`; `list` shows platform/repo/runtime plus run
    stats RUNS/MERGED and last-used/uses, active marked `*`; `show` adds the
    full stats block - runs/merged/failed/success-rate/launches/tokens/
    avg-span/last-run - from the profile's metrics DB, zeros when empty).
  - global `--profile NAME` - resolve any command's config from a profile.
- **Config resolution (`_load`):** explicit `-c FILE` >
  `--profile NAME` > the active profile pointer > `./config.toml`. The
  resolved path is shown in messages, and resolving a profile records a use
  (use_count / last_used_at). Single-config users (no profile) are
  unaffected. Engine commands prefer `.env` beside that resolved config and
  fall back to cwd `.env`; process environment precedence remains in the
  orchestrator constructor.
  `run` refuses an archived named or active profile before constructing the
  engine. Explicit `-c FILE` is an independent operator config override.

Explicitly not owned: any engine behavior; the handlers are thin views over
`config`, `state`, and the orchestrator.

## 3. Implementation Overview

- Exit-code contract: `0` success, `1` error (bad/missing config, validation
  issues, refused edit).
- `_load` converts a missing config file or invalid TOML into a readable
  one-line error with a hint (copy `config.example.toml`), never a traceback.
- A held instance lock on `run --once` raises the dedicated `LockHeldError` and
  prints lock-specific guidance. Other runtime failures keep their own error
  text and never receive lock-removal advice. Cleanup only reclaims a lock whose
  local PID is provably gone; a live or unknown holder remains in place.
- `_operator_lock` protects explicit Reset and statistics rebuild and releases
  acquired locks on failure. Lifecycle Retry/Cancel/Delete/Restart delegate
  per-run locking and capacity to the engine rather than holding a project
  lock for job duration. Read-only logs do not acquire an operator lock.
- `config set` holds the shared per-directory `config_edit_lock` through read,
  validation and replacement. A concurrent CLI or web edit fails clearly.
- `_cmd_run` wraps the engine logger with `ProcessLogger`, so engine log
  lines and the final `--once` / `--dry-run` JSON summary are both printed to
  stdout and appended to `<store_root>/adore.log`. Other commands remain
  stdout-only.
- `_store` builds the `StateStore` from `[state] store_root` + `[agent] slug`.
- Corrupt runs (from `StateStore.invalid_runs()`) are surfaced in both
  `status` and `runs` so damaged state is visible, not hidden.
- Entry points: the `adore` console script (`pyproject.toml`) and
  `python -m adore` (`__main__.py`), both calling `cli.main`.

## 4. Dependencies

- Internal: `adore.config` (load/validate), `adore.state` (`StateStore`),
  `adore.diagnosis` (`diagnose`),
  `adore.orchestrator` (engine commands), `adore.process_log` (run command
  tee + rotation), `adore.metrics` (stats/report/export), `adore.profiles`
  (`ProfileStore`, `resolve_config_path`), `adore.wizard` (`run_wizard`,
  askers), `adore.util` (`parse_duration`), `adore.__version__`.
- External: Python standard library only (`argparse`, `json`, `tomllib`,
  `dataclasses`, `contextlib`).

## 5. Inputs And Outputs

- Inputs: argv; `-c/--config` (default resolves to `./config.toml`);
  `--profile NAME`; the active-profile pointer under the ADORE config home.
- Outputs: stdout text (human-oriented; `config show` prints JSON), the
  process exit code, `run` command process-log lines under `<store_root>`,
  pause-flag changes, and profile creation/edits under the ADORE config home.

## 6. Data Contracts

- Command arguments and output forms are documented in the
  [CLI reference](../01_Documentation/CLI_Reference.md).
- `cleanup` prints its report as JSON (`lock_cleared`, `lock_held_by`,
  `containers_removed`, `proxy_containers_removed`,
  `egress_networks_removed`, `worktrees_removed`, `corrupt_runs`) so wrappers
  can parse resource GC and whether a live/unknown holder was preserved.
  Active and failed run resources are protected; cancel or delete is the
  explicit release boundary for a failed run.
- Exit codes are stable and script-safe (cron / Task Scheduler wrappers can
  rely on them).

## 7. Workflow Integration

The operator's control plane: `run --loop` /
`--once` drives the engine (service mode via systemd on Ubuntu 22 or Task
Scheduler on Windows 11); `cancel`/`retry`/`reset`/`delete` are the manual
overrides; `cleanup` is the recovery tool after crashes or the WSL
bind-mount teardown race; `stats`/`report`/`export` read the metrics store.
The intervention commands mutate ADORE-owned state only: they do not edit
AEGIS payload files or executor-owned task journals. Stop the service poller
before an intervention command; `pause` stops pickup but does not release the
process lock.

CLI/configured projects may omit AEGIS. `init` reports the direct workflow as
information; `run` delegates absence-only selection to the conductor, which
presents explicitly unverified direct candidates for the same human gate.
There is no mode selector or direct verification setting in this build.
A present failed payload probe still produces `workflow_unavailable` with
`payload_error` in the engine summary, so `_not_started_code` retains the
existing `aegis_probe_failed` line and exit 1; absence starts normally and does
not add another CLI reason. Existing smoke tests retain this contract, while
public conductor tests prove actual direct admission and unsupported-payload
refusal. Web enrollment readiness is not relaxed by these CLI changes.

## 8. Usage

```bash
adore --version
adore -c config.toml config validate   # run before starting the loop
adore config show
adore status
adore runs
adore pause && adore resume
adore reset adore-gitlab-g-p-14 --to validate --force  # then: adore retry <run-id>
adore cleanup                                       # after a crash / husk dirs

adore init <profile-name>              # assisted setup -> a profile
adore profile list                     # profiles with dates + use counts
adore profile use <profile-name>       # make it the active profile
adore --profile <profile-name> run --dry-run   # any command against a profile
```

## 9. Validation And Tests

- `tests/test_smoke.py` drives `main()` end-to-end against real config files
  in a tmp dir: validate OK / with issues, missing config file, invalid TOML,
  status/pause/resume/runs together, corrupt runs surfaced, stats/export on
  an empty store, reset refusing without `--force` and failing cleanly on an
  unknown run, cleanup printing its JSON report, `run --once` writing
  `<store_root>/adore.log`, process-log rotation, and `config set`
  (existing-key edit with comment preservation, missing-section append,
  invalid-result refusal, secret-key rejection, bad-key/missing-value).
- `tests/test_smoke.py` also proves every operator mutation refuses a live lock,
  acquires/releases a free lock, leaves logs unlocked, and limits stale-lock
  advice to `LockHeldError` rather than unrelated runtime failures.
- `tests/test_diagnose_command.py` covers output, exit codes and refusals of
  `diagnose`.
- `tests/test_orchestrator.py` covers the engine side of `reset` (stage set +
  journaled, invalid stage/run refused, retry continues from the reset
  stage) and `cleanup` (stale lock cleared, this project's orphans removed,
  other projects' resources kept, active, failed, human-owned and corrupt runs
  protected).
- Minimum validation after a change: `uv run --group dev pytest tests/test_smoke.py`
  and `uv run adore -c config.example.toml config validate`.

## 10. Limitations

- `adore run --once --ticket IID` requests one specific ready ticket. The
  normal hold/exclude/readiness checks still apply while pickup pause is
  preserved; a missing or ineligible
  ticket returns an error. The web worker uses this entry point for Start.
  A completed pass that does not pick the ticket, or a held conductor lock, ends with
  `error: ticket #IID not started: <code>`
  (`pickup_paused`, `at_capacity`, `aegis_probe_failed`, `not_eligible`, or
  `conductor_busy` for a held lock) and exits 1; the worker records the code as
  the operation's reason.

- `adore config set` edits one scalar at a time and infers the value type from
  the text; it does not set arrays/tables or change a value's declared type on
  purpose. Comments on the edited line are kept via a quote-aware heuristic.
- `status` and `runs` use their table/text presentations; structured engine
  results are separate contracts.

## Plan and explicit setup replay

`config plan` prints a public normalized image/source/command review without setup. `config validate` and `config set` resolve selected recipes before accepting changes. `retry --reprepare` explicitly authorizes full bounded replay in a fresh owned container with retained worktree. Ordinary retry cannot replay failed preparation. Focused proof: `tests/test_profile_cli.py` and `tests/test_preparation_lifecycle.py`.

## Native execution contract

`adore pi install` and `adore pi verify` manage the pinned native install and surface typed prerequisite failures without a project selection. config validate accepts local profiles; config plan resolves pinned native policy without project commands. Local config set resolves the same plan before writing. Existing run/retry/cancel/handoff/cleanup commands retain conductor ownership.

See [Local execution](../01_Documentation/Local_Execution.md) and
[Local execution component](Component_Local_Execution.md). Focused native proof:
`04_Software/tests/test_local_execution.py`.

## Manual start result

`run --once --ticket IID` is manual admission and works while automatic pickup
is paused; it preserves pause. Actual non-preview manual runs append a final
`ADORE_START_RESULT ` JSON line using `start_result.py`: schema 1, requested
integer ticket, integer exit_code and allowlisted reason. Ordinary operator logs
precede it. Exit zero reports `started`; refusal reports its specific closed
gate (capacity, workflow, eligibility, lock, configuration or engine failure).
Dry runs retain their existing summary-only preview and produce no terminal
execution result. No exception/forge/executor text enters the terminal record.

## Explicit Retry result

retry retains its arguments and operator lock. Its final ADORE_RETRY_RESULT line
contains exactly schema=1, run_id, exit_code and an allowlisted reason. An accepted
retry which immediately ends failed returns exit 1/retry_failed with the saved
outcome printed for the operator. Successful rearming returns 0/retried. Setup,
configuration, lock, repository, state and lifecycle refusals have closed reasons.
The worker binds this terminal evidence to the requested job and actual exit;
arbitrary preceding logs and stderr are not a web diagnostic channel.
Focused proof: tests/test_retry_revalidation.py and CLI mutation-lock tests.

## Confirmed drift recovery

`delete <run-id> --force` uses verified resource/worktree and exact remote-branch cleanup before deleting state. Typed native, Git, storage and forge failures return nonzero with actionable guidance. `--owned-resources` explicitly authorizes release using the saved native plan/receipt despite changed executable/environment settings; it never authorizes another host/account, foreign receipt or human-owned job. `restart <run-id> --force --expected-revision <sha256>` requires confirmed failed or latest cancelled state under the selected run lock, then manually admits its ticket with current settings while preserving monitoring pause. Cancelled restart retains state and recorded evidence under the earlier execution identity; failed abandonment removes the failed execution after verified cleanup. A busy run remains protected; explicit cancellation or handoff uses a durable request. Offline proof: `tests/test_drift_recovery.py`.


The CLI delete boundary records a durable uncertain receipt in the home deletion audit before cleanup, then confirms it only after successful job removal. It refuses corrupt or unavailable receipts before cleanup and reports an unconfirmed post-delete receipt without asserting the job remains. CLI identity is not a web user.

## Bound web-worker execution

The CLI main wrapper accepts an internal ADORE_WORKER_CONTEXT only with an explicit home and closed owner/operation generations. It attaches the child process before dispatch, checks the command/profile/target and resolved configuration path, then binds effect fences to the engine and state store. Invalid/stale context returns a value-free ownership error. Parent death alone cannot recover a live attached child. Standalone CLI uses the ordinary path and does not import optional web storage unless a worker context exists.


Actual conductor and publication scopes acquire a unique run-role owner for the
immutable project/run, with child-process creation evidence and an independent child
heartbeat. Manual Start admission persists the exact run-owner ID/generation on its
operation before acknowledging. The child verifies both command/project and active
run owners before effects; completed scopes relinquish only their own run role.
Retry/Restart and automatic conduction/publication use the same run-scope hook.
A child heartbeat failure refuses subsequent effects; missing heartbeat never permits
another process to steal the run. Invalid child transport cannot create a missing store.


An attached command pins its immutable request fields once and selects the run proof
by the canonical command run ID, including during nested Restart reconciliation.
A run-role command binds engine.owned_run_id so reconciliation skips unrelated runs
before handoff/cancel/outbox effects. Project-owned reconciliation stays unchanged;
capacity always counts all working jobs in that project. Completion verifies owner
project/domain/run scope and validates the persisted operation again.

## Owned run dispatch

`run --once --admit-only [--ticket IID]` reserves and initializes one eligible
job without an executor. Its JSON includes `run_id`; the job's dispatch record
binds the exact configuration bytes. The option refuses loop/dry-run modes.
`conduct RUN --config-revision SHA256` builds fresh collaborators and conducts
or reconciles that run alone. Invalid revision, lost/foreign ownership, corrupt
state and changed configuration return exit 1 before an executor launch.

Lifecycle commands delegate per-run ownership to the engine rather than holding
the project lock throughout execution. Cancel may enqueue a durable marker;
only saved cancellation confirms stopping. Retry refuses capacity with the
closed `at_capacity` result. Standalone profile commands also consult current
web run ownership; attached worker contexts retain WK-01 generation fencing.

Cancel prints `cancelled` only after reading the saved cancellation result.
A busy-owner marker prints `cancellation requested; awaiting confirmed stop`;
exit zero then means the request was accepted, not that cleanup completed.
An unavailable result is reported as unconfirmed with a nonzero exit.
Admission-only performs no reconciliation of other jobs.


## Concurrent resource ownership

Both forms of profile deletion require the project barrier before changing any
profile data. `--remove-resources` retains it through verified resource release,
profile removal and optional clone removal; no admission or run cleanup can race
that boundary. A live execution slot blocks deletion even after its saved run is
terminal or absent. Clone reinspection never prunes another run's registrations.
Monitoring pause still stops automatic pickup without cancelling active jobs.

Focused proof: `04_Software/tests/test_shared_resources.py` and the component’s existing offline contracts.


## Diagnostic and lifecycle boundaries

Profile-bound CLI engines recheck the same immutable project identity and its
archive flag under admission, including a process that loaded configuration
before archive/delete. Monitoring pause keeps its separate existing semantics.
Clone deletion previews use saved worktree paths, including project suffixes;
missing saved ownership never grants a sweep. Per-run conduct logs are independent.

## Explicit manual workflow

Run accepts `--workflow aegis|direct` only with `--once --ticket`; Restart accepts the same override for its replacement job. Both forward typed selection to the conductor. Polling uses the project default; Retry accepts no override. Invalid choices/ambiguous polling fail before admission. Terminal Start/Restart evidence and ownership fences are retained.

## Cancelled restart admission

`restart RUN --force --expected-revision SHA256` accepts a confirmed failed or latest cancelled execution. Cancelled restart keeps the original state/IO/metrics and allocates a fresh generation. `--workflow` chooses the fresh execution; `--admit-only` returns after durable dispatch admission for the web run pool. Ordinary Retry still retains workflow and conversation. Existing bounded result metadata remains bound to the confirmed previous run and ticket.
