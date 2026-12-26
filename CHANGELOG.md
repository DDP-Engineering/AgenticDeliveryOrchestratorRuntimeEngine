# Changelog

All notable changes to the Agentic Delivery Orchestrator & Runtime Engine are recorded here.
This project follows Keep a Changelog and Semantic Versioning.

## [Unreleased]

### Added

- Explain a failed job with a model. With Failure diagnosis on (`[diagnosis] enabled`, off by default) the project's worker asks once after each new failure, and the job page shows the checked answer as a suggestion. Diagnose again starts one more run. The model gets a bounded packet of job evidence without known credentials; the job stays unchanged and can be retried meanwhile.
- Start a diagnosis by hand with `adore diagnose <run-id>`, also while the setting is off or without the web worker.
- Choose the model, reasoning effort and time limit of a diagnosis in `[diagnosis]` or under Failure diagnosis in Settings.
- Let a second model review the open PR/MR of an AEGIS or Direct job, as another developer would. With AI review on (`[verifier] enabled`, off by default) each version that ADORE publishes is compared once with its ticket and the accepted answers to the agent's questions, in a separate session that can only read. One comment on the PR/MR names the reviewed commit, the verdict and the findings. The verdict is advice: it never holds back, closes, approves or merges anything, and ADORE runs no repository tests.
- Correct requested changes on the same PR/MR. The agent gets the findings as data, the new version follows your approval setting and is reviewed again, until the review passes or `[review] max_review_rounds` is reached. A failed pipeline and an AI review of the same version start one correction. Each review and each correction costs model usage and counts toward the job's budgets.
- Show the AI review under Job details: waiting, running, passed, changes requested or not completed with the reason, the reviewed commit, and the findings with file and line.
- Follow an AI review live in Agent sessions and read it afterwards. The reviewing model takes no messages.
- Count the corrections after an AI review on their own in Statistics and its CSV export.
- Serve HTTPS directly on a network address with `adore-web --tls-cert <file> --tls-key <file>`. The key must be readable only by the account that runs ADORE. Plain HTTP stays limited to loopback, also behind a TLS proxy.
- Show the source commit of the installed package under About, with `dirty` when it contains uncommitted changes. Without a package About says "Source checkout" or why the commit is unknown. Only signed-in users see it; the health check is unchanged.
- Install the offline Linux package as two systemd services with `./adore-server.sh install`, over HTTPS with `--listen`, `--tls-cert` and `--tls-key`. The same command repairs an installation, and a failed start leaves no units behind. `--dry-run` shows the steps and changes nothing.
- Update a server with `adore-server update <archive>`: it checks the archive, tests the present data with the new build, saves the database, switches, and returns to the old release when the new one does not work. An active job stops it before anything changes; `--wait <minutes>` pauses the pickup of new tickets and waits. After an interruption the next `update`, `rollback` or `install` finishes the change or undoes it. It never converts data and does not rebuild project images; those with another Pi are listed.
- Return a server to the previous release with `adore-server rollback`, with the same checks and the present data. It is refused when the previous build cannot read that data. `--restore-data <backup>` also restores a saved database after a question: accounts, access and everything else saved in the web interface since then are lost, and the replaced database is saved first.
- Delete releases that are neither current nor previous with `adore-server prune`, after a question. Releases in use, unknown folders and all backups stay.
- Show the state of a server with `adore-server status`: version and commit, services, health, address, active jobs, and the Pi version of each project image.
- Record the source commit and the dirty mark in a package's `manifest.json`. The package check refuses a missing or malformed commit.

### Changed

- Share `[review] max_review_rounds` between revisions by people, after a failed pipeline and after an AI review.
- Answer the revision label after the last round with one comment and take the label away; the job stays in review. It failed with `REVIEW_LIMIT` before. Raise the limit and add the label again to continue.
- Answer the revision label with a comment also when the job's launch, time or cost budget is too small for a revision. The published job failed with `BUDGET_EXHAUSTED` before. A failed pipeline starts no repair either without that budget; the notice on the PR/MR says so.
- Show on the job page when the forge refuses a comment that the job waits for, with the time and the reason. It stood only in the log.
- Say on the PR/MR when a revision round ended without a change, whoever or whatever started it. One comment shows the agent's report, whether findings of the last AI review are still open and how to get another round. The notice at the start of a round no longer promises new commits. An AEGIS round usually commits its task file and so still counts as a new version. A round that began under an earlier build gets no such comment.
- Start no other automatic repair of a version that the last revision round left unchanged. A pipeline that stayed failed used up all revision rounds before. The comment about the round, or a notice when the failure comes later, says so. The revision label still starts a round, and a new version is repaired again.
- Shorten the descriptions of settings. They no longer repeat the default value, which stands next to the setting.
- Leave ADORE's own comments out of the discussion that a revision gets.
- Keep all accepted answers of a job in `clarification.json`, not only the last ones. Before you start this build, finish the jobs that asked a question under an earlier one, or delete this file from their folders; their AI review is then not completed.
- Build packages only from a Git checkout without uncommitted source changes. `--allow-dirty` includes them and marks the package. A `git archive` copy is refused; use a local clone.
- Explain a refused start of `adore-web` in one line and exit with code 2, also when the address is in use or the ADORE home cannot be opened.
- End a job when its PR/MR is merged or closed while a revision waits for approval. It waited until somebody approved or cancelled it.

### Fixed

- Record a question of the agent also when the forge takes its comment only at a later try. The job page did not show it.
- Mask signed access tokens (JWT), the value after `Authorization: token`, `Digest` or `ApiKey`, and passwords in escaped JSON in job views too. Long unbroken text no longer slows this masking down.
- Skip a journal line that a crash tore inside a character, as other damaged lines are skipped.
- Name a used-up ChatGPT plan as a reached usage limit in the AI connection check.
- Integrate a target that another job fetched during a validation before the candidate is approved or published. ADORE recorded that target as integrated although the candidate did not contain it. An AEGIS job needs two more launches for this, a Direct job none.
- Conclude a merge whose conflicts were resolved to exactly the job's own version. A Direct job stopped with `GIT_INTEGRATION`, and an AEGIS candidate went out without the merge.
- Continue an AEGIS job on Retry when its agent had not returned the closed task to validate. Without human approval, each Retry stopped with `PUBLICATION_EVIDENCE_INVALID`.
- Run the session that returns a closed AEGIS task in the job's conversation, as its prompt says, and list it in Agent sessions.

## [0.23.0] - 2026-12-21

### Added

- Add an AI access step to enrollment; it never blocks Continue, and ChatGPT sign-in may follow later.
- Sign in with ChatGPT by device code, with the browser link as the fallback.

### Changed

- Sign in with ChatGPT once per server, without a project, container or executor image.
- Get every ChatGPT stage and model-check token from the server's managed Pi; executor images no longer carry the ChatGPT helper. Sign in with ChatGPT again after updating.
- Check the AEGIS payload during `adore init` by reading `.agentic/aegis.py`, never by running it, as REQ-SEC-3a92db66 requires for enrollment.
- Update managed and container Pi to 1.11.0 and refresh the offline model catalog. ADORE keeps an existing `adore-executor-base:1.0.0`, so rebuild it and your project images to get the new Pi.
- Refuse an explicit reasoning level for models that Pi 1.11.0 no longer lists, such as OpenAI `gpt-5`, `gpt-5-mini`, `gpt-5-nano`, `gpt-5-pro`, `o3` and `o3-pro`; choose a listed model or clear the level.

### Fixed

- Edit only the requested setting when a configuration file has commented or spaced table headers or quoted keys, and refuse key spellings that cannot be edited safely instead of writing an invalid file.
- Apply the same value and embedded-secret checks to direct project setting edits as to reviewed edits.
- Fail a job with CHECKPOINT_FAILED when its task-creation or revision checkpoint fails, instead of leaving it working.
- Stop and clean up a container job with its own backend after its project switched to native execution.
- Refuse a repository lock on a path that is not a clone, instead of creating Git metadata that breaks a later clone.
- Finish a native command with invalid UTF-8 output at once, instead of blocking it until its timeout.
- Return from a timed-out command on Windows even when a child process it started still holds its output, and stop the whole process tree.
- Write the process log line before printing it, and print lines the console cannot encode with replacement characters instead of stopping the poll.
- Count a changed file with a non-ASCII name once toward the files-touched limit.
- Accept an executor Dockerfile saved with a UTF-8 byte order mark.
- Say why the server's managed Pi cannot run when ChatGPT sign-in fails, for example that Pi is not installed.
- Log the stage, exception kind and code location when environment preparation fails unexpectedly, without its output.
- Name the failed checks on the project Summary, with a ChatGPT sign-in button when that check failed; enrollment names Settings → Agent and model → Authentication.
- Restart the device-code expiry timer for every new ChatGPT sign-in attempt.
- Keep keyboard focus in the ChatGPT sign-in panel after Start, the browser link or Cancel.
- Show the user role choices in the selected language when adding a user.
- Keep a project's ID, creation time, usage counters and archive state when `adore init --force` re-creates it, so its repository credentials and consumption history stay attached.
- Reclaim a lock left by a dead process under a kernel lock, so two processes recovering it at once cannot both own it.
- Answer 503 `project_save_failed` with a remediation, instead of 500, when renaming, archiving or restoring a project cannot write its profile.
- Report field-level issues for malformed bundle import requests, like the other import routes.
- Treat malformed issue, comment and pull request records from GitHub, GitLab and Gitea as platform errors, so polling keeps running.
- Move a restarted ticket's labels before removing its old job, and put them back if the cleanup is refused.
- Return to the sign-in form when the session ends during enrollment or raw import.
- Open, configure and apply settings to a project whose name is 32 characters long; only a 32-character hexadecimal reference is read as a project ID.
- Write project metadata with LF line endings on Windows too.
- Treat a platform command that timed out as failed on every GitHub, GitLab and Gitea call, not only when updating a pull request description.
- Show a missing ADORE executor or network proxy image as prepared when the project is created during enrollment, instead of as a failed check.
- Say that ADORE builds the network proxy image when a project is created or imported, instead of naming a source-tree file.
- Name the found Node version when it is incompatible with managed Pi, and show a version command's exit code only when it is not zero.
- Explain next to the enrollment option that creating the ADORE labels writes to the remote repository with the server's forge command-line account.
- Give the ChatGPT device page field its own accessible name, use the singular for the last minute of a device code, and translate the Forge column header.
- Show Settings group names as written, and put the human approval note after the introduction on the help page What ADORE does.
- Call a job lucrare everywhere in Romanian, matching the Lucrări menu, in the interface, help and release notes.
- Stop the web worker cleanly when a stop request races a child's exit; it no longer exits with an unconfirmed-shutdown error.
- Keep one reasoning setting when the chosen model's default is replaced, so enrollment can create the project.

## [0.22.1] - 2026-12-12

### Changed

- Limit consumption reads to the jobs on the current page or the open job.
- Validate job lists in one journal pass without allocating detail timelines.
- Coalesce idle project scans and keep queued cancellation responsive.
- Update managed and container Pi to 1.10.0 and refresh the offline model catalog.
- Show the next human action and fit job activity on narrow screens.
- Read ticket families and project capacity in batches and keep idle waits from updating job activity.

### Fixed

- Preserve clarification replies across failed launches and leave oversized batches editable.
- Retry unavailable file counts without repeating a completed Direct implementation.
- Keep ticket results, operation progress and authorized job details usable across slow or failed reads.
- Respect the last permitted AEGIS launch and Direct file limits, and pass all new clarification replies to Pi.

## [0.22.0] - 2026-11-19

### Added

- Statistics project comparisons support column filters, sorting and rows per page.
- The Pi catalog includes GPT-6.2 Sol. New OpenAI and ChatGPT setups default to high reasoning on that model.

### Fixed

- Ticket pickup verifies AEGIS from the fetched target commit used to start the job. Restart checks it before cleanup.

## [0.21.0] - 2026-11-18

### Changed

- Project creation, Settings, imports and CLI share validated setting ranges/defaults:
  40 launches, 8 active hours, 50-minute attempts, 500 changed files and reported-cost
  cap disabled by default. Effective provider limits are reflected in Settings.
- Preparation allows 1-hour steps and 4-hour total limits; defaults are 15 minutes and
  1 hour. Clarification defaults to 10 rounds and 7 days. Project concurrency is 1..32.
- **BREAKING:** remove parked TTL keys, `[reconcile]`, `review.trigger`, `local.account`
  and `clarification.timeout_state` from project configs and recreate affected pending
  drafts. For retained native jobs, manually remove `account` from both saved plan copies
  (`state.json` and `execution-plan.json`) and renew their integrity fingerprints before
  continuation; preserve worktrees, conversations and consumed budgets.
  Unsupported data is refused; there is no migration or automatic reset.

### Fixed

- Direct jobs checkpoint retained changes before asking for clarification, including
  progress publication when enabled, so external reviewers can inspect the current work.
- After an agent session that ended in a protocol failure, the run container is
  stopped and starts again with the next command, as after a timeout. Ending
  ADORE's client did not end Pi inside the container, so it could keep writing
  to the worktree beside the next attempt.

## [0.20.0] - 2026-11-18

### Changed

- Opted-in container environment administration permits dependency installation and tool
  configuration through sudo, with a common sandbox-capable runtime policy and 512 MiB shm.
  AppArmor hosts require the bundled executor policy installed before starting new enabled jobs.
  The common base also includes Gitea tea and Azure CLI with Azure DevOps; project build/test
  dependencies remain agent-installed. Existing containers are not reconfigured.

- **BREAKING: run containers receive only the project clone's `.git` directory.**
  The clone's checkout is no longer mounted, so a job cannot change files that
  ADORE runs on the host. A container created by an earlier build is refused:
  finish or cancel active jobs and remove their containers before starting this build.
- Forge comments reach the agent as discussion written by people, not as ADORE
  instructions: each comment has a heading that names its author and every
  line of it is quoted. An automatic repair round after a failed pipeline no
  longer receives the MR/PR comments; add the revise label when the agent
  should act on review feedback.

### Fixed

- Existing jobs restore saved execution settings for Retry, clarification and review;
  new project image/model/network defaults no longer fail their continuation.
  Direct recovery accepts retained candidate changes after a timed-out attempt,
  while empty candidates and bookkeeping-only work still fail NO_CHANGES.

- A target integration that already failed a job no longer starts the agent once
  more; the job keeps its integration failure code and one terminal comment.
- An admission refused after its worktree was created removes that worktree and
  branch, so the ticket can be admitted again without manual cleanup.
- `adore init` for Azure DevOps Services records the real host operating system
  and probes container runtimes for it.
