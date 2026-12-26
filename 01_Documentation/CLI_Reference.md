# ADORE CLI Reference

`adore init` supports `kind = "azure_devops"` with explicit `organization`,
`project`, repository name (`repo`) and repository-owned `area_path` answers.
The same keys work in `--answers` TOML. Configuration validation refuses Server
URLs, missing scope and non-GUID Azure reviewers. Host checks require `az` plus
its official `azure-devops` extension. See [Azure DevOps Services](Azure_DevOps_Services.md)
for the complete example, authentication, process mappings and safe first poll.

The ADORE command-line interface is available as `adore` after installation or
as `python -m adore` in a Python environment that contains the package. `adore-server`,
which installs and updates ADORE on a Linux server, is a separate command: see
[Linux server](Administrator_Guide.md#linux-server).

```text
adore [--version] [-c FILE | --profile NAME] <command> [options]
```

Use `adore --help` or `adore <command> --help` for parser-provided help.

## Configuration Selection

Commands that operate on a runtime project resolve configuration in this order:

1. `-c FILE` or `--config FILE`;
2. `--profile NAME`;
3. the active profile selected by `adore profile use <profile-name>`;
4. `./config.toml` in the current working directory.

Use `--profile` in automation and first-run commands. It is unambiguous and
does not rely on the shell's working directory or a previous active-profile
choice.
An archived named or active profile refuses `run` pickup until restored in
the web Projects page. An explicit `-c FILE` is outside profile archive
control and remains an operator override.

For every command that starts the engine (`run`, `conduct`, `retry`, `restart`,
`cancel`, `delete`, `reset`, `handoff`, `logs` and `cleanup`), ADORE loads `.env` beside the resolved `config.toml` when it
exists; otherwise it falls back to `./.env`. Values already present in the
process environment take precedence. Only the configured provider's key
variable and the names listed in `executor.env_keys` are passed into the
executor container, and forge authentication remains the
responsibility of the host `gh`, `glab`, or `tea` CLI.

## Setup and Profiles

| Command | Purpose |
| --- | --- |
| `adore init [<profile-name>] [--force] [--answers <answers.toml>]` | Run guided setup for a runtime-project profile. `--force` replaces an existing profile. `--answers` enables non-interactive setup. |
| `adore profile list` | List profiles and identify the active one. |
| `adore profile show <profile-name>` | Show profile metadata, configuration path, and profile metrics summary. |
| `adore profile use <profile-name>` | Make a profile the interactive default. |
| `adore profile rename <old-name> <new-name>` | Rename a profile and update the active pointer when necessary. |
| `adore profile delete <profile-name> --force` | Irreversibly delete a profile and its state. |
| `adore profile delete <profile-name> --force --remove-resources` | Also remove the project's executor containers, egress proxies/networks and worktrees, keeping those of handed-off or handoff-pending runs and any state folder outside ADORE home; refuses unfinished runs, a held lock or an invalid configuration; prints a JSON report. |
| `adore profile delete <profile-name> --force --remove-resources --remove-clone` | Also remove the local clone after the profile, only when it lies under `<ADORE home>/repos` (not through a symlink), is a git clone of the project's repository, is not another project's clone and has no linked worktree that deletion keeps (ADORE's own job worktrees are removed first) and no uncommitted changes; otherwise nothing is deleted and the reason is printed. A clone that becomes unsafe during the resource sweep, or cannot be removed, is kept and reported as `clone_retained`; a removed one as `clone_removed`. |
| `adore profile path [<profile-name>]` | Print the profile's `config.toml` path; without a name, use the active profile. |

Profile homes are `%APPDATA%\adore` on Windows and `~/.config/adore` on Linux,
unless `ADORE_HOME` overrides the location.

## Configuration Commands

| Command | Purpose |
| --- | --- |
| `adore [selector] config show` | Print the resolved configuration as JSON. |
| `adore [selector] config validate` | Validate the resolved configuration and report any issues. |
| `adore [selector] config set <section.key> <value>` | Set one scalar key in the resolved config file (e.g. `budgets.max_iterations 12`). Comments and the file's line endings (CR LF or LF) are preserved and the value type is inferred; a key written as a dotted key or inside an inline table is refused instead of being duplicated; the write is refused unless the whole resulting config still validates. Secret-looking keys are rejected - put secrets in `.env`; ADORE's own `metrics.capture_tokens` is not treated as one (it must be true or false). CLI and web edits share a local process lock; a concurrent edit is refused. |

In this table, `[selector]` means `-c <config.toml>` or `--profile
<profile-name>` where appropriate.
`delivery.publish_checkpoints` is on by default in CLI and web and accepts only
a TOML boolean. It publishes guarded ticket-branch progress commits without
creating an MR/PR; final publication follows the project approval policy. Set it to false to keep intermediate
checkpoints local; explicit project values are preserved. `budgets.max_cost_usd = 0` disables the
reported-cost cap; iteration, wall-clock and file bounds still apply.

## Running and Monitoring

| Command | Purpose |
| --- | --- |
| `adore [selector] run --dry-run` | Show ticket selection and intended actions without delivery side effects. |
| `adore [selector] run --once` | Reconcile available runs, atomically admit one eligible ticket and conduct it outside the admission lock. |
| `adore [selector] run --once --admit-only [--ticket IID]` | Allocate and durably reserve one eligible job without launching its executor; returns `run_id`. Explicit Start preserves monitoring pause. |
| `adore [selector] conduct <run-id> --config-revision <SHA-256>` | Build fresh conductor/executor/backend instances and advance only the owned run using the exact configuration-file revision. Never polls or claims other tickets. |
| `adore [selector] run --loop` | Run continuously until interrupted. |
| `adore [selector] status` | Show configuration, pause, lock, and run-state summary. |
| `adore [selector] runs` | List active, parked, and review runs. |
| `adore [selector] logs <run-id>` | Show a run's structured journal. |
| `adore [selector] pause` | Stop new ticket pickup without cancelling in-flight runs. |
| `adore [selector] resume` | Allow new ticket pickup again. |

When no run-mode flag is supplied, the runtime uses `[polling] mode` from the
resolved configuration.

## Run Intervention and Cleanup

| Command | Purpose |
| --- | --- |
| `adore [selector] diagnose <run-id>` | Ask a model why a failed run failed and save the answer with it. See [Diagnose a failed run](#diagnose-a-failed-run). |
| `adore [selector] retry <run-id>` | Re-arm a retryable run. |
| `adore [selector] restart <run-id> --force --expected-revision <sha256> [--workflow aegis\|direct] [--admit-only]` | Abandon confirmed failed work, or retain the latest cancelled execution and admit a fresh generation with current settings. |
| `adore [selector] cancel <run-id>` | Cancel a run gracefully. |
| `adore [selector] handoff <run-id>` | Transfer a run to a human at the next safe boundary, preserving its worktree and checkpoint evidence. If the selected run lock is held, the command queues the request; wait for `handed-off` before editing. This does not approve publication. |
| `adore [selector] reset <run-id> --to <stage> --force` | Deliberately move ADORE's own pointer to `frame`, `specify`, `design`, `build`, `validate`, or `publishing`; any other target is refused and the run stays unchanged. After `publishing`, `retry` returns an already published candidate to review, publishes a fresh eligible unpublished one under the configured policy, and otherwise conducts the run from `done`. It never edits the AEGIS task journal; conduction rereads that journal. `--force` is required. Run `retry` afterwards. |
| `adore [selector] delete <run-id> --force` | Irreversibly remove run state. |
| `adore [selector] cleanup` | Reclaim a provably stale local lock and remove the selected project's finished and orphaned run resources: the executor/proxy containers, egress networks and worktree directories of its done, cancelled, stale and state-less runs. Other projects' resources stay, even with a shared slug, egress network prefix or worktree root. Active, failed, human-owned and corrupt runs are protected; a live/unknown lock remains held and is reported. |

Read [Operations_Guide.md](Operations_Guide.md#recovery) before using a
destructive command.

These intervention commands mutate ADORE-owned state only. None edits an AEGIS
task journal. Terminal failure comments name the execution backend and offer the web Retry action as well as the CLI command. Status notifications remain pending until their lifecycle labels are reconciled.

`retry` resets the current stage counter but preserves cumulative active-work time and
task/failure history, and refuses to run while a required notification
remains pending.

Failed-run resources are released only by explicit `cancel <run-id>` (audit
state retained) or `delete <run-id> --force` (state removed irreversibly), not
by routine cleanup.

Lifecycle mutations take the selected run's exclusive kernel lock. A live or
unknown durable owner protects that run from other conductors. Cancel queues a
durable request when execution owns the run; the owner alone confirms cleanup.
Reconciliation and publication are serialized per run. Interrupted publication
becomes `STALE_PUBLISHING` for explicit inspection instead of automatic replay.

Admission uses a short local lock to check ticket uniqueness and
`polling.max_concurrent_runs`, then retains a separate execution reservation
while allocating and initializing the job. Git, forge and executor calls run
outside the admission lock. Retry, Restart, clarification answers, approval
invalidation and review revisions reserve the same project capacity. Capacity
refusal preserves existing work; Retry reports `at_capacity`.

`conduct` requires a lowercase 64-character SHA-256 of the exact selected TOML
bytes. A worker context must name the same project and run; stale generations,
foreign targets, missing/corrupt dispatch evidence and changed revisions fail
closed before a new executor launch. Queued dispatch consumes initial-launch
authority once, before effects. A second attempt after an uncertain start needs
explicit Retry. Queue time before first conduction is excluded from active work.
Use the returned run ID and admitted configuration revision for process dispatch.
The synchronous `run --once` and `run --loop` remain available; several independent
conductors can advance different jobs of the same project.

## Diagnose a failed run

`adore [selector] diagnose <run-id>` asks one question to the project's model provider and prints
category, cause, evidence and suggested next steps. ADORE never performs a step; check the
explanation before acting on it.

The web worker starts the same command by itself after each new failure while
[`[diagnosis] enabled`](Configuration_Reference.md#failure-diagnosis) is `true`. Start it by hand
for a project that is run only by the command-line loop, or while the setting is off. The job page
shows the result in both cases.

- The run must be failed with a recorded error code. A run stopped by a limit works too. An
  unknown run, or one without a recorded failure, is refused before any model request.
- The command reads the run without its lock and changes neither its state nor its worktree.
  `retry` works meanwhile. Time and tokens do not count toward the run's budgets or statistics.
- The result is saved as `diagnosis.json` in the run's state folder and disappears with it. Another
  diagnosis of the same failure replaces it. After a new failure, the saved one still names the
  time and code of the failure it belongs to.
- The provider receives at most 64 KiB: error code and history, the last 40 journal events, the
  last message and tool error of the agent, limits, and names of changed and conflicting files.
  Known credentials and recognizable secrets are masked first. Other sensitive text in these
  parts can remain. The ticket's description is not sent, but the journal can hold its title and
  the agent's questions.
- The session has no tools, no repository and no worktree. It uses the
  [`[diagnosis]` settings](Configuration_Reference.md#failure-diagnosis), also while `enabled` is
  false.

Exit code 0 means that a diagnosis was completed and the run still exists. Without a valid answer
the command prints `diagnosis not available` with a reason such as `timeout`, `image-missing`,
`usage-limit` or `invalid-answer`, saves that result and exits 1. `cleanup-unconfirmed` means that
the temporary container, native session or folder may still exist; the message names the container
or says which part remained. Folders are in the system's temporary directory and start with
`adore-diagnosis-` (container) or `adore-local-probe-` (native). The names of the containers start
with `adore-diagnosis-` too. A diagnosis that the web worker started ends as `cancelled` and removes
them when the worker stops; only a killed worker or a power loss can leave one behind.

## Metrics and Reports

| Command | Purpose |
| --- | --- |
| `adore [selector] stats [--since <duration>] [--by priority|outcome]` | Summarize terminal-run metrics. |
| `adore [selector] stats --html` | Write the configured static HTML dashboard. |
| `adore [selector] stats --rebuild` | Re-summarize terminal runs into the metrics database. Re-running is idempotent and leaves run state and journals unchanged. |
| `adore [selector] report <run-id>` | Print a JSON summary for one run, including the governance outcome. |
| `adore [selector] export --csv` | Export metrics, including governance outcome, as CSV. |

`report` and `stats --rebuild` fail with a metrics-evidence error when a
usage record has no event ID, is malformed or conflicts with another record for
the same launch. Rebuild validates all terminal runs before refreshing summaries.
A metrics database whose summary table has other columns than the current
summary is refused with `metrics database <path> was written by another ADORE
build; delete it to start fresh`; ADORE does not alter the table.

## Exit Codes

| Code | Meaning |
| --- | --- |
| `0` | Command completed successfully. |
| `1` | Configuration, operational, or validation error (including a refused `config set`). |
| `2` | Command-line usage error reported by the argument parser, such as an unknown option or missing required argument. |

## Container preparation

Use `adore --profile <name> config plan` to review the effective image and exact preparation commands without executing them. Select through `config set execution.preparation <path.yml#job@full-commit>`. After inspecting a failed setup, `retry <run-id> --reprepare` explicitly replays every step in a fresh owned container with retained worktree, within the configured attempt cap. See [Container preparation](Container_Preparation.md).

## Native local execution

Offline delivery archives already contain the pinned Node/Pi runtime and search tools. `adore pi install` and `adore pi verify` check that bundled payload offline; they do not download packages. In online delivery and source installations, prepare host Node/npm, then run these commands as the service account to install/verify the managed Pi; installation needs registry access. See [Local execution](Local_Execution.md) for Node and Linux delegation.

`config validate` checks local profiles; config plan reviews pinned native policy without project commands. Existing run/retry/cancel/handoff/cleanup commands keep verified conductor ownership.

See [Local execution](Local_Execution.md) for platform prerequisites, configuration,
authentication, process ownership and acceptance coverage.

## Manual start with paused monitoring

`adore --profile NAME run --once --ticket IID` starts only the named eligible
ticket, even with monitoring paused, and leaves monitoring paused. Capacity,
workflow, lock and approval gates still apply. Non-preview manual commands end
with a secret-free `ADORE_START_RESULT ` JSON record (schema 1, ticket, exit_code,
reason); exit zero means admitted and nonzero names a closed failure reason.
Existing human-readable logs remain before the terminal record.


Explicit native `retry` accepts installed executor and inherited environment updates
on the same machine/account while retaining task, worktree, branch, history and
cumulative budgets. It runs the bounded version prerequisite before AEGIS. A failed
rearm returns exit 1, including when the conductor accepted Retry but provisioning
failed. The final `ADORE_RETRY_RESULT` line binds schema, run ID, exit and a closed
reason; the web worker shows the saved job cause rather than raw process logs.

## Direct agent dependency installation

`adore --profile <name> config set container.system_packages true` opts a container project into direct agent package-manager sudo. Use false to stop granting that permission for future jobs. Network access stays independent: `executor.internet` opens it, and `[container.egress] allowlist` adds hosts while it is off. Existing managed jobs retain pinned authority and reject policy drift. See [Agent dependency installation](Security_And_Credentials.md#agent-package-installation-authority).

## Owned recovery deletion

`adore delete <run-id> --force` verifies cleanup and removes the unchanged owned remote branch with an exact commit lease before deleting local state. Errors are clean and nonzero. `--owned-resources` explicitly permits saved native ownership cleanup for failed/cancelled jobs after settings drift; immutable host/account, receipt, state/worktree paths and process leases remain mandatory. Installed tools and authentication are retained. Human-owned jobs remain protected.

`adore restart <run-id> --force --expected-revision <sha256>` abandons a confirmed failed state, or retains a confirmed latest cancelled execution and admits a fresh `-rN` generation, using current settings for its open ticket. Cancelled state and recorded sessions remain readable. `--admit-only` returns after durable admission for independent web execution. The web interface supplies the exact state revision and confirmation. Partial cleanup prevents new admission; monitoring pause stays set. Lock guidance names the web worker and **Project Summary -> Pause monitoring**; wait for the bounded job and stop any standalone poller before a CLI mutation.

`stats --rebuild` is a writer and holds the project conductor lock for its complete read/write batch. This keeps old terminal statistics from being restored after a confirmed fresh start.

Confirmed `restart` may retain an older unproven branch only when no remote checkpoint was ever recorded, then uses a naming-rule-validated fresh generation. It reports that retention. Normal `delete` never deletes an unproven remote ref; a changed known checkpoint always refuses. Fresh names are bounded to the base plus three alternatives.


CLI `delete` records a local deletion attempt outside the job before cleanup. It refuses cleanup if the deletion audit is corrupt or inaccessible; unsupported schema errors identify `deletion-audit.db` for manual removal to start fresh. After cleanup, failure to confirm the audit is reported separately because the job may already be gone. The receipt does not create a web database or user account.

Restart prints a final structured outcome bound to the requested job and confirmed revision for the web worker.

Cancel prints `cancelled` only after reading the saved cancellation result.
A busy-owner marker prints `cancellation requested; awaiting confirmed stop`;
exit zero then means the request was accepted, not that cleanup completed.
An unavailable result is reported as unconfirmed with a nonzero exit.
Admission-only performs no reconciliation of other jobs.

## Choose the workflow for a new job

Use `adore --profile NAME run --once --ticket IID --workflow aegis` or `--workflow direct`. Unknown values are refused; `--workflow` requires `--once --ticket` and cannot be combined with continuous polling. Omit it to use the project’s `workflow.mode` default. Fresh recovery accepts `adore --profile NAME restart RUN_ID --force --expected-revision SHA256 --workflow direct` (or `aegis`). Retry has no workflow override and retains the saved job workflow. Explicit AEGIS requires usable installation; Direct bypasses AEGIS procedures while preserving other repository rules.
