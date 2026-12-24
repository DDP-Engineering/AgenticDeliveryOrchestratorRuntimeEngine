# Project settings

A project's Settings tab lists the working rules ADORE applies to it: which tickets it picks up, its limits, how it publishes and which agent it uses. Administrators edit several settings and save them together; developers read them.

All settings here belong to the selected project. Creation, Settings, imports and CLI share the same limits and defaults: 40 launches, 8 active hours, 500 changed files and 50 minutes per attempt. The attempt range is 60–14400 seconds, capped at 3000 for ChatGPT. The reported-cost cap defaults to 0 (disabled); other job budgets cannot be disabled with 0. Stage overrides take precedence. Running attempts keep their timeout; current project budgets apply before the next attempt without resetting consumption. Clarification defaults to 10 rounds and 7 days. Local execution uses the actual server account; there is no account selector or configurable parked-container TTL.

## Azure repository and ticket scope {#azure-settings}

Azure DevOps Services adds **Organization URL**, **Azure project**, **Work Item Area Path**, **Allowed Work Item types** and **Terminal Work Item states** in Repository. Use exact native process names, one per line. Reserve a distinct exact child area for the repository. Native priority does not replace priority tags. Reviewers are Azure identity GUIDs. PR revision uses PR labels; pickup and approval use Work Item tags. Administrators preview and apply scoped changes using the same pause and idle-job rules; developers cannot edit. Executor Configuration stays separate. Unreadable CI remains unknown, never a successful pipeline.

## Where to find Settings {#where}

Open [Projects](/projects), choose a project and select the **Settings** tab. The tabs are Summary, Settings, Jobs, Tickets, Statistics, History and, for administrators, Access.

Saved settings refresh every 15 seconds while the browser tab is visible. Updates pause while you have unsaved settings or while a save or discard is in progress. The refresh also pauses while you enter a price or API key, or complete ChatGPT sign-in.

Administrators can edit. Developers with access to the project see **Read-only settings**, without Edit buttons and without secrets or financial settings. Each project owns monitoring, runtime, model, limits and policies. Accounts, audit, shared ChatGPT sign-in and service administration stay server-wide.

## Setting groups {#groups}

Every group is closed when you open Settings, and the number beside its name counts its rows.