- `[executor] env_keys` refuses every forge CLI credential variable, in any letter
  case, including `GH_ENTERPRISE_TOKEN`, `GITHUB_ENTERPRISE_TOKEN`,
  `GITLAB_ACCESS_TOKEN` and `OAUTH_TOKEN`.
- The web service refuses a request body above its bound with `request_too_large`
  (413) before buffering it: 64 KiB for sign-in and own-password requests, about
  26 MiB elsewhere. Own-password values are limited to 1024 characters.
- Ended sign-in failure windows and expired sessions are removed from the identity
  store, which no longer grows with every guessed user name.
- The regeneration hint written by `adore init` names a command that exists.
- A questions file or AEGIS exchange output that is a link, a second name of
  another file or not a regular file is refused and never read; a ticket comment
  can no longer carry the content of a file of the ADORE account.
- Queued configuration requests no longer store the session cookie or CSRF token.
  The worker acts as the recorded actor, whose rights it rechecks before any effect.
- Sign-in attempts are counted before the password is checked, so parallel requests
  cannot exceed five attempts per identity and client in ten minutes.
- Files ADORE writes into a job's exchange directory refuse a planted link or a
  second name of another file instead of overwriting what it points at.
- Restart reports an unusable repository workflow before it removes the stopped
  job, which stays in place.
- One client is limited to 30 unsuccessful sign-in attempts in ten minutes across
  all user names; successful sign-ins do not count.
- `adore config validate` and every engine command report a setting of the wrong
  TOML type, or a section given as a single value, as an issue instead of a traceback.
- An automatic repair after a failed pipeline is no longer dropped when the project
  is at its active job limit; it starts when a place becomes free.
- Every web response tells the browser not to show the page inside another site,
  not to guess content types and not to pass the address to other sites; API
  answers are never stored by the browser.
- The delivery package installs dependencies only when they match the hashes in
  the lock file.
- The Linux service installer refuses to run as root or through `sudo` unless
  `ADORE_USER` is set explicitly, so the service no longer becomes a root service
  by accident.
- The Windows `-Mode once` task ends a pass after `-PassTimeLimitHours` (default
  24) instead of letting one pass that never finishes stop the schedule.
- Evidence in ticket and MR/PR comments no longer keeps the credential of an
  `Authorization: Bearer <credential>` line; only the scheme word was redacted.
- A job whose state or resources cannot be trusted no longer stops the poll: the
  jobs after it are reconciled and a free slot still admits a new ticket. The job
  is left untouched, logged and still counts toward the active job limit.
- Two engine processes that start together can no longer read a half-written
  instance lock or deletion audit file: both now appear already complete.
- A job step that finds its execution slot still held by the cleanup of the
  previous step waits up to 0.75 seconds instead of failing at once.
- The process log keeps writing when its rotation is refused because another
  process holds the file open.
- The web supervisor no longer ends an engine process after six hours when the
  project's `max_wall_clock_seconds` is longer: the limit is that budget plus one
  hour, and never less than six hours.
- The push-access check of `adore doctor` and `adore init` ends after 30 seconds
  and never waits on a credential prompt.
- `adore init` asks again for a branch template with an unbalanced brace, and
  writes a valid file for an answer that holds a line break.
- On Gitea, `draft = false` with a title that starts with `WIP:` opens a ready
  pull request without the prefix instead of a draft.
- Model provider keys that start with `sk-` are masked in engine text shown by
  the web interface; the failure text of a retry is masked the same way, and so
  are platform errors in the poll log.
- A settings import that names the table of a removed coding agent is refused
  as unknown structure at once.
- When the session ends, the web interface shows the sign-in form instead of
  polling with an error; a display failure shows a reload prompt instead of an
  empty page; a request refused as too large has its own message.
- The cancel confirmation says in French, German and Romanian that cancelling
  cannot be undone, and the Settings help lists the Tickets tab.
- `adore config validate` and every engine command report an empty lifecycle or
  control label, one label used in two of those roles, and quiet hours that are
  not clock times (`24:00` stays valid). A configuration with such a value no
  longer starts until it is corrected.
- `adore init NAME` and `adore profile rename` refuse a name that is a path, so
  a profile is never written outside the profiles folder.
- The `.env` reader removes one matching pair of quotes only; a value that
  itself ends in a quote character is kept whole.
- A ticket title that starts with `-` no longer fails the creation of its AEGIS
  task.
- The revalidation prompt no longer carries a mis-encoded apostrophe.
- A statistics request whose time zone names a folder of zones, such as
  `America`, is refused as an invalid time zone instead of a server error.
- A refused sign-in takes the time of one password check whether or not the
  user name exists.
- The web interface works when the browser blocks its storage, reports a
  sign-out the server did not confirm, and shows the session as ended when
  project setup receives an empty 401.
- The web build uses vite 7.3.7 and source-map-js 1.2.2, which close the
  advisories reported for the development server.
- The portable launcher drops a stop record it cannot read instead of ending
  ADORE, writes its owner record readable by its owner only, and still stops
  the other service when one has already ended during a forced stop.
- The Linux service installer refuses a checkout path that cannot be written
  into a systemd unit (a space or one of `|`, `&`, `%`, `\`, a quote), warns
  when `.env` is open to other accounts, and names the uv installation page
  instead of a pipe-to-shell command.
- `set_version.py` replaces the old version only where it stands alone and
  keeps the mode of the files it rewrites. The delivery package reads its
  archive in pieces to compute the checksum.
- The web extra declares `starlette` and `pydantic` and takes the locked
  FastAPI release as its lower bound. The web build states the Node releases
  it supports.
- Tests that run `git` use an empty global and system Git configuration.
- While it waits for a configuration request, the web interface asks the server
  less and less often, two seconds apart at most, instead of every 150 ms. A
  short loss of the server is retried; a lasting one is reported as a network
  error.
- One project may have at most 256 requests to start, retry or restart a job
  queued or running; a further one is refused with `operation_queue_full`. A
  cancel is never refused.
- At most two branch name previews run at once on a server; a further one is
  refused at once with `branch_preview_busy`. Each preview may start a
  rule-check process of up to one second.
- The process that supervises a running job no longer holds the engine's
  output in memory until the job ends. It reads the exit code only; the engine
  writes its own log beside the job.
- The statistics help says, in the four languages, that cost per job counts
  what a job spent in the selected period only, so a job that began earlier
  shows a part of its cost.
- An egress proxy that is not running is no longer started again on its
  existing allowlist file, which the run container can write. It is removed and
  created from a list written at that moment, and the list is never written
  through a link or a second name of another file.
- The environment report of `adore init` no longer says that the Azure sign-in
  is missing. It runs before the organization and project are known, so it
  now says that Azure access is verified with them later.
- In French, German and Romanian every setting has a short name of its own.
  For 52 settings the interface showed the first sentence of the help text as
  the name.

## [0.19.0] - 2026-11-17

### Changed

- **BREAKING: ADORE conducts AEGIS 0.16.0 and requires AEGIS 0.16.0 or newer.**
  Tasks follow one stage order, frame to done, where specify and design may be
  recorded as skipped; journals without a `path:` line are accepted and an
  older AEGIS is refused at probe and by doctor.
- **BREAKING: run state no longer records an AEGIS path.** Delete existing
  `runs/<run-id>` directories under the state store before starting this build.

### Removed

- The `[workflow] quick_label` setting, its `agent-quick` forge label and the
  frame quick-label prompt; a config that still names `quick_label` is refused.

### Fixed

- Change history waits for the project catalog before reading evidence, so a
  slow catalog no longer blanks shown evidence or interrupts a manual Refresh.

## [0.18.0] - 2026-11-16

### Added

- Restart cancelled jobs from Jobs or Tickets with a selected workflow, fresh execution resources and budgets, durable admission and retained navigation to earlier executions.

- Azure DevOps Services adapter for scoped Boards Work Items and Repos PRs through
  Azure CLI, with CLI/GUI configuration, process mappings, separate tag/PR-label
  signaling, replay-safe comments, advisory CI, onboarding and operator acceptance guidance.

### Changed

- Centralize project licensing with REUSE, compact source documentation and agent instructions, and synchronize release metadata through one version command.

- Speed up Python test fixtures with worker-local cached example input and inexpensive real Argon2 outside authentication contracts; retain production hashing for authentication tests and allow an explicit override. Run Python test files across two isolated workers by default, with serial targeted execution available. Use inexpensive real hashing and fewer heartbeat writes in the disposable browser server.

### Fixed

- Stabilize configuration and heartbeat test fixtures under load; align affected
  browser journeys with retained Settings disclosures, cancelled reads and current refresh feedback.
- Coalesce manual Statistics refreshes until both reporting sources finish, even
  when one completes earlier, without changing independent automatic polling.

- Refresh Statistics, Jobs, consumption, change history and Users without blanking
  valid same-context content or resetting controls. Coalesce reads, publish scoped
  reporting cohorts together, show explicit informational stale/retry feedback,
  and preserve settings drafts and authorization/integrity failure boundaries.
- Allow up to 30 seconds for Pi conversation startup inspection, separately from
  the final usage check, while preserving cancellation and shorter stage deadlines.
- Confirm cancelled-job Restart with both predecessor and successor ownership intact;
  distinguish a refused restart from an unconfirmed result that may already have created a job.
- Keep the System status storage label, availability badge and free-space value together.

- Address Azure REST operations by exact Microsoft location IDs rather than ambiguous
  resource names, retaining the official extension's host authentication.
- Launch the standard Windows Azure CLI through its bundled Python without shell
  expansion, including prerequisite checks and PR label/Work Item association commands.
- Use the configured bot identity for host-side target merge commits; only proven file conflicts relaunch the executor, while Git configuration and infrastructure failures preserve the job as a Git integration error.

## [0.17.0] - 2026-11-15

### Added

- Choose With AEGIS or Without AEGIS for each manual Start/Restart, including CLI and durable web operations; new-job project defaults support automatic detection or Direct. Direct bypasses installed AEGIS procedures while preserving other repository rules, persistent Pi conversation and existing orchestration controls.

- Windows/Linux delivery offers explicitly named offline and online archives. Offline includes Node, Pi, its web extension, fd and ripgrep without installation downloads; online includes Python/application dependencies and installs Pi later using host Node/npm.
- A separate compressed executor-base image archive can be built/exported for offline Docker/Podman import on Linux or Docker/WSL on Windows; project-specific and proxy images are outside standard delivery.

### Changed

- Compact failed-job actions into Retry and explicit AEGIS/Direct abandon-and-restart buttons, with short browser confirmation and no extra page panel or helper paragraphs.

- Keep ticket Start workflow, required priority and confirmation actions on one compact row, without repeated helper paragraphs.

- Keep the pre-release web schema identifier fixed at 1; delete `ADORE_HOME/web.db` and `ADORE_HOME/web.db.initialized` before starting this build with a refused web store (web accounts, grants and command history reset).

- Keep one private Pi implementation conversation per job across stage, continuation and correction processes, with incremental prompts and per-attempt usage; retain existing checkpoints, cancellation, token renewal and independent-review policy.
- Delete unfinished `runs/<run-id>` directories from builds with ephemeral Pi histories before starting new jobs.

- Start packaged ADORE using lightweight metadata checks and stop through instance ownership without scanning installed files; complete integrity/dependency verification remains available separately with `--verify`.
- Pin native and container executors to Pi 1.5.2 and regenerate the offline provider/model catalog, including GPT-6.1 Terra.
- Pi stages now use only the current RPC transport; archive and conversation retention remain available.
- Remove `executor.command`, `executor.mode`, `readiness.max_scope_hint`, `clarification.reminder_after`, `review.review_reminder_after` and `metrics.capture_resource` from TOML, and delete affected `runs/<run-id>` directories before starting fresh jobs.
- New OpenAI projects default to `gpt-6.1-terra`; explicitly configured project models are preserved.
- Remove the lazy `LocalBackend` reexport; import the adapter from `adore.local_execution`.

### Fixed

- Fingerprint Git progress from exact stdout bytes so literal replacement characters, non-UTF-8 file data and large generated diffs do not terminate jobs; retain Git command and path validation.

### Removed

- Remove obsolete AEGIS requirements, detached historical specification evidence and product tests dedicated to retired features or repository release scripts; align current contracts and test links with the implemented product.

## [0.16.0] - 2026-11-15

### Added

- Queue job instructions from Agent sessions for immediate or after-work delivery through Pi acknowledgements, with durable ticket-comment replay.

- Live agent sessions show completed activity every three seconds, unfinished tools/thinking and safe archive handoff.

- Browse completed agent sessions with literal recorded prompts, tool calls/results, reasoning and usage through authorized no-store reads.

### Fixed

- Keep valid session records readable when their optional message timestamp is absent.

- Restore concise four-locale repository URL and project-identity guidance in enrollment with accessible field associations.

- Keep project identity visible through brief Windows metadata read contention and refuse unreadable identity scans.

- Complete four-locale instruction API errors, align packaged Pi guard policy text and restore environment-status/catalog verification contracts.

- Remove the redundant project capacity panel from Settings, Statistics, History and Access.

- Preserve omitted import identity fields and original environment acceptance statuses through durable configuration; refuse private request storage failures with sanitized service errors.
- Bound transient Windows run-state sharing contention so concurrent readers do not interrupt jobs; persistent failures preserve evidence and current ownership fences.

### Changed

- Delete retained repository containers without the current `io.ddp.adore.git-binding=pointer-v1` label before starting fresh jobs.
- Remove `workflow.verify_command` from `config.toml` before starting this build.
- Remove unused frontend sources and generated local remnants, keep source-checkout configuration local, and move live runtime verification into `02_Tools/build/`.
- Simplify the configuration example and refresh setup, credentials and container documentation.

- Consolidate current operator guidance into one quick reference and update all five presentations for ADORE 0.16.0.
- Group repository tools by setup, build and package responsibilities; name delivery commands and launcher templates explicitly and keep final package output in `07_Delivery/`.
- Remove superseded planning material and duplicate manuals; keep current user and technical guides together.

- Delete affected `runs/<run-id>/` directories with an empty `execution` record before starting this build.
- Every job pins one execution plan and resource identity, including containers without preparation.

- Maximize and restore Agent sessions without losing the conversation or draft; align session controls above the chat.

- Compact session controls and message actions; flatten the conversation and keep its viewport height bounded.

- Merge job evidence into Activity, Agent sessions and Job details, with branch/review metadata and collapsed diagnostic.

- Remove the budget explanation and Details disclosure from job budget cards.

- Sort global and project Tickets by number, project, title, labels or status before pagination.

- Separate project Jobs and Tickets, keep budgets beside job content, and page Activity.
- Present recorded agent conversations with full retained prompts, inline messages and send/queue controls.

- Separate global Jobs and Tickets with retained scopes and list controls; automatically read global tickets and show Activity, Agent sessions and Job details above the saved status.

- Compact Summary capacity into operational tiles and move cross-project capacity/current job states into a paginated Capacity tab.

- Document integrated worker acceptance, per-project parallel execution and explicit platform/distribution smoke boundaries.
- Show per-project capacity, queue causes and separate worker roles; retain Settings drafts and durable operation results across navigation/refresh. Staged lower job limits fence new admission while existing jobs continue.


- Execute scoped settings, checks and reviewed environment preparation in an independent
  bounded configuration worker; confirm durable outcomes, fence revisions/rights and
  preserve fast project saves, global administration and immediate admission controls.
- Run the web worker as one local supervisor with independent project workers and
  per-project run pools, fenced process trees and bounded application shutdown.

- Isolate concurrent job resources by project, serialize short shared mutations,
  preserve concurrent metrics exports and require proven ownership for cleanup.
- Guard project archive and deletion across every live execution and cleanup reservation.

- Separate short project admission from exclusive run execution and reconciliation;
  apply the project concurrency limit to manual starts, retries and resumed work.
- Add revision-bound single-run CLI dispatch, preserve live foreign owners and
  exclude initial queue waits from active execution budgets.
- Delete each project's `store_root/runs` before starting this build.
- Persist scoped execution/configuration claims, worker generations and process-bound ownership;
  recover only demonstrably dead owners and fence stale results and publication.
- Confirm Start at durable job admission and Cancel only from the actual saved cancellation result.
- Delete `ADORE_HOME/web.db` and `ADORE_HOME/web.db.initialized` before starting this build.

### Removed

- Retired validation evidence, event names, route aliases, AEGIS listing stages and session truncation variants.
- The completed one-off DCP record conversion tool.

## [0.15.0] - 2026-11-12

### Added

- Configure whether each project requires human approval before PR/MR publication.

- Import complete project ZIPs in one automatically validated dialog, retaining
  exact configuration and executor image sources together with monitoring paused.

- Retain shared executor image recipes from Dockerfiles or source ZIPs and export
  project configuration with complete local-base definitions from one compact dialog.
- Include the standard executor base definition automatically in source exports.

### Fixed

- Compact Project Summary, remove its redundant executor tile, show Settings save controls only for pending work, and align Job scope with Tickets/Jobs tabs.
- Remove the verbose job-search hint while retaining the search limit and filters.

- Redesign Job details with a compact ticket heading, explicit next action, resources and evidence tabs.

- Save complete project exports directly, with recipe administration kept in Technical details.

- Align the ticket Actions header and buttons to the right, keeping desktop actions on one row.

- Keep raw configuration export options and feedback in dialogs with symmetric Settings actions.

- Keep Provider, Model and other single-line Settings controls at normal height.
- Retain verified executor output through live read conflicts and summarize completed launches.

### Added

- Web imports automatically prepare missing shared executor and network-proxy
  images, show progress, share concurrent preparation and support retry before
  saving a project. Existing images are reused, including through WSL.

- Jobs identifies AEGIS and Direct workflows and shows recorded agent attempts.
- Enroll repositories with or without AEGIS. ChatGPT subscriptions use server
  sign-in without an API-key selector; container choices include detected WSL runtimes.
- ADORE observes the agent's AEGIS journal and direct summaries, binds candidates
  to human approval and publishes approved changes. Repository checks belong to
  the agent; ADORE no longer runs strict AEGIS checks or standalone test commands.


### Fixed

- Restore enrollment and raw import actions after deleting the last project,
  and simplify the delete confirmation while keeping the exact-name instruction.

- Simplify enrollment helper text and credential spacing; automatically check setup
  and server access on entering Verification, with one manual recheck action.

- Check the configured container daemon, including WSL, during readiness and report
  unavailable services or executor images before starting ChatGPT sign-in.

- Read rewritten Direct summaries reliably on Windows, retaining file replacement
  and modification checks.
- Keep Direct Jobs readable across publication reset/retry history, while refusing
  invalid execution stages.
- Make tests independent of host shells, default encodings, newline
  conversion and symlink privileges; give large parameter cases bounded test IDs.

- Use the configured workflow Python for both AEGIS probes during `adore init`, and name it when unavailable.

- Keep healthy projects visible in Overview when another project's job state cannot be read.

- Narrow the ticket number column to leave more room for the other columns.

- Show the native Pi check and its Node error in enrollment for server execution.

- Use even spacing and keep the empty project card focused on enrollment or access.

- Stop checkpoints containing suspicious new system-cache or literal environment-variable paths.

- Open Add user and account password resets from the Users list with shared confirmation and eye buttons. Own-password changes also use confirmation and eye buttons.

- Announce the initial web account and remind its administrator to change the factory password.

- Clarify enrollment and project settings, preserve current readiness evidence, and support Pi reasoning effort.

- Complete localized setting help for Pi reasoning effort and native execution.

- Preserve reasoning effort when saving the agent connection and keep wide ticket source in its own scroll region.

- Retry brief Windows profile file locks while saving project settings.

- Keep typed folder paths when a directory listing finishes loading.

- Correct History targets and outcomes, and retain CLI job deletion evidence after removal.

- Confirm cancellation and clarify cleanup, worker activity, monitoring updates and project empty states; exclude configured epic tickets from pickup.

- Reconcile status labels during notification replay and identify the execution backend and web Retry in failure comments.

- Refresh the committed web bundle and detect stale frontend assets before packaging.

- Job details explains normal states in four languages, shows current-stage failures, event stages and seconds, safe Markdown questions, useful host-captured executor diagnostics and a real consumption refresh action. Concurrent usage snapshots retain verified prefixes without falsely reporting corruption.

- Budget defaults use 20 launches across CLI and web enrollment. Job details shows launches and cumulative active time with limit warnings; reviewed budget-only saves allow parked jobs and apply at the next attempt or resume without resetting consumption or progress. Unavailable current limits preserve valid job evidence and recovery controls.

- Confirmed web abandonment restarts failed tickets after owned resource/worktree and leased remote-branch cleanup. Stable drift has a useful Job details recovery path; CLI deletion reports clean ownership failures and web-worker lock guidance, with explicit saved-native-ownership cleanup.

- Concurrent job deletion no longer interrupts project/run listings; corrupt state remains visible and unrelated read errors still propagate.

- A late project-list response no longer replaces a newer explicit host-check result; subsequent background polls still refresh verification.

### Changed

- Delete the run-state directories under each configured `store_root/runs/` before starting this build.

- Delete each configured statistics database before starting this build; summaries now record workflow.

- Store agent prompts as shipped Markdown files in `adore/prompts/`, preserving the text sent to Pi.
- Use the executor's completed AEGIS validation for candidate approval, eliminating the duplicate strict run by ADORE.

- Offer detected Docker and Podman commands in project Settings, including Windows WSL, with manual entry and WSL image suggestions.

- Open raw TOML import in a Projects dialog with automatic file validation. Remove the browser project configuration clone workflow.

- Refresh project Settings, Access, History and global Change history automatically. Settings pauses while edits are unsaved. Project History uses automatic updates in place of its Refresh buttons.

- Delete each project profile’s `readiness.json` before starting this build; workflow observations are now separate from prerequisite checks.

- Ticket details place Body display and its selector together on the right of the description heading; action buttons wrap without splitting words when details open.

- Tickets render descriptions and comments as safe Markdown by default, with exact source mode saved per account, localized controls/help and keyboard-friendly themed layouts. HTML stays literal and images never load automatically.

- Web preference storage changed: delete `web.db` and `web.db.initialized` in the ADORE home before starting the new build.

- Project Settings saves all edited values with one Save action, confirms important effects, preserves failed drafts and uses the full row width for descriptions and controls.


### Added

- Export a reviewed Docker build bundle alongside the raw project configuration.

- Support ChatGPT subscription sign-in and scoped Pi execution natively on Windows and Linux/WSL2, with temporary stage tokens.

- Opt-in agent-controlled system-package installation in job containers, independent of network access, with reviewed settings and pinned recovery.

- ADORE installs and verifies the pinned Pi for native Windows and Linux jobs. Native stages use isolated RPC with the current service account and optional project tools PATH.
- Clone destinations offer automatic/custom locations and an administrator-only read-only host folder picker with Windows drives, Linux navigation and optional new subfolder names; selection never creates folders.

- Complete portable user distributions: native Windows x64 ZIP and Linux x64
  TAR.GZ include managed CPython, locked web dependencies, compiled UI and
  simple start/stop/CLI wrappers. The launcher opens a ready browser interface,
  reuses the existing instance, bounds restarts and logs, keeps user data outside
  the extracted application and verifies package checksums. Build and acceptance
  tooling live in `02_Tools/`; packages and receipts are generated in `07_Delivery/`.

- **Internet access for the agent.** Settings → Agent and model has **Internet access for the agent** (`[executor] internet`, default Off) and **Web search** (`[executor.web] search`: `exa`, the keyless default, `brave`, `tavily` or `none`). Off: a container run sits behind its per-run egress proxy, which admits only the model provider's hosts (from the pinned Pi's own provider data, now `hosts` in `adore/pi_catalog.json`; `api.openai.com` for a ChatGPT subscription; the endpoint's host or IP address for an OpenAI-compatible endpoint) plus `[container.egress] allowlist`; Pi loads no web tools and its system prompt says that only the model provider is reachable, so `curl`, `npm install` and `pip install` fail. On: open network, Pi loads the pinned pi-web-access extension with an ADORE-written `web-search.json`, and downloads go through bash. A Brave or Tavily key (`BRAVE_API_KEY`, `TAVILY_API_KEY`) is saved under Authentication, also for a ChatGPT subscription, and reaches only internet-on runs. Settings warns while On that a malicious page could try to make the agent send its API key or ChatGPT token out, and shows the switch as not enforced for a project installed on the server. **Check host prerequisites** adds the egress proxy image (Off) and the search key (Brave or Tavily). The egress proxy admits IP addresses as well as host names and gets the `--add-host` options of `[container] run_args`; the unattended install scripts refuse `[executor] internet = true` unless `--allow-open-egress` / `-AllowOpenEgress` is passed.
- **Sign in with ChatGPT from the web interface.** An administrator signs the ADORE server into one ChatGPT Plus or Pro account under Settings → Agent and model → **ChatGPT sign-in** of a project whose provider is ChatGPT subscription: ADORE runs Pi's own OpenAI sign-in in a one-off helper container from the project's image, shows the OpenAI link, and the administrator pastes the browser's `127.0.0.1:1455` redirect address back (no browser on the server; the state is checked first; 15 minutes at most; Cancel and **Disconnect ChatGPT**). The sign-in lives in `<ADORE home>/chatgpt/` (Pi's `auth.json` 0600 and lock, a stable installation id) and is shared by every ChatGPT project. Before each stage ADORE gets an access token valid for the stage limit plus five minutes, refreshed under Pi's lock in the helper container (the only container that mounts the directory), and gives Pi only `OPENAI_API_KEY=<access token>` in that stage's exec environment, masked in evidence; the refresh token never enters a run container, and a stage without a token fails naming the cause. Status is **Signed in**, **Not signed in** or **Sign in again** (unreadable sign-in or a refused refresh such as `invalid_grant`). Refusals (`subscription_sharing_user_not_eligible`, declined, rejected code, OpenAI unreachable) have their own messages in four languages; Test AI connection adds `sign-in-required`, `subscription-refused` and `usage-limit`; the readiness check of a ChatGPT project adds `executor_sign_in`; the model list offers the models of Pi's ChatGPT catalog (`chatgpt_models` in `pi_catalog.json`, for example `gpt-5.6-luna`). ChatGPT projects need container execution and stage time limits of at most 3000 seconds. The routes are admin-only with CSRF and audited by cause code without any token, code or address: `GET`/`PUT`/`DELETE /api/v1/chatgpt-sign-in`, `DELETE /api/v1/chatgpt-sign-in/pending`, `POST /api/v1/projects/{name}/chatgpt-sign-in`. ADORE is free today; offering it hosted or paid with ChatGPT sign-in would first need OpenAI's interest form. Rebuild the executor image (it now ships `/opt/adore/pi/adore-chatgpt.mjs`, checked by `docker/verify-runtime.sh`).
- **Choose Pi's provider, model and credential, or an OpenAI-compatible endpoint.** Settings → Agent and model and enrollment step 2 offer **Provider** (Pi's API-key providers, read offline from the pinned Pi 1.4.0 into `adore/pi_catalog.json` by `02_Tools/generate_pi_catalog.py`; **ChatGPT subscription**; and **OpenAI-compatible endpoint** for LM Studio, Ollama or vLLM), **Model** (Pi's list for the provider, or any typed ID) and, for an endpoint, **Endpoint base URL** (the address as seen from the selected execution environment) and **Endpoint API type**. Provider, model and endpoint are reviewed and applied as one change (`executor.connection`). The API key is saved in the project's credential store under the variable Pi reads for the provider (OPENAI_API_KEY, ANTHROPIC_API_KEY and so on; ADORE_ENDPOINT_API_KEY, optional, for an endpoint) and reaches Pi only as that variable; for an endpoint ADORE writes Pi's `models.json` into the ADORE-owned agent directory before every stage. Enrollment takes no key and names the variable to save after creation. New `GET /api/v1/pi-providers`.
- Enroll a project from its repository URL: **Read repository** detects the forge (github.com, gitlab.com or a matching server tea login), repository, Gitea login and default branch, derives the project ID from the repository name (no Stable project ID field; route names new, clone and repository-source are now reserved IDs) and proposes an editable clone path `<ADORE home>/repos/<ID>`; Continue stays disabled until the repository has been read; creation clones the repository there with the server account's git credentials (or reuses a clone with the same origin), requires AEGIS and the target branch, and removes a fresh clone on failure. There is no separate existing-clone mode (a matching clone at the chosen path is reused), every field shows an example, and Clone project config uses the same step. New `POST /api/v1/projects/repository-source` and optional `clone_url` on setup/transfer requests.
- Review and create (Enroll new project and Clone project config) lists the settings left at ADORE's defaults, closed and read-only, grouped and named as in Settings, with a note that they can be changed in Settings after creation; for a clone the copied rules are not listed as defaults. The setup and transfer previews return `defaults`.
- Create the project's ADORE labels in the repository: Review and create offers **Create the ADORE labels in the repository (missing ones only)**, ticked by default, and Settings → Repository offers **Create missing labels**. ADORE reads the repository's labels once and creates only the missing ones named by the project's settings (lifecycle, hold/exclude, priorities, bug type, approval, revise, quick-path and task-type labels) with a colour and description, never changing existing labels, and reports created, existing and failed labels. New `POST /api/v1/projects/{name}/labels/ensure` and label list/create in the GitHub, GitLab and Gitea adapters.
- Choose where the executor runs again from the web: Enroll new project and Clone project config offer **Runs in** (Container or Installed on the server), the container runtime and an image with suggestions from the server's own images (new `GET /api/v1/executor-images`), the current account and optional project tool PATH for local projects, and optional credential variable names; Settings → Agent and model shows and reviews `execution.backend`, `container.runtime`, `container.image` and the local account fields. Other environment keys and image builds stay outside the web.
- The Tickets table is paged: more than 10 tickets show 10 per page by default, with **Rows per page** (10, 25, 50, All), the visible range, the page number of the page count and **Previous**/**Next**; a new read returns to the first page.
- Delete project can also remove the local clone ADORE made: an unticked **Also remove the local clone** option appears only when the clone lies under `<ADORE home>/repos`, is a clean clone of the project's repository, is not used by another project and has no linked worktree that deletion keeps (ADORE's own job worktrees are removed first); otherwise the dialog says why it stays. New `GET /api/v1/projects/{name}/delete-preview`, `remove_clone` on the delete request and `adore profile delete --remove-clone`.
- Reviewers are optional: `[delivery] reviewers = []` is valid and opens the MR/PR without a review request; the enrollment wizard, `adore init` and the Settings reviewer editor accept an empty list.

- How ADORE works now opens an in-app help center at `/help`: ten topics (what ADORE does, interface tour, adding a repository, project settings, executors and models, tickets for automatic pickup, job lifecycle, statistics and costs, administration, glossary) in English, French, German and Romanian, with search, an outline, `/help/<topic>` addresses and contextual **?** links on the Tickets view, the Add project wizard and project Settings. Content is bundled Markdown checked by `tests/help.test.mjs` for locale parity, a safe Markdown subset and valid links; AGENTS.md "Help content rules" keeps it current. The dropdown glossary became the Glossary topic.

- About > What's new lists each release's user-facing notes in the user's language, newest first and grouped New/Improved/Fixed by topic. Notes live in `04_Software/adore/release_notes.toml` with all four locales per entry, are maintained by agents under the new AGENTS.md "Release notes rules" (journal line `release-notes: ...`) and are checked by `02_Tools/check_release_notes.py` (contract, changelog dates, current version; `--since` warns on changelog-only changes); `/api/v1/about` returns them as `release_notes`.

- Browse a project's open forge tickets from its Jobs tab: a Tickets sub-tab reads them on request with ADORE pickup eligibility and job state, starts a ticket (adding its missing ready and chosen priority labels after confirmation), retries a failed job, stops a ticket (cancels its unfinished job and removes the ready label) and shows its description and comments as plain text; the job table moves to a Jobs sub-tab.


- Native projects use managed Pi with project credentials with pinned machine/environment identity, verified Windows Job/Linux cgroup ownership, native AEGIS/gate evidence, backend-aware setup/settings/readiness and user-owned tooling guidance.

### Changed

- Before starting this build, delete obsolete native run directories under `[state].store_root/runs/` that contain the old local execution plan; remove `[executor] command` and `[local]` home, environment and cgroup_root from local project TOML.

- Update the repository's managed AEGIS payload to the rebuilt 0.14.0 delivery,
  preserving project configuration and journal/history files. Enable structure,
  sequence and state diagrams for applicable Design stages. Retain optional
  CodeGraph files/configuration; upstream no longer exposes its CLI commands.


- Connect repository keeps a single Cancel button beside Verify and connect;
  remove the redundant Close button from the dialog heading.

- Enrollment and Clone project config offer remote target branches in a dropdown
  with the repository's default selected and marked. GitHub, GitLab and Gitea,
  including self-hosted remotes, share one bounded Git read. Rereading retains an
  explicitly chosen still-existing branch; empty or malformed listings cannot
  silently select a fabricated default.

- Simplify the host folder chooser to compact directory rows, single selection,
  double-click/keyboard navigation and exact folder confirmation. Agent and model
  uses independent field columns; automatic executor discovery keeps optional
  re-detection under Advanced.

- Reserve delivery for the complete Windows/Linux portable archives and optional
  adjacent hashes only. Build/verification work uses automatically cleaned OS
  temporary directories; results are printed without retained logs or reports.
  Three public cross-platform commands cover repository setup, package creation
  and package verification; release/license helpers are internal and older
  source-runtime/wheelhouse packaging flows are retired.

- Portable user distributions include three concise usage, administration and
  troubleshooting guides instead of the entire documentation tree. An explicit
  packaging allowlist excludes engineering, UX handoff and source reference files;
  packaged link and inventory checks guard this boundary. Full in-app help remains
  included in four languages.

- Move host deployment scripts and the systemd template to `02_Tools/deploy/`.
  Windows and Linux installers resolve `04_Software/` in a checkout and the
  runtime root in a delivery bundle; both packagers copy deployment resources
  from the tools directory and keep bundled `deploy/` commands working.
- **BREAKING: `[container.egress] mode` is removed; `[executor] internet` decides the agent's network access and is off by default.** Delete `mode` from `[container.egress]` in `config.toml`; a configuration that still sets it is refused. A container project now needs the egress proxy image (`docker/Dockerfile.egress-proxy`) unless internet access is on. `[container.egress] allowlist` now lists extra hosts an internet-off run may reach and may be empty; a local profile refuses a non-empty one.
- **BREAKING: `[executor]` takes `provider` (required: a Pi API-key provider id, `chatgpt` or `custom`) and `model` is the model ID within that provider (`gpt-5.5`, not `openai/gpt-5.5`).** `[executor.endpoint]` with `base_url` and `api` is required for `custom` and refused otherwise; `custom` supports both execution environments. `env_keys` now lists only additional secrets, the provider's key variable is always passed, and it defaults to empty. Unknown keys, such as an inline `api_key`, are refused by name. Add `provider` to each `config.toml`, remove the provider prefix from `model`, and delete each profile's `model-connection.json` and `pending_config.json` before starting this build.
- **Test AI connection in a container runs over Pi's RPC mode** with the same challenge as Pi installed on the server (one shell command that prints a nonce, then an exact reply) and reports `credential-missing` (no key saved or set; no container starts), `credential-invalid`, `connection-failed` (provider or endpoint unreachable), `model-unavailable`, `rate-limited` and `provider-error` separately, with guidance in four languages.
- **BREAKING: Pi is ADORE's only coding agent; OpenCode, Codex and Qwen Code support is removed.** `[executor]` takes `provider` and `model`. Container runs use the image's pinned Pi. Server runs use managed Pi and require removing any explicit `[executor] command`. `default`, `stage_host_auth`, every `[executor.<name>]` table (`[executor.pi]` included) and `[labels.executor]` are refused as unknown keys, and `[container] runtime_env` or `[local] environment` names starting `OPENCODE_`, `CODEX_` or `QWEN_` are refused; move the model to `[executor] model` and delete the rest. Removed with them: the agent choice in Settings → Agent and model, enrollment and `adore init`; host sign-in staging (`stage_host_auth`, auth mode `host-auth`; container projects use provider API keys); the OpenCode-compatible endpoint form, model catalogue, endpoint probe and the host check's model-endpoint row (the Test AI connection result still shows there); local OpenCode configuration isolation and `CODEX_HOME`; and OpenCode, Codex and Qwen Code in the executor image, which now installs only Pi and pi-web-access as the coding agent. Before starting this build, finish or cancel active jobs and delete each profile's `readiness.json`, `model-connection.json` and `pending_config.json`; Statistics keeps the executor names stored with earlier usage.
- **Pi in containers runs through its RPC mode.** The executor image pins Node 22.23.4, Pi 1.4.0 and pi-web-access 0.46.0 (checked by `docker/verify-runtime.sh`) and ships ADORE's Pi guard extension. Each stage starts one `pi --mode rpc --no-session` process with an ADORE-owned agent directory (`/home/adore/.adore-pi-agent`) and none of the personal skills, extensions, templates, themes or MCP servers; the guard, loaded with `-e` without project trust, blocks `git push` and `gh`/`glab`/`tea`. ADORE sends `abort` at the stage timeout or on cancel and ends the process after a grace period; failures name their class (credential, sign-in, rate-limit, model, network, provider); token usage is summed over the turns and Pi's estimated cost is not reported. Both execution environments use a fixed RPC launcher. A Pi agent directory mounted at `/home/adore/.pi/agent` is no longer read, so a ChatGPT subscription uses the server's ChatGPT sign-in instead (see Added). Rebuild `adore-executor-base:1.0.0` before starting this build.
- ADORE no longer reads data written by earlier builds: there are no migrations or compatibility while it is in development. Run state at the removed `deliver` stage or missing a current key, `profile.json` with unknown or missing keys, `config.toml` keys this build does not read (such as `[state] channel` or the Codex `{resume}` placeholder), a `metrics.db` with other columns, journal events without a timestamp or with one lacking its UTC offset, usage events without an event ID, pending configuration candidates staged by an earlier build, and audit rows without evidence are refused with a message that names what to delete or fix. The retired image-build subsystem and its `/image-build` routes are removed, and `adore cleanup` no longer recognises container and network names cut by earlier builds; remove such leftovers with the runtime CLI (Recovery_And_Maintenance.md). Statistics Trends no longer shows **Usage without a consumption date**, which every current usage event has. `POST /config/apply` requires `base_revision`, which the browser already sends. Before starting this build, delete the run directories, `metrics.db` and `pending_config.json` that the refusals name, and remove stale keys from `config.toml`.
- **Test AI connection** for Pi installed on the server now asks the agent to run `echo <nonce>` with its shell tool and then reply with a second nonce. It reports connected only when the shell call completed and printed the nonce and the reply is exact; a missing, rejected or failed shell call reports the new reason `tool-call-failed`, with guidance in four languages to check the agent's permissions. The local test is bounded at 90 seconds instead of 45 and keeps up to 1 MiB of agent output instead of 64 KiB, so a local Pi test, whose events repeat the whole conversation, can pass at all. Container profiles run the same challenge over RPC. The help text, the host-check row and the docs no longer say tools are never checked.
- **BREAKING: ADORE conducts AEGIS 0.15.0, where validate closes the task, and
  requires AEGIS 0.15.0 or newer.** The conducted paths are frame, specify,
  design, build, validate and done, and the quick path frame, build, validate
  and done; the deliver stage and `6_deliver.md` are gone. The executor's
  validate session ends with AEGIS's final `check --strict --run`, `report` and
  `advance` to done, and that validate -> done advance triggers ADORE's own
  strict check and the candidate-bound approval. After approval ADORE only
  pushes the branch and opens or adopts the draft or ready MR/PR: no executor
  session and no AEGIS command runs, and the branch is pushed once. A done task
  ADORE holds no verification evidence for (an invalidated approval, a run-ahead
  session) gets one fresh session that returns it with `advance --to
  validate`; a failed independent check counts one validate failure and a
  remediation session returns the task from done to validate, build, design or
  specify.
  A run keeps the stage done while it waits for approval, publishes and is in
  review; ADORE records the fingerprint it published, so `retry` returns a run
  that failed after publication to review, resumes publication of an approved
  unpublished candidate (also after `reset --to publishing`) and conducts any
  other run from done; publication refuses a run outside stage done or the
  publishing pointer with `PUBLICATION_STAGE`. The probe and the readiness check refuse an older AEGIS with a
  message naming 0.15.0, so runs begun under the deliver flow, including runs
  already in review, are not carried over; run records and run-journal events that name deliver
  are refused. Stage prompts name `advance`, `log` and `pause` (`pause --blocked`
  for questions), the continuation context names `brief` and the journal State,
  and the human handoff note names `brief` and the full task journal instead of
  the retired Handoff and Stage report sections. Re-verified against the installed 0.15.0 CLI: the version line,
  schema 1, the `status` list and task documents (a legacy deliver journal is
  listed with the validate step file; the State block is not part of the JSON),
  the `check` document and `--run` records, the single-path `task` output and
  the `report appended to` confirmation.
- `[workflow] stage_timeout_overrides` and the Settings stage-limit editor cover
  the five stages frame, specify, design, build and validate; a deliver key now
  fails configuration validation as not an AEGIS stage.
- Refreshed this repository's own `.agentic/` companion to AEGIS 0.15.0, removed
  its CodeGraph plugin and enabled structure, sequence and state design
  diagrams. The companion governs how ADORE is developed and does not ship in
  the runtime bundle.

- Projects offers three separate actions, each on its own page: **Enroll new project** (guided wizard starting directly at Repository and identity, five steps), **Import project config** (upload an existing `config.toml`, such as one saved with Download raw configuration once its inline secrets are replaced) and **Clone project config** (`/projects/clone`, rules from a project on this server or a portable settings file). The duplicate Enroll an existing configuration button and the in-wizard method buttons are gone; help topics follow in four locales, and a refused browser Back keeps the current page address.

- Redesign About: the DDP Engineering logo on a dark band, ADORE and its version as the largest text, and What's new, License and Third-party notices buttons with both license texts folded until pressed; Tab cycles inside the dialog.

- Show the header Refresh and last-refresh time only on pages that do not update themselves (Users, Change history and a project's Settings, Access and History); Overview, Projects, Jobs, Statistics and System status refresh automatically.

- Steady change history evidence: Evidence opens on a full-width row below the event so the table columns no longer resize, operation correlations and configuration revisions show their first 12 characters (full value on hover), and base/candidate revisions appear only when recorded.

- Tidy user project access: Assigned projects opens full width below the account, each project is one checkbox row with its name and its forge and repository path in columns (the unique name is added when display names repeat), and creation choices use the same rows; reviews and results keep the stable project IDs.

- Compact System status: audit retention shows the current limits (Unlimited when none) above the prefilled form with one short impact sentence, the control worker and storage are compact indicators in one row, and storage is grouped by physical volume (`volume_id` in `/api/v1/system/storage`) - one line for a shared disk, a table only for several.

- Show each Statistics per-project family once: the All projects scope line, the Projects tab and the Repository table are removed; Summary lists job counts and average elapsed per project, Usage consumption, costs and unpriced events per project, and Quality rework, revisions, repairs and review rounds per project, each with the repository under the project name.

- Simplify the Jobs table: Ticket, Project, Status, Last activity and lifetime token Consumption, sortable on the server by Ticket, Project, Status or Last activity (`/api/v1/jobs-page` `sort`/`order`); the Selected period line, selected-period consumption, project/run identifiers, outcome text and activity-age hints leave the rows (identifiers and outcome stay in job details).

- Align the global Jobs page with the project hub: a compact project selector and the same Tickets/Jobs sub-tabs (`view=jobs`), with All projects Tickets reading every authorized active project into one table with a Project column; the ticket-number start form and the scope/worker explanations are removed (start a ticket from Tickets), and worker status appears only when it needs attention.

- Compact the Statistics Trends tab: one table with a row per period bucket and inline bars replaces the chart plus its duplicate table, time zone labels and measurement labels are gone, coverage shows as compact values, and the separate Estimated cost section is removed (administrators find unpriced usage events among the Usage totals and estimated cost per project in Projects).

- Compact the Statistics Quality tab: delivery quality, administrator cost per job and MR/PR revision/pipeline repair totals use the compact Usage-style values without explanatory paragraphs, and the daily revision table lists only days with activity.

- Compact Statistics: the reporting period is one row (project, From, Through, Group by, All time, Export CSV) without the time zone selector or explanatory text, and Summary shows only the measure cards (no current-state count, heading, scope line, explanations or Messages); job elapsed time joins the Usage totals as compact values and the per-job consumption table is removed because Jobs already shows it; the Usage table sorts by column instead of executor/model filters, and the redundant Rebuild usage history button is removed (reads already reconcile usage); periods use UTC unless the link supplies a time zone.

- Order project hub tabs Summary, Settings, Jobs, Statistics, History, Access.

- Show a project's Jobs and Statistics as tabs inside its project hub, with job detail opening in the Jobs tab and no repeated project selector or scope panel; Overview, Jobs and Statistics pages identify their scope only through their own Project selector.

- Move Admin estimated prices from their own project tab into Settings → Agent and model; prices are recorded for Pi and its configured model, so the form asks only for effective date and input/output rates; older `/prices` links open Settings.

- Show pending settings above category groups with changed values and adjacent Apply/Discard; fold complete review/technical evidence and clearly block unchanged simple candidates.

- Consolidate executor configuration in Settings → Agent and model, with reviewed launch-command and model settings and names-only provider authentication controls.

- Clarify externally configured installation values in Technical details and align Workflow Python command API authority with its read-only GUI.

- Enable reviewed Implementation edits for human-answer duration, question rounds, retry-delay lists and all six stage timeout overrides, with localized typed controls; validate the active answer deadline independently of the reserved reminder.

- Clarify implementation settings in four GUI locales with executor-launch and active-work names, consistent candidate review and accurate capacity, telemetry, timing, file-count, checkpoint and quick-path guidance.

- Enable reviewed Repository editing of job branch templates and optional naming rules, with four-locale names/help and a revision-bound Python-checked example; retain external runtime paths and reject malformed or unevaluable branch naming in CLI and GUI.

- Group Project Settings by Git delivery flow: Repository, Tickets, Implementation, PR/MR and review, Statistics and informational Technical details; add topic disclosures and a single integration-branch editor referenced from PR/MR, retain separate Executor configuration, and omit inactive GUI controls.

- Default acceptance-criteria pickup checking to false and maximum additional revision rounds to five; move the revision limit to Limits and recovery with accurate exhaustion guidance.
- Remove the inactive known-component requirement from CLI/web configuration and portable rules; portable working rules now contain fifteen fields.

- Separate ready/answered ticket actions from five initially collapsed status-label settings, localize their names and lifecycle help, and hide inactive executor-prefix and scope-hint controls while preserving technical configuration.

- Clarify the Target branch setting in all four GUI locales, including its new-job base and PR/MR destination, with consistent row/editor/review naming.

- Rename reviewer settings to Request review from and support a localized multiline account editor through typed reviewed configuration apply, with strict list validation.

- Enable guarded progress commit publication by default in CLI and GUI; preserve explicit project overrides and final human publication approval.

- Allow `delivery.draft = false` to create review-ready PR/MRs after fresh human publication approval; settings show localized Draft/Ready for review choices. Existing review records retain their state, and ADORE never merges.

- Move execution environment preparation outside ADORE: Executor configuration now shows conditional container Dockerfile/server-profile instructions and effective image; Settings and guided enrollment omit environment editors.

- Unify executor settings and Provider credentials in one panel with heading Test AI connection; offer server-validated launch command presets through reviewed dropdown edits.

- Balanced Settings description/value columns and collapsed project categories on entry.

- Moved setting Edit actions beside Active value and removed the separate action column.

- Simplified project Settings and added administrator preview/download of original TOML, including inline secrets, in place of the portable export panel.

### Fixed

- Native Python commands use managed UTF-8 standard-stream encoding so Windows AEGIS validation retains non-ASCII evidence without relaxing corrupt-output refusal.

- Native ChatGPT configuration errors now explain that ChatGPT sign-in requires a container project.
- Pi execution plans pin provider, endpoint, internet and search settings; package-enabled RPC stages retain redacted, bounded evidence and settle timed-out processes before reuse.
- Delete affected job run directories in the configured state store before starting this build; saved execution plans require the current Pi policy.

- Integrate the current AEGIS workflow with native retry, backward stage routing,
  independent container package permission, Git context and timeout recovery.

- Quiesce timed-out container commands before retry, preserve the same installed environment, and fail closed when safe recovery is unconfirmed.

- Preserve native Git discovery in new job containers with a read-only linked-worktree pointer, clear inherited repository selectors, validate binding evidence and retain warm resources. Use direct WSL argument transport so shell expressions and paths reach the container literally.


- Executor output archives preserve the 64 KiB package-log byte limit on Windows without newline expansion.

- Preserve inherited PATHEXT in native executor environments so Windows shell
  commands resolve installed tools such as Git and Python.

- Align executor journal editing with rebuilt AEGIS 0.14.0 guidance: preserve
  task identity, original legal content, authoring links and append-only history.
  Capture and replay its unchanged companion CLI/schema contract with malformed
  evidence regressions; ADORE and companion releases retain independent versions.


- Explicit Retry refreshes the installed native executor and inherited environment
  on the same host/account for every job and executor, preserving task/worktree,
  history and cumulative budgets. Failed rearming returns a nonzero CLI result;
  web operations show the saved failure cause instead of generic rejection.


- Accept AEGIS backward stage routing within the selected workflow, including
  Design to Specify. Save the actual stage before checkpoints and report typed
  checkpoint failures without leaving an orphaned working job.

- Preserve stdout/stderr through the Windows background supervisor so successful
  native version and model checks no longer appear to return empty responses.

- Local readiness shows one concise explanation and retains safe failure causes/exit codes;
  native version checks accept stderr, and Pi connection checks identify provider/model failures.

- Recover missing external Gitea logins through bounded current-account discovery
  in standard Windows/Linux configuration roots, preserving scoped credentials
  and explicit overrides. Missing or ambiguous sign-in now explains the localized
  Connect repository flow without application-specific paths or credential copies.

- Automatic command launches disable Git/generic pagers per child environment and
  suppress Windows console allocation, including worker/native executor launches,
  while retaining captured output, timeouts and process ownership.

- Manual ticket Start now runs the selected ticket while monitoring stays paused,
  preserving all other admission checks and displaying specific, localized failure reasons.

- Reviewed web settings tolerate brief Windows file-read locks and retain the candidate with an explicit error if saving remains unavailable.


- **Check details** for a project that runs on the server no longer repeats the local-execution notice in the *Local execution* row. The notice appears once at the top; the row says what it checks (the selected agent's tools for the server account and its existing sign-in or a provider API key) and, when the check fails, how to fix it: sign the agent in on the ADORE server under that account, or save a provider API key in Settings → Agent and model, and check the installed tool PATH.
- Manual Start remains available while automatic monitoring is paused. When the worker cannot start a queued ticket, `adore run --once --ticket N` prints `error: ticket #N not started: <code>` (`pickup_paused`, `at_capacity`, `aegis_probe_failed`, `not_eligible`, `conductor_busy`) and the operation keeps that `reason` plus a `detail` with the engine's last 20 lines (at most 2000 characters, ANSI removed, credentials redacted), shown as a sentence in the user's language and a bounded block in Tickets, Jobs and the project status and returned by `GET /api/v1/operations/{id}`; every failed engine operation keeps its `detail`. Labels a refused Start added stay on the ticket, and the notice names them. Start and Stop confirmations open under their ticket, and the Start message names the chosen priority label instead of the word Priority. The web database schema changed (operations gain `reason` and `detail`) and is not migrated: delete `web.db` and `web.db.initialized` in the ADORE home before starting this build. ADORE now refuses a web database from any other schema with a message naming both files, and no longer upgrades older ones.
- A `NO_STAGE_PROGRESS` stage failure (the executor exited 0 but AEGIS stayed at the same stage) now carries the executor's last stderr lines in its evidence: up to 20 lines and 2000 characters, ANSI colour codes removed and credentials redacted on the whole stderr before it is cut, so a cut never separates a key from its secret. The incident and terminal comments on the ticket, the run journal and Job details show it, so a cause such as auto-rejected tool permissions is visible without reading `io/stderr.log` on the server. When a failed job's evidence exceeds 2000 characters, for any error code, Job details now keeps its first line, such as `stage build failed on attempt 3/3: …`, then `...` and the end, instead of only the end.
- Native local execution on Windows passes the standard Windows machine/system variables (`PATHEXT`, `PROCESSOR_ARCHITECTURE` and the other `PROCESSOR_*` names, `NUMBER_OF_PROCESSORS`, `OS`, `SystemDrive`, `ProgramData`, `ProgramFiles`, `ProgramFiles(x86)`, `ProgramW6432`, the `CommonProgramFiles*` names, `ALLUSERSPROFILE`, `PUBLIC`) to executor gates, readiness probes and strict verification. Project tooling detects the platform again (`platform.machine()` was empty) and `%SystemDrive%` no longer turns into a literal folder inside the worktree. Account names (`HOMEDRIVE`, `HOMEPATH`, `USERDOMAIN`) and forge credentials stay excluded. The pinned local environment changes with this fix: finish or cancel local runs before upgrading, because a local run started on the earlier build is treated as drifted.
- Disabled buttons now look unavailable everywhere (dimmed, not-allowed cursor); on Enroll new project, **Read repository** is the primary action and **Continue** stays visibly disabled until the repository has been read.
- Restore the accented letters in the German, French and Romanian handoff status labels (Übergabe läuft / Übergeben, Transféré, Predare în curs), which showed "?" instead.


- Keep model and launch-command editing within the existing setting rows and select allowed credential variables through a compact dropdown with removable names.

- Web statistics and exports respect the configured summary database; statistics storage paths are managed externally with only an informational database file in Settings.

- Clarify PR/MR CI failure actions in all four dashboard languages and align the Integration branch reference with standard setting values.

- Clarify the pickup exclusion label in all four GUI locales: exclusion lasts while the label is present and does not stop already-started jobs.

- Apply configured human-merged run-branch removal to GitHub, GitLab and Gitea with exact commit protection, bounded failure reporting and consistent settings help.

- Web automatic ticket checks share CLI loop interval, capped error backoff,
  nonnegative jitter and quiet hours, with independent per-project waits after
  completion. Polling settings remain available with localized scope guidance.

- Remove the ineffective State reporting channel (`[state] channel`); the read-only durable job state folder stays.

- Complete localized corrective messages for environment, preparation, model and executor credential failures.

- Project image clients resolve native runtime executables and return captured
  bounded output, preserving real exit/timeout and fail-closed stream validation.
  Environment setup starts with backend/image controls and uses inline image
  editing, aligned fields, visible downloads and spaced actionable build results.

- Project image choices show the current image and open its reviewed editor;
  larger Dockerfile/tool-check fields, numbered instructions and a compiler
  example clarify installation, verification, downloads and paused-project prerequisites.

- Host prerequisite checks open their results immediately with checking/error feedback and an internal Close details action.

- Show one dismissible application notification, updating operation status and hiding final/ordinary feedback after five seconds while preserving worker polling.

- Host-check AI access presentation uses a current successful explicit executor test instead of reporting it as untested.

- Hide host-check time/configuration version and its explanation from project Summary.

- Gitea host sign-in checks use the supported named-login API after GUI connection. Repository connection opens a closable modal beside host checks, with an aligned HTTP consent checkbox.

- Make host-check details collapsible with a persistent verdict, clarify the checked
  configuration version and explain external repository sign-in under the service account.

- Explain project host-prerequisite checks with clear verdicts, purposes and corrective
  actions, one checked-at/revision line, honest unavailable model checks, and
  validated project-bound browser evidence.

### Added

- Shared container execution backend and immutable reviewed recipe plans with a closed version-1 Actions-style preparation grammar, same-container dependency setup before AI gates, bounded redacted evidence, identity-bound recovery and explicit capped `retry --reprepare`.
- CLI plan review and revision-bound GUI preparation selection/apply, effective-image readiness and persisted preparation outcomes.

- Project Executor configuration tab with single-owned model settings and protected scoped provider API key save/remove.
- Durable explicit model connectivity evidence bound to immutable project, configuration and credential inputs, reused by Summary and host-check access display.

- Explicit GUI model connection tests through Pi, with bounded disposable containers and redacted project/configuration-bound results.

- Project-scoped repository connection from the GUI for Gitea, GitHub and GitLab,
  with bounded account/repository verification, protected token storage, isolated
  worker/readiness CLI use and secret-free results.

- Structured redacted web change evidence with known before/after and revisions,
  distinct preparation/application/discard results, atomic identity/access/queue
  evidence, durable filesystem uncertainty and idempotent completion. Corrupt
  or unknown audit storage is rejected.
  Authorized server-filtered/paged history and project evidence accompany
  separate administrative retention settings and deletion impact (#19).

- Reviewed web account creation with explicit Admin/global or Dev/stable-project
  access, deliberate empty grants, one atomic account/grant/audit transaction,
  lifecycle-race rollback and secret-free corrective review. Account/project
  grant edits show before/after and applied results; offline negative, browser,
  localization and responsive regression proof accompanies the contracts (#18).

- Explanatory scoped Statistics with explicit all-time, separate active-now stock,
  honest zero/unavailable/partial coverage and cost provenance, server-sample
  durations, composite job lifetime/period consumption, and labeled trends with
  accessible tables. Scope URLs/CSV, stale-response and grant-revocation guards,
  four-locale narrow layouts and honest message placeholders complete #15.

- Consistent scoped web metrics with DST-aware instant boundaries, nullable
  consumption, composite per-job lifetime/period/unallocated projections and
  CSV, strict read-only analytical sources and server-selected duration samples
  and quality cohorts; current-state counts and Admin-only money remain distinct (#14).

- Portable file import and authorized source-project settings copy for new projects,
  with complete rule/default/effect mapping, explicit target reference/environment
  reconfirmation, independent stopped ownership, exact source/candidate binding,
  collision/replay/rollback guards and localized responsive guidance (#10).


- Administrator-only portable project working-rule preview/download with strict
  `adore-project-settings` schema-1 allowlist, deterministic checksum, exact package
  source-version compatibility and public roundtrip parser. Excludes credentials,
  endpoints, identity, host paths, access and history; localized export explains
  target-host setup and separate TOML/CSV formats (#9).


- Purpose-based project settings with visible catalog guidance, distinct active/
  default/proposed values and exact single-candidate review, safe copy and explicit
  apply/discard. Server metadata supplies domains; stale/idle/pause protections and
  four-locale responsive guidance remain enforced (#13).

- Action-oriented Overview and complete authorized global Jobs with safe observed
  detail timelines, project History, scoped search/advanced filters and explicit
  asynchronous command results; EN/FR/DE/RO and offline boundary/browser checks (#12).


- Authorized global/project job read API with composite identities, complete
  paging/search/status groups and optimistic source revisions. Persisted titles,
  activity and waiting evidence keep honest unknowns; strict local
  source/URL validation fails closed without external refresh commands (#11).

- Guided exact server TOML enrollment with localized source/effect explanations,
  complete safe location/runtime review, explicit bounded import checks and
  pickup-stopped completion (#8).

- Six-step guided enrollment with memory-only corrections, navigation-loss warnings,
  accessible findings/focus, explicit environment checks and exact candidate review
  before creating a project with pickup stopped (#7).
- Compatible secret-reference-only setup preview, draft verification and guarded
  revision-bound creation with complete server paths, eligibility labels and run limits.

- Stable project display labels, portable ID availability and offline structured
  setup preview contracts for web enrollment (#6).
- Atomic pickup-stopped web creation/import and persisted revision-bound explicit
  readiness evidence, with rollback, secret guards and offline boundary tests (#6).

- Accessible shared dashboard shell with the approved transparent DDP Engineering logo, real primary/account navigation links, explicit project context, content skip link and a localized delivery glossary.

- Published the Web UX implementation reference bundle, English brief, approved branding, preserved design history and integrity manifests for the existing web baseline.
- Offline Chromium browser regression tooling for the web interface: `npm run validate` runs Node tests, TypeScript checks, an isolated Vite build and Playwright journeys against a temporary API/worker home with simulated external commands. Failed browser checks retain screenshots and traces.
- Project details has an administrator-only Access tab listing the project's developers; Grant access and Remove access change one developer's access to that project at once, leaving their other projects alone. It replaces the Manage access link to the Users page.
- Administrators can delete an archived, idle project from the Projects page after typing its name; the web worker runs the new `adore profile delete <name> --force --remove-resources`, which also removes the project's containers and worktrees while keeping human-owned worktrees, external state and the audit trail.

### Changed

- Project Summary keeps host-check results collapsed behind an adjacent accessible chevron, with model evidence inside details and compact presentation above jobs.

- Project Settings keeps all project values/defaults with one permanent description, without duplicate Help or override-only filtering; global policies remain in Administration.

- Consolidated project Summary into information/action tiles and compact job lists; integrated explicit host checks and accessible modal project deletion.

- Simplified Projects to a read-only directory with a Repo forge column; consolidated project identity and navigation, with lifecycle actions on dedicated Summary.

- Projects describes new-ticket pickup as Monitoring (Active/Paused) with
  consistent pause/activate actions and concise project rows and summary.

- Compact Overview attention and active tables with one project selector and Details;
  worker faults remain visible, while reporting dates, timezone, consumption and
  repeated scope explanations stay out of the overview.

- Project hubs separate pickup from revision/time-bound verification and expose
  Summary, Settings and History alongside existing Admin Prices/Access and
  Jobs/Statistics links. Unsafe or corrupt
  job evidence hides data, and changed page sources require explicit restart (#12).


- Exact enrollment binds reviewed bytes, identity, server ownership and terminal
  state; locked reinspection rejects concurrent mutations. Memory-only corrections
  invalidate prior checks/review and changed disk files require reselection (#8).
- Long dashboard page titles wrap within narrow viewports.

- Dashboard navigation uses Statistics and Change history while preserving established URLs and supported actions. Guided fields show essential instructions visibly; status badges combine symbols and text.
- Loading, empty access and failed requests have separate presentations; failed dashboard reads withhold totals and delayed job-detail responses cannot refill another project's view.

- Every project setting's Help now explains, in English, French, German or Romanian, what the setting controls, its unit or allowed values and the effect of changing it (or that it is reserved), and shows ADORE's default value; a test keeps the texts in step with the configuration keys.
- Project details > Configuration marks every setting as set for this project or default, can show only the project's own settings, and lets administrators edit a setting on its row; common settings come first, rows say when applying needs paused pickup and which settings must be changed in config.toml. The separate common-setting and advanced key/value forms are gone.
- Project names and job ticket numbers are links; a job's View or ticket opens it in Jobs from every table, including Project details Recent jobs.
- Overview card hints say what each number covers, chevrons and sign-out use drawn icons, headings no longer touch the first field, and the Prices form preselects the project's executor.
- Metrics shows one message instead of zero-valued cards when the selected scope has no jobs.
- French, German and Romanian job-related error messages use the same job terms as the rest of the interface.
- Every web view now has its own address (for example `/projects/<id>/configuration`, `/jobs?project=<id>`, `/admin/users`, `/account`), so reload, browser Back/Forward and shared links keep the view.
- Project details now uses Overview, Configuration and Prices (administrators) tabs, with Jobs, Metrics and Manage access as links.
- My account is a top-level sidebar entry for every user; Administration lists System status, Users and Audit.
- Audit and Overview job tables load one page at a time from the server (new `/api/v1/audit-page`; job pages accept several lifecycles), and background refresh pauses while the browser tab is hidden.
- Forms mark required fields, example placeholders are styled and prefixed as examples, and password fields state the 8-character minimum.
- On phones, wide tables show a scroll shadow and Jobs filters collapse behind a counted Filters button.
- An administrator password reset now requires the account to choose a new password at its next sign-in; until then the web interface shows only a change-password screen and the API returns `password_change_required`. The bootstrap `admin` account is not affected.
- Web API errors now always carry a stable snake_case `detail.code` with optional `detail.message` diagnostics, including request validation (`invalid_request`), account and price failures, and unknown API paths (404 `not_found`).
- Ticket timelines show the latest recorded events first; subsequent pages move toward older history.
- Selected-ticket timelines on Jobs now use a table with 10/25/50/All row choices and page navigation.
- Project details uses the opened project context with a common-controls-only header and clearer spacing between metadata and actions.

- Audit retention displays saved limits and explicit zero values for unlimited retention, with localized guidance and validated input conversion.
- Platform System status, Users, Audit and account Settings show their own controls without an unrelated header project selector.
- Metrics uses one project scope across all tabs and CSV exports. Administrator
  All projects scope shows pooled totals and a project breakdown; selecting a
  project focuses every view, with assigned-project privacy for developers.
- Metrics now places project selection within its common reporting controls, with full-width project selection on phones.
- Jobs now aligns wider executor/outcome filters with localized Help explaining recorded data sources and matching rules.
- Jobs now places project selection beside its ticket/start controls and provides localized ticket-number help.
- Import project now opens a standalone page with localized field help and clears the browser-held file and preview when leaving.
- Add project now opens a standalone page with localized field help, server-side clone-path guidance and editable executor-image suggestions.
- Project details now shows redacted project settings and field guidance to assigned developers; administrators edit project configuration, endpoint and estimated prices there.
- Projects now uses sortable, paged rows with pickup, archive and details actions per project.
- Overview summary cards now expand into project or scoped job tables, with project selection in the Projects expansion.

### Fixed

- How ADORE works is now a header help button beside Refresh/About; Overview
  uses sidebar Jobs navigation without a duplicated View all jobs footer link.

- Overview project selection now precedes the selected-project context in the header;
  the primary Overview link defaults to all authorized projects. Periodic job reads
  update quietly without replacing valid tables with loading feedback; failed reads
  still withhold stale evidence, and Overview omits the refresh timestamp.

- Pending web edits reject incompatible scalar types and bind the browser's
  reviewed base; corrupted restored endpoint metadata fails closed. Dev settings
  omit financial caps and credential-bearing URLs remain redacted (#13).

- `metrics.capture_tokens` now appears in a project's Configuration and can be changed there and with `adore config set`; it was hidden and refused as a secret because its name contains "tokens". It must be true or false; any other value is refused and never shown, and other secret-looking names stay hidden and refused.
- The configuration reference and the example configuration now say that a closed source ticket cancels a waiting run (a deleted ticket or a closed-unmerged MR/PR fails it, and a run in review follows its MR/PR first), and that `remove_source_branch` takes effect only on GitLab.
- Configuration edits from the web interface and `adore config set` keep the file's CR LF or LF line endings on every OS; staging a new table in a CR LF file on Windows no longer fails as invalid configuration, and `config set` no longer rewrites every line ending.
- In `allowlist-proxy` egress mode every run gets its own proxy container and egress network: long names end in a short digest of the executor name instead of being cut to a shared value, so a run no longer starts behind another run's proxy or loses it when that run ends. Proxies and networks named by an earlier build are not recognised; remove them by hand (see Recovery and Maintenance).
- `adore cleanup` works only on the selected project's runs: on a host where projects share the agent slug, egress network prefix or worktree root it no longer removes another project's containers, proxies, networks or worktrees, nor a proxy or network another existing executor still uses, and runs with corrupt state keep their worktree and containers.
- Required-field markers now sit on the same line as their label instead of below it.
- Web error banners now show a sentence in the selected language instead of raw error codes, and clear after a later successful action or a view change.
- Add project and Import project now reject invalid project names in the browser; the name pattern had been ignored by browsers that compile patterns with the `v` flag.
- Primary buttons keep readable dark text on the accent colour when the theme follows a dark system setting.
- Improved faint project details text with stronger theme contrast, larger metadata/settings guidance and wrapping for long values.

- The web runtime now reads DCP checkpoint-bearing run state, preserves guarded
  checkpoint publication and human handoff, and shows handoffs as protected
  project history. Pending or completed handoffs cannot be cancelled by a
  queued web command.

- Creating a user and staging configuration no longer show a false form-reset
  error after success. Switching accounts returns to Overview instead of
  leaving an inaccessible administrator page selected.

- Removed repeated page headings so dashboard content starts higher. The
  project selector now sits in the top bar, and narrow metric hints, usage
  actions and account rows wrap without clipped or overlapping text. The About
  dialog stays within the viewport and scrolls internally on small screens.

### Added

- Administration now groups System status, Users, Audit and Settings in a
  sidebar submenu. Administrators can set audit retention by days and stored
  text size; the default remains unlimited. Audit, Jobs and data tables show
  10/25/50/All paging when they exceed ten rows.

- Metrics now has a shared reporting filter and CSV export area with Summary,
  Usage, Quality, Trends and administrator-only Projects tabs.

- Pi usage now retains cache-read and cache-write categories separately from
  total input tokens; the web usage view and CSV expose known categories.

- Offline media can name large, preinstalled executor images as checked
  prerequisites without embedding an additional image archive and verifies
  the Pi binary inside the image without network access.
- Append-only SQLite usage projection with immutable project/source identities,
  conflict-checked replay, and an administrator history rebuild action.
- SQLite schema 11 projects launch coverage and retains per-run journal cursors;
  replay is idempotent and detects changed or truncated earlier evidence.
- Offline installer prerequisites now match actual execution ownership:
  host Git/forge/runtime, with executor CLI readiness checked inside the
  prepared project image without an image pull.
- Immutable web project IDs for browser selection, developer grants, queued
  commands and administrator prices, preserving ownership across profile
  renames and preventing replacement-name inheritance.
- Evidence-denominated reported and estimated USD per completed and
  human-merged job, with stage failures and operator retries shown separately.
- Offline media records forge, executor and runtime host prerequisites; its
  installer offers a read-only preflight and checks image availability before
  creating the target runtime.
- Loopback-only web listener explicitly restricts trusted proxy headers to
  local peers; HTTPS login cookie and raw forwarded-header boundaries are tested.
- Compact collapsible navigation and narrow-width wrapping for small displays
  and high zoom, exercised across phone, tablet and desktop viewport sizes.
- IANA-timezone reporting with daily, Monday-weekly and monthly metrics and
  attributed-usage trends, backed by bundled offline timezone data.
- Explicit executor token-coverage signals so complete zero-token reports
  remain known zero while absent or partial reports remain unavailable.
- Administrator storage status for ADORE home and project run-state volumes,
  with a low-space warning below 1 GiB and explicit measurement errors.
- Versioned per-launch usage observations and dashboard coverage that separate
  reported, unavailable and disabled telemetry without double-counting usage;
  monetary coverage remains administrator-only.
- Stable run/attempt IDs on numeric usage events, with identical journal replay
  counted once and conflicting versioned evidence rejected in summaries and
  web metrics.
- Bounded whole-pair API/worker restart with increasing backoff in the offline
  launcher and an operator-configurable restart limit.
- Administrator staged configuration review and safe apply/discard, with
  conductor and active-work checks and paused pickup for runtime changes.
- Administrator editing of single-value project settings, with the common
  settings first.
- Project detail view linking scoped status and recent jobs to jobs, metrics,
  settings and membership management.
- Exact observed-executor filter for project job pages, with corrupt journal
  identity rejected instead of inferred from today's project configuration.
- Staged configuration apply can reconcile an interrupted metadata update and
  preserves candidate bytes across Windows and Linux.
- About now includes notices for the locked React and Python web dependencies.
- Explicit administrator host-prerequisite diagnostics on project details,
  with bounded command probes and no CLI output in browser responses.
- Searchable, status-filterable project directory with static configuration
  status, executor and UTC last activity.
- Administrator preview and byte-preserving import of an existing ADORE TOML
  configuration, with path/secret validation and paused pickup.
- Administrator project archive and restore retain job, metrics and price history while stopping web and profile-based CLI pickup.
- Optional same-origin React/FastAPI dashboard with local Argon2id accounts,
  admin/developer project RBAC, four languages, light/dark/system themes,
  project and job views, reported metrics and administrator-only costs.
- Durable web operation queue and single-host worker for selected-ticket
  start, retry, cancel and profile polling. Selected-ticket starts retain the
  existing ticket eligibility and draft-publication gates.
- OS/Python-specific offline web bundle with bundled UI and dependency wheels,
  SHA-256 verification and a `pip --no-index` installer.
- The offline installer resolves symlinked host Python executables before
  creating a virtual environment.
- Administrator password reset with session revocation; web config and journal
  views filter credential-bearing fields before sending them to browsers.
- Administrator audit-history view of account, project and operation actions.
- Per-project daily CSV export with monetary values reserved for administrators,
  plus an administrator-only global daily CSV with project/repository identity.
- Immutable administrator-managed USD-per-million-token prices and dated cost
  estimates, shown separately from provider-reported cost.
- Repository-grouped token/job/cost totals in the administrator dashboard and
  live-run usage in project headline totals.
- Separate reviewer-requested MR/PR revision and automatic pipeline-repair
  counts in daily/project metrics and CSV exports.
- Administrator-only per-revision token and cost attribution from journal usage,
  keeping reported, estimated, and unavailable amounts distinct.
- UTC-normalized daily metrics for journal events with timezone offsets.
- Project and administrator-global attributed usage views and CSV exports with
  UTC date, executor and model filters; financial values remain administrator-only.
- A queued web cancellation rechecks run lifecycle and cannot rewrite a run
  that finished before the worker reached the command.
- A worker-side cancellation watcher now rechecks grants across projects
  during any blocking command or poll, signals the conductor, and interrupts the matching executor
  container before normal cancellation cleanup.
- CLI `config set` and web configuration edits now share a local process lock,
  rejecting concurrent ADORE edits without changing the configuration file.
- Public API liveness and worker readiness endpoints, backed by a durable
  heartbeat that stays current during blocking engine commands.
- The About dialog keeps keyboard focus inside and restores it on close;
  compact layouts keep Sign out available in the top bar.
- Project-scoped, bounded Jobs pages with lifecycle and stage filters, plus
  localized status/stage labels and full overview lifecycle counts.
- Clear cached account/project data on browser sign-out and discard responses
  started under the previous session.
- Administrator control-worker readiness status with automatic refresh and
  localized ready, unavailable and check-failed states.
- Inclusive UTC last-update dates and case-insensitive outcome text filters for
  scoped, paged Jobs queries.
- Inclusive UTC daily reporting periods for project/global metrics and CSV,
  with dated-event period totals separate from all-time totals.
- Terminal job elapsed-time sample count, average and median in Metrics, with
  a separate UTC completion-period view.
- Evidence-based reviewer-rework, first-validation and human-merge quality
  rates with eligible-job denominators and open-review counts.
- Account-scoped language and theme preferences with browser fallback before
  login.

### Changed

- Developer grants are bound to the profile creation time, so a profile
  replaced under the same name does not inherit them.
- The web store records the control worker's heartbeat.

- **ADORE now watches the forge pipeline on a published draft and can repair
  it.** Each poll of an `in-review` run reads the verdict through the new
  `Forge.pipeline_status`, normalized to `success`, `failed`, `running`, `none`
  or `unknown`. GitLab reads it inline from the MR document; GitHub requests
  `statusCheckRollup` in a separate `gh pr view` call, so a gh that does not
  know the field cannot break the MR read the poll depends on; Gitea reads the
  pull for `head.sha` and then that commit's combined status. The method is
  contracted never to raise, because the poll is watching a run doing no code
  work: anything unreadable is `unknown`, which is silent.
- New `[review] on_pipeline_failure`, defaulting to `revise`, decides what a
  newly failed verdict does. `revise` starts a governed repair round on the
  same bounded path the revise label uses: a new AEGIS task on the same branch,
  earlier journals preserved, and the executor told that a green pipeline is
  part of this round's acceptance criteria. The round therefore still ends at
  strict validation and a **fresh human approval** before anything is pushed,
  so automatic repair never weakens the delivery gate and ADORE still never
  merges. `notify` posts one comment and waits for a human; `ignore` skips the
  read entirely for a repository with no CI.
- A repair round announces itself on the draft, so a reviewer watching the
  MR/PR learns why commits are about to arrive instead of seeing an unexplained
  push. The notice names the round number and how to opt out.
- Only a CHANGED verdict is a signal, and `pipeline_reported` is cleared when a
  revision starts, so a run waiting days is neither nagged on every poll nor
  repaired twice for one failure, and the pipeline a repair produces is judged
  on its own. Repairs and human-requested revisions share `max_review_rounds`,
  so a permanently red pipeline cannot loop; when the budget is spent the run
  keeps waiting in review with a comment saying so rather than being failed.

### Fixed

- Web-created projects now use an absolute per-project worktree directory,
  preventing retries from targeting a different path when the worker starts
  from another working directory.
- ADORE's host-side checkpoint commits now use the configured agent name and
  email, so a fresh clone does not depend on global Git identity settings.
- Pi JSONL completed-turn usage now records prompt, cached-input and output
  tokens once per turn. Pi's estimated cost remains distinct from a billed
  provider cost, so administrator price rules can supply an estimate.

- **GitHub and GitLab could never open a draft MR/PR.** Before creating one,
  `_publish` probes for an adoptable MR/PR by branch. `gh pr view <branch>`
  reports a branch miss as `no pull requests found for branch`, and
  `glab mr view <branch>` as `no open merge request available for`; neither
  matched the adapters' not-found markers, so the probe raised instead of
  reporting "none yet". The run then failed as `MR_CREATE_FAILED` after the
  push and after a human had approved the candidate, and `adore retry` hit the
  same wall. Both adapters now recognise their CLI's branch-miss wording; a
  genuine transport or auth failure still raises, so ADORE never opens a
  duplicate on a bad read. Gitea was unaffected.
- **A parked run on a busy ticket never resumed.** GitHub and GitLab comment
  reads fetched a single page, which is the OLDEST 100 entries, so a human
  answer past that point was invisible and the run died on
  `CLARIFICATION_TIMEOUT`. GitLab hit the cap fastest because every ADORE label
  change adds a system note. Both adapters now walk pages to the end, as the
  Gitea adapter already did.
- **The revise loop read an empty review thread on GitHub and Gitea.** Both
  routed MR/PR comments through the issue surface only, so a reviewer who
  requested changes through "Review changes" left the revision executor nothing
  to act on and the round was spent on a blind revision. Both adapters now also
  read submitted review bodies and inline diff comments and merge all surfaces
  onto one timeline. GitLab already returned diff notes.
- **An unexpected error killed the poll loop instead of one run.** `run_loop`
  caught only `ForgeError`, so an `IsolationError` from a checkpoint commit, or
  a `KeyError` from an executor template carrying an unsupported brace, ended
  the process and stranded every waiting run; the next start then failed the
  in-flight run as `STALE_WORKING`. The loop now logs any unexpected error and
  continues with the configured backoff, while `KeyboardInterrupt` still stops
  it cleanly.
- **`run_command` let some OS errors escape.** Only `FileNotFoundError` and
  `TimeoutExpired` became a `CommandResult`; a `PermissionError` or a command
  line past the Windows 32767-character limit propagated raw, past every
  handler. Any `OSError` is now reported as exit code 126.
- **The stage prompt contradicted itself about stopping.** The autopilot
  override added for AEGIS 0.13's checkpoint default said "never stop at a
  stage-boundary checkpoint", while the closing paragraph said "stop after the
  current stage". Both are reconcilable, but only via a trailing qualifier, and
  a model resolving the conflict in favour of the louder, earlier instruction
  runs the whole task in one session. Autopilot now speaks only about who
  decides and never about how far to go, and the one-stage rule is its own
  paragraph giving the reason: the session boundary is what gives ADORE a
  checkpoint, a per-stage error budget, and the chance to hand back the last
  failure. Measured on the same model, repository and ticket shape: two
  run-aheads in three launches before, none in six after.
- **A launch that produced nothing inherited the previous stage's transcript.**
  The gate protocol cleared the questions file before each launch so its
  presence afterwards could only mean this launch wrote it, but never applied
  the same rule to the output and stderr streams. An executor exiting zero
  without writing therefore had the previous stage's transcript archived as its
  own evidence and its tokens re-counted against the cost budget. Observed live:
  a build attempt archived byte-identical design output under the same session
  id. The streams are now cleared with the questions file.
- **An executor that ran the whole task in one session lost all its work.** The
  stage guard is a pure function of two stage names, so a skipped stage and a
  task completed in a single launch produce the identical hop and were refused
  alike. The run failed terminally, `adore retry` replayed the same refusal, and
  the completed work sat uncommitted. A forward jump is now accepted when the
  durable journal carries a Log entry for every stage it crossed, recorded as
  `stages-run-ahead` rather than tolerated silently; a genuine skip leaves gaps
  and stays refused. Found in the GitHub pilot, where the same model ran ahead
  in two of three launches and never once in seven on Gitea.
- **A failed publication attempt made the next one fail differently.** Every
  fingerprint refuses a dirty worktree, which is right for the first entry into
  publication, where validation guarantees a clean tree. On the paths that
  re-enter afterwards - the `_publish` retry and the approval-freshness check in
  `retry` - a part-finished bookkeeping attempt leaves files touched, so both
  died terminally on a condition they could have cleared, and a failure budgeted
  for three attempts got one. Leftover work is now settled first. The baseline
  for the candidate-mutation guard is captured once when publication begins and
  reused, so settling cannot launder an unapproved product change into the
  baseline; the guard is stricter across retries, not weaker.
- **A transient push failure ended a fully validated run.** Found in the Gitea
  pilot: a one-off `remote: Failed to authenticate user` from a credential
  refresh hit `PUSH_FAILED`, which is terminal, discarding both the run's work
  and the human approval bound to that exact candidate. The identical command
  succeeded seconds later. Every fetch around the push already retried through
  `_transient`; the push did not, because it returns its outcome as data rather
  than raising. All three push sites now retry on the same bounded schedule. A
  genuine refusal, such as a protected branch or a non-fast-forward, still fails
  every attempt and ends the run loudly.
- **Strict verification ran twice on every successful run.** The
  validate-to-deliver transition verifies, then the next pass of the conduct
  loop reads the task back at deliver and verified again, re-running the whole
  check catalogue and every configured command. Six seconds on the pilot's toy
  suite, a doubled test suite on a real repository. Re-verification is now
  skipped only when the candidate hashes identically to the one the stored
  evidence describes. Recorded deviations are re-harvested from the task the
  loop already read, which the second verification pass had been providing by
  accident.
- **Tool-regenerated files counted as product mutation.** A target repository
  without matching `.gitignore` rules carries its own bytecode and tool caches
  in the candidate, and the delivery gate reruns the configured commands, which
  rewrites them. That could invalidate an approval a human had already given,
  for a file nobody edited. Bytecode and the common tool caches are now excluded
  from the product fingerprint only; they stay in the diff and in
  `changed_files`, because the candidate really does contain them. `adore init`
  additionally flags a target repository that has no `.gitignore`, since that is
  the root cause and only the repository's own rules can separate generated
  files from new source the executor wrote.
- **Gitea reported a pipeline as `running` for a repository with no CI.** Gitea
  answers `state: "pending"` with `total_count: 0` when nothing has reported on
  the commit, so a repository without CI read as a pipeline forever in progress.
  The status count now decides before the state does.
- **A mistyped clone path during `adore init` was misdiagnosed.** git run with
  a missing working directory fails as "no such file" on POSIX and WinError 267
  on Windows, so the new push-access probe reported a missing git binary or a
  raw OS code. It now names the directory that does not exist.
- **An executor command template could carry a placeholder nothing fills.** The
  launcher renders the template with `str.format`, so an unsupported placeholder
  such as `{resume}`, or a shell `${HOME}`, raised `KeyError` at gate time once per
  attempt until the stage budget was spent, with nothing pointing at the cause.
  Configuration validation now rejects unsupported and malformed placeholders
  at setup.
- **`run --once` tracebacked where `run --loop` recovered.** After the poll loop
  was taught to survive an unexpected fault, a single pass still exited with a
  raw traceback for the same cause. That is the mode cron and Task Scheduler
  call, so it now reports the error and exits nonzero like every other CLI
  failure.
- **A missing lifecycle label failed the first run in silence.** The forge
  write that fails at claim time is the same one that would carry the
  explanation, so nothing appeared on the ticket. The reason is now logged to
  the console and `adore.log`, and `Getting_Started.md` lists the nine labels
  that must exist in the repository before the first run.

### Changed

- The executor launcher no longer carries session-continuation machinery. The
  orchestrator always launched with an empty session and never stored one back,
  so the `--session` append, Codex's `resume --last` rewrite, the dead-session
  self-heal relaunch and the per-executor `_extract_session_id` hooks could
  never run; `GateRun.session_id` and the `session` argument are gone with
  them. Every gate was, and remains, a fresh executor session with the durable
  AEGIS journal as the resume authority.
- `adore init` now probes host git push access with `git ls-remote` in the
  target clone. That credential is separate from the platform CLI login and was
  previously unverified until `_publish` reached the push, where a failure
  discarded an approval a human had already given.
- The AEGIS setup guidance pointed at `adore doctor`, a command the CLI does not
  implement; it now names `adore init <profile>`, which repeats the same probe.
- Documented that ADORE reads no forge pipeline, check-run or commit-status
  result, so a failing pipeline on a draft is a human decision point, and that
  `allowlist-proxy` egress needs Podman 4.0 or newer with netavark, since
  Podman 3.x with CNI cannot resolve the proxy alias on an internal network.

### Added

- The approval presentation now leads with the deviations the AEGIS task
  journal recorded: a count and the full text of every `DEVIATION <stage>`
  entry, harvested with the same marker rule AEGIS applies to its own delivery
  report and copied into the persisted validation evidence. Deviations inform
  the approver and never block; a run with none says so explicitly.
- A root `LICENSE.txt` carrying the PolyForm Noncommercial 1.0.0 text that
  every file header already references.
- `[container] selinux_relabel` makes ADORE usable on a host with SELinux
  enforcing, the default on Fedora, RHEL, CentOS Stream, Rocky and Alma.
  `docker/README.md` already named the requirement, but the four bind mounts
  were composed as bare `source:target` and no configuration could add a
  relabel suffix, so those hosts denied the container every read and each stage
  failed on permission denied. `shared` now appends `z` to the host bind mounts
  only - clone, worktree, run io directory, and the generated egress-proxy
  config, which becomes `ro,z` - while the named cache volumes stay untouched
  because the runtime already labels them. The default stays `off`, so Windows,
  WSL and Ubuntu profiles are unchanged. The private `Z` label is refused by
  both configuration validation and the `ContainerManager` constructor: it
  labels content with a per-container category, and the repository clone is
  shared by every run and by host git, so `Z` would bind the clone to whichever
  container mounted it first and break the next run.

### Removed

- `AegisClient.report()`, `AegisClient.evolution()` and
  `WorktreeManager.product_diff_fingerprint()`: publication no longer runs the
  delivery bookkeeping and close-out sessions they served, so the
  `PREMATURE_DONE`, `PUBLICATION_SETUP`, `DELIVERY_EXECUTOR_EXIT`,
  `CANDIDATE_MUTATION`, `DIRTY_DELIVERY`, `CLOSE_OUT_FAILED`,
  `CLOSE_OUT_NOT_DONE` and `CLOSE_OUT_PUSH_FAILED` failures are gone with them,
  and `deliver` is no longer a reset target or a stage-timeout key.
  `RunState.approved_product` is gone.

- Remove the Jobs Advanced filters (exact status, stage, observed executor, outcome text and update dates) and their `/api/v1/jobs-page` parameters; Jobs keeps search and the status group.

- Omit standalone CLI ticket checking mode from GUI settings while preserving its TOML/CLI behavior and web cadence controls.

## [0.13.0] - 2026-09-12

### Changed

- **ADORE's release number tracks the AEGIS line it was verified against**:
  this release jumps from 0.9.0 to 0.13.0, skipping 0.10.0, 0.11.0 and
  0.12.0, so the ADORE version names the newest AEGIS release the companion
  contract was re-proven on. The runtime still conducts the whole supported
  range (AEGIS major 0 at 0.5 or later); the number is a statement about
  verification, not a narrowing of compatibility.
- **ADORE conducts AEGIS 0.9.1 through 0.13.0 without a version-gate or
  parser change**, checked surface by surface against the AEGIS 0.13.0
  template. Re-verified unchanged: the `aegis <major>.<minor>.<patch>`
  version line (0.13.0 passes the major-0, floor-0.5 gate in
  `04_Software/adore/aegis.py`), JSON schema `1` on every payload, the
  `status` list and task documents (the new `interaction:` header key is an
  additive string the decoder already tolerates), the `check` document
  (`findings`/`summary`/`run`, `strict` only under `--strict`; an invalid
  `[interaction]` table arrives as an ordinary `config` finding), the
  single-path `task` creation output, the `report appended to `
  confirmation, and the `evolution` envelope, which changes only under the
  `--compact` flag ADORE never passes.
- One behavioral change closes the only supervision gap the new releases
  open: the executor stage prompt now declares every conducted task
  autopilot-to-deliver by explicit conductor instruction and has the
  executor record `interaction: autopilot` in the journal header. AEGIS
  0.13.0 makes checkpoint mode the default and stops before every stage
  transition, which ADORE would otherwise read as `NO_STAGE_PROGRESS` and
  fail after three attempts. The instruction is the per-task override AEGIS
  itself defines, so no target `aegis.toml` changes; frame keeps its
  path-selection sentence.
- What AEGIS 0.9.1 through 0.13.0 otherwise added falls outside ADORE's
  parsing boundary and is deliberately not modelled: the `trace` and
  `components` commands, `test --no-fallback` and `--dry-run`, the
  project-owned context scaffolds, the Routing-based component page
  template, the compact journal-ledger rules, and the optional host
  integrations for OpenCode, Pi, Codex, Qwen Code and Claude Code. Executors
  reach all of them through `AGENTS.md` like any other AEGIS feature, and
  ADORE's executors read `AGENTS.md` natively inside their container.
  Surfacing summaries, deviations and review verdicts at the approval gate
  remains open work, tracked in `.agentic/tasks/TASK-9aebe1f3.md`.
- Refreshed this repository's own `.agentic/` companion to AEGIS 0.13.0,
  preserving repository configuration and engineering history. The
  companion governs how ADORE is developed and does not ship in the runtime
  bundle.

### Removed

- `AegisClient.anchor()` and `AegisClient.test()`. No orchestrator path
  called them: the executor runs `anchor` and `test` itself during build and
  validate, and ADORE's own verification goes through `check --strict --run`.
  The client now carries only the operations the conductor issues, which is
  the surface re-verified on every AEGIS release.

## [0.9.0] - 2026-08-31

### Changed

- **ADORE's release number now tracks the AEGIS line it was verified
  against**: this release jumps from 0.7.0 directly to 0.9.0, deliberately
  skipping 0.8.0, so the ADORE version names the newest AEGIS release the
  companion contract was re-proven on. The runtime still conducts the whole
  supported range (AEGIS major 0 at 0.5 or later); the aligned number is a
  statement about verification, not a narrowing of compatibility.
- **ADORE conducts the AEGIS 0.8/0.9 releases without a version-gate or parser
  change**, and as with 0.7 the claim was checked surface by surface against
  the AEGIS 0.9.0 template rather than asserted. Re-verified unchanged: the
  `aegis <major>.<minor>.<patch>` version line (0.9.0 passes the major-0,
  floor-0.5 gate in `04_Software/adore/aegis.py`), JSON schema `1` on every
  payload, the `status` list and task documents (the new `parent:` header key
  is additive and the decoder tolerates extra string header keys), the `check`
  document (`findings`/`summary`/`run`, `strict` only under `--strict`; new
  check ids such as `review-state` flow through as ordinary findings), the
  single-path `task` creation output, the `report appended to ` confirmation,
  and the untouched `anchor`/`evolution` envelopes.
- One behavioral change closes the only supervision gap the new features open:
  the executor stage prompt now forbids creating child task journals
  (`task --parent`) in conducted runs. ADORE pins exactly one active task and
  reads only it, so executor work in a child journal would be invisible to
  stage supervision and end in a misleading `NO_STAGE_PROGRESS` failure;
  coordination is the conductor's job, not the executor's.
- What AEGIS 0.8.0 and 0.9.0 otherwise added falls outside ADORE's parsing
  boundary and is deliberately not modelled: the `summary` and `brief`
  commands are not called by the orchestrator (executors reach them through
  `AGENTS.md` like any other AEGIS command); the stage-report, rulings, and
  handoff journal sections are not decoded and do not appear in the status
  JSON; and `[review]` verdict policy belongs to the target repository, whose
  problems reach ADORE generically as check findings. Surfacing summaries,
  deviations, and review verdicts at the approval gate remains open work,
  tracked in `.agentic/tasks/TASK-9aebe1f3.md`.

## [0.7.0] - 2026-08-22

### Changed

- **ADORE conducts the whole AEGIS 0.7 line without a code change**, and that
  claim is now checked rather than asserted. Every contract surface the client
  depends on was re-verified against AEGIS 0.7.2: the `aegis <major>.<minor>.<patch>`
  version line, JSON schema `1` on every payload, the `status` list and task
  document (`header`, `stage`, `step_file`, `done`, `checklist`, `log`), the
  `check` document (`findings`/`summary`/`run`, and `strict` present only under
  `--strict`), and the `report appended to ` confirmation. All unchanged, so
  the version gate in `04_Software/adore/aegis.py` — major 0, floor 0.5 — needed
  no edit. This is the payoff of the 0.6.0 change that replaced the exact-minor
  pin with a major-plus-floor range.
- What AEGIS 0.7.1 and 0.7.2 did add falls outside ADORE's parsing boundary and
  is deliberately not modelled: the new `diagram` and `explain` commands are not
  called by the orchestrator (executors reach them through `AGENTS.md` like any
  other AEGIS command); the reworked `coverage_class` precedence changes which
  findings `check` emits, not the shape ADORE decodes; and the tightened
  `DEVIATION <stage>:` marker is read by AEGIS alone — `04_Software/` has no
  notion of deviations yet. Surfacing them at the approval gate remains open
  work, tracked in `.agentic/tasks/TASK-9aebe1f3.md`.
- Documentation now states the real AEGIS compatibility contract — major 0 at
  0.5 or later, JSON schema 1 — where it previously implied a hard 0.5.x pin
  (`04_Software/README.md`, `config.example.toml`, and the aegis-client
  knowledge page). No documentation names an AEGIS version, so a companion
  release no longer dates the prose.
- Refreshed this repository's own `.agentic/` companion to AEGIS 0.7.2, which
  also narrows AEGIS's scope to software development operations: version
  assignment and release-package construction — this release included — now
  follow the repository's own procedures rather than opening a task journal.
  The companion governs how ADORE is developed and does not ship in the runtime
  bundle.

## [0.6.0] - 2026-08-18

### Changed

- **ADORE no longer pins an AEGIS minor.** The old `SUPPORTED_SERIES = (0, 5)`
  demanded an exact minor, so every AEGIS release broke conduction until ADORE
  was edited in dozens of files. The gate is now a major plus a floor:
  `SUPPORTED_MAJOR = 0` and `MINIMUM_SERIES = (0, 5)`. Any AEGIS `0.y.z` at
  `0.5.0` or newer is conducted, so an AEGIS minor release needs no ADORE
  change at all.
- The floor is not cosmetic: `anchor` and `evolution` arrived in AEGIS 0.5.0
  and this client calls both, so a bare major check would accept a 0.4.x
  payload and then fail partway through a task. The floor turns that into an
  honest refusal at probe. A different major is still refused outright,
  because a major bump is the signal that the companion contract changed.
- `doctor` no longer keeps its own version pattern. It had a second, private
  regex that silently went stale whenever the client's range moved; it now
  derives the answer from the client's constants, so the setup probe and the
  orchestrator can never disagree about what is supported.
- Documentation, doctor guidance, the wizard report, and the executor stage
  prompt no longer name an AEGIS version at all. The supported range is
  declared once, in `adore/aegis.py`, and rendered from those constants where
  an operator needs to read it.
- **BREAKING: the ADORE run-state schema is renumbered from `4` to `1`,** so it
  reads alongside the AEGIS JSON schema instead of carrying the count forward
  from superseded ADORE lines. The number describes the shape of `state.json`
  only and is independent of any ADORE release. Existing schema-4 state is not
  migrated and is refused on load; delete the state root and start fresh. The
  diagnostics now render the number from the constant rather than repeating it
  in prose, so it cannot drift again.
- The superseded-implementation narrative is gone. Documentation, docstrings,
  operator guidance and tests no longer disclaim an earlier ADORE or AEGIS
  line, describe themselves as a "hard break", or promise not to migrate a
  contract nobody runs. The prose states what is supported; anything else is
  refused, and that is the whole rule.
- ADORE's own `.agentic/` payload is upgraded to AEGIS 0.6.0, so the repository
  is governed by the same series it conducts. That payload adds deviation
  notices: an agent states an anomaly in the conversation as a
  `DEVIATION <stage>:` line the moment it records one. ADORE reads the
  schema-1 JSON contract only and is unaffected by it - the notice adds no
  command, no schema field, and no journal change.

### Fixed

- AEGIS invocation timeouts now become retry-budgeted `AEGIS_TIMEOUT` stage
  failures, and clarification expiry uses the validated shared duration parser.
- Clarification resume, review revision, and approval invalidation now restart
  the active wall-clock phase without resetting cumulative budgets; approval
  invalidation also clears stale per-stage failures before re-conduction.
- Container-bound AEGIS calls now use a bounded, shell-quoted file exchange so
  spaced or shell-sensitive ticket text never crosses WSL-wrapped runtime argv,
  while pre-script failures preserve bounded runtime exit diagnostics.
- Executor timeout classification now follows the command runner's typed
  `timed_out` signal instead of guessing from stderr text.
- Human merges now count in aggregate, profile, and dashboard success metrics.
- Cleanup preserves live/unknown locks, operator mutations share the
  single-conductor lock, and `run --once` gives lock advice only for typed lock
  contention.
- Repository probing accepts AEGIS 0.5 adoption stages while active ADORE task
  decoding remains restricted to the seven conduction stages.
- Clarification handoffs are consumed once and removed after durable posting;
  closed source tickets cancel waiting/open-review runs without overriding an
  authoritative terminal MR/PR, while ticket text drift refreshes the persisted
  snapshot with a visible journal/resume note.
- Publication retry rechecks approval, adopts existing open branch MRs/PRs, and
  preserves close-out checkpoint/push recovery for already-done tasks.
- Review intent is consumed only after new-task creation, and terminal status
  replay no longer overwrites a cancelled, done, or failed lifecycle/outcome.
- Cleanup now protects failed-run worktrees, containers and evidence for retry,
  while sweeping exact-prefix orphan executor/proxy containers and egress
  networks with separate report fields even after allowlist mode changes.
- Ticket task-kind selection honors configured feature mappings before
  `workflow.default_kind`, and each budget check reads durable cost only once.
- CLI engine construction now prefers `.env` beside the resolved config,
  falls back to cwd, preserves process-environment precedence, and continues
  to inject only configured executor keys.

### Changed

- Metrics terminal classification now contains only runtime-emitted `done`,
  `failed`, and `cancelled`; the unused worktree commit-count API was removed.
- GitLab/GitHub wizard hosting/URL/visibility prompts were removed. Guidance now
  states that the platform CLI's active/default authenticated host controls
  corporate routing; Gitea retains explicit tea login selection.
- Operator guidance now states that conduction is serial, approval/review have
  no timers by design, failed resources require explicit cancel/delete to
  release, and the repository status describes the current ADORE/AEGIS 0.6
  companion-CLI contract.
- Container lifecycle documentation now states that parked containers are
  stopped and retained for resume or explicit cleanup boundaries.

## [0.5.0] - 2026-08-14

### Added

- Durable schema-4 run state for active and historical AEGIS task journals,
  stage-scoped failure history, validation evidence, candidate fingerprints,
  approval transitions, marker-owned incidents, and a required-notification
  outbox with idempotent ticket/MR replay and deleted-MR fallback.
- Configurable stage and transient recovery limits with defaults of three
  total failed attempts per stage and backoff `[5, 30, 120]`, plus the fresh
  delivery approval label protocol (`agent-approved`).
- Forge-agnostic MR/PR comment create/edit operations for GitHub, GitLab and
  Gitea, and product-diff/candidate fingerprint support in isolation.

### Changed

- The ADORE release identity is intentionally synchronized with its supported
  AEGIS line: ADORE `0.5.0` conducts AEGIS `0.5.x` only.
- **BREAKING: ADORE now supports only AEGIS 0.5.x JSON schema 1.** The grouped
  AEGIS 3.x client, run graph, waiver, schema-3 evidence and delegated
  stage-close behavior are removed. There is no compatibility or migration
  layer for unfinished ADORE 3.x state.
- One ticket now owns a task branch/worktree/container and one or more AEGIS
  `TASK-<id>` journals. Executors own journal stages; ADORE independently
  checks transitions, integrates the target, runs strict verification,
  checkpoints every successful stage locally, and owns all Git/forge writes.
- Publication requires a fresh post-presentation approval label bound to the
  exact candidate and target. Revisions create new AEGIS tasks on the same
  branch and require revalidation plus fresh approval. Publication remains
  draft-only and ADORE still never merges.

### Fixed

- Autonomous work can no longer remain silently stuck. Recoverable failures
  update a durable incident and the third failed attempt aborts; protocol,
  state, containment, policy and global-budget failures abort immediately.
  Notification failure itself stops work and remains queued for poll replay.

- Operator documentation now describes the AEGIS 0.5 hard-break contract,
  Gitea support, journal-stage ownership, fail-loud recovery, approval
  freshness, current defaults, and the released 0.5.0 identity consistently.