| Group | What it controls |
|---|---|
| Repository | Forge and repository, Gitea login, **Target branch** (base of new jobs and destination of PR/MRs), the job branch name template with an optional naming rule and a live example, and the agent's display name, resource name and commit author email. |
| Tickets | **Ready for pickup label**, **Exclude from pickup label**, the folded **Status labels**, how often ADORE checks the forge, whether tickets need acceptance criteria or a priority label, and the default task type. See [Tickets for automatic pickup](/help/tickets#labels). |
| Implementation | Per-job limits: **Active job limit**, **Maximum executor launches per job**, **Active work time limit (seconds)**, **Job cost cap (USD)**, **Maximum changed files per job** and **Stage attempt time limit (seconds)**. It also holds **Clarifications**, **Recovery after errors** with **Failure diagnosis**, **Advanced stage time limits** and **Publish progress commits**. |
| PR/MR and review | **Request review from**, **PR/MR state at publication** (Draft or Ready for review), **Require human approval before PR/MR** and the approval label, **Verification before PR** for Direct jobs, **Remove branch after human merge**, revision rounds and **Action when PR/MR CI checks fail** (Automatic repair, Notify only or Ignore). |
| Statistics | **Record completed job measurements** and **Record agent-reported tokens**. **Statistics database file** is shown for information only. |
| Agent and model | Provider, model, authentication and **Test AI connection** [Executors and models](/help/executors). |
| Technical details | Read-only installation values such as the job state folder, the local repository path and the job working folders. They are changed in the project's `config.toml` on the server, and changing a path does not move existing data. |

## Values and help {#values}

Each row has a label, a description that is always visible, an **Active value** and an **ADORE default**. The description says what the setting controls, its unit or allowed values, and what changing it does, or that it is reserved and unused. There is no separate Help button.

A **Default** badge means the project's `config.toml` does not set the value, so ADORE's default applies. Editing it writes a value for this project only. A row marked **Not editable here** is changed in `config.toml` on the server. A row marked **Apply only with pickup paused and no active jobs** needs the extra condition described below.

Choose **Installed on the server** to use ADORE-managed Pi under the current OS account. The optional **Project tools PATH** selects the tool directories. See [Install Pi on the server](/help/executors#installed-executors).

## Editing {#editing}

The **Save** and **Discard changes** bar appears only for unsaved or recovered changes, while saving, or when an error needs recovery. It disappears after a successful save or discard. Opening an editor without changing its value does not show the bar.

1. Choose **Edit** beside each value you want to change. You can edit several settings across groups.
2. Use the single **Save** button above the groups. It is enabled only when values change and all open edits are valid.
3. For important changes, **Confirm important changes** shows the project, changed values and effects. Choose **Save changes**, or **Keep editing** to return without saving.

Rules that apply:

- **Discard changes** clears all unsaved edits. Cancelling the confirmation keeps them without creating a saved candidate.
- Saving is bound to the configuration you edited. A stale revision stops saving and retains your inputs. Discard your changes to reload the saved settings before editing again. Concurrent administrators get a conflict.
- The server checks the complete configuration and saves all edits together. A budget-only reviewed save also allows jobs waiting for clarification, with no active conductor or unfinished operation. Other settings require finished jobs. A failed save retains your inputs and any prepared candidate for retry.
- Identity and runtime changes also need monitoring paused. Choose **Pause monitoring** on Summary and let active work finish; pausing does not interrupt a running job.
- Budget limits apply before the next attempt or resume, preserving consumed work and progress. See [Job budgets](#budgets).

Unsaved editable values stay in this browser tab for the same account and project through navigation and reload. **Discard changes** removes them; signing out clears retained drafts. Credentials stay in their separate editors. If browser storage is unavailable, keep the page open or discard the draft. A server revision change blocks Save until you discard and reload.

Settings saves and checks run separately from jobs and long tool preparation. Wait for the confirmed result before treating a change as saved. Pause/Resume monitoring and cancellation signalling do not need a free job slot. An incompatible change remains prepared for this project with an explicit conflict; running jobs and other projects keep their settings.

## Original TOML {#toml}

Beside Project settings, administrators have **Preview raw configuration** and **Export raw configuration**. Preview shows the exact saved TOML in a closable dialog. Pending changes, separate environment files, external credentials and running job data are excluded. A standalone TOML can contain inline values, so handle it as a secret; complete build export refuses inline credentials.

Choose **Export raw configuration**, select the destination and save. Container projects export one ZIP containing the saved configuration and the complete image definition. Native projects save `config.toml`. There is no export setup dialog. When the browser has no destination picker, its normal download preferences apply. Select the exported ZIP directly in Projects → Import raw configuration to import the configuration and recipes together, with automatic validation.

Administrators manage sources separately under **Technical details → Image definition**. Select a Dockerfile or ZIP in **Definition file**; it is checked automatically. **Save recipe** retains it and **Change definition** replaces it. Missing local bases are added here too. ADORE's standard executor base is included automatically.

Definitions are retained by image and shared by projects using that image. Saving a recipe does not rebuild an image, change settings or restart jobs. The ZIP includes all declared local-base sources and a Compose file for building on another server. Image binaries and packages installed later by an agent are excluded. Registry access and package sources must be available there.

If a recipe is corrupt, the dialog names what to delete on the server to start fresh. Resetting the recipe catalog removes saved image definitions for all projects; configurations, credentials and jobs stay unchanged. ADORE never deletes this data automatically.

## Container environment administration {#system-packages}

Administrators enable **Allow agent environment administration** in **Settings → Agent and model**. It is off by default and container-only. Pi may use `sudo -n` to install dependencies and configure the environment, including tool permissions; ordinary project files remain owned by the normal user. Network access stays separate. Start a fresh job after changing this permission. Installed dependencies remain in that container, not in the base image.

New enabled containers use a common seccomp policy that permits nested application sandboxes and 512 MiB of shared memory unless configured otherwise. On AppArmor hosts, the administrator must first install the bundled adore-executor policy on the runtime host. No application sandbox is disabled. Windows-native checks require Windows. Administrative access includes mounted project files; it does not grant host administration.

## Job budgets {#budgets}

Job details shows **Executor launches** (for example 9 / 20) and **Active work (seconds)** beside the current project limits, independently of token statistics. At 90% it warns that a limit is near; at the limit it asks you to raise it before resuming. The default launch limit is 20 in both enrollment and `adore init`.

Administrators can follow **Adjust budgets in project Settings**, open **Implementation**, edit only budgets, choose **Save** and confirm the exact values. A reviewed budget-only save is allowed while jobs wait for clarification, with no running conductor or unfinished operation. Other settings keep their usual idle and pause checks; developers have read-only settings.

Budgets are reread before each attempt, including resume and retry. A running attempt keeps its timeout. Active work is cumulative across retries, clarification answers and revisions; waiting time is excluded. Raising a limit preserves consumed work, the task and saved progress. A failed exhausted job still needs **Retry** after adjustment. Invalid or missing configuration stops further attempts until corrected.

If current limits cannot be read, the detail keeps saved consumption, evidence and recovery controls visible. Limits show — with an explicit unavailable notice; no default is guessed. Correct the project configuration before running again.


**Implementation** (`build`) uses `workflow.stage_timeout_overrides` or the general `budgets.per_gate_timeout_seconds`. For AEGIS, **Validation** (`validate`) bounds the agent session too. ADORE does not run additional tests; the agent selects local and CI checks according to the repository instructions.


## Project capacity {#project-capacity}

**Active job limit** in Implementation is the project’s single parallel-job limit (`polling.max_concurrent_runs`), default **1**. Monitoring, execution backend, Docker/Podman/WSL runtime, image, preparation, agent, model, budgets and policies belong to this project. A busy project never prevents another project from saving its settings.

A staged lower limit already stops new starts and resumptions until occupancy falls below it; already-running jobs continue; queued reservations wait for a current execution place. It never raises the active limit. Safe application still waits for unfinished work; the saved value and staged candidate remain visible until Save or Discard changes.

Connection drafts are retained only when valid. Correct an invalid endpoint or keep it in memory; credentials never enter retained drafts.

## Choose the workflow {#workflow-choice}

**Default workflow** in **Implementation** sets `workflow.mode`: `auto` detects AEGIS and refuses an unusable installed payload; `direct` skips AEGIS for new jobs. Manual Start and Restart override this per job. `workflow.default_kind` only selects the AEGIS task type.
