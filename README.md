# ADORE - Agentic Delivery Orchestrator & Runtime Engine

**Flip the workflow with ADORE.** No more “many developers, one project”! Switch to “one developer, multiple projects.”

ADORE turns an opt-in GitHub, GitLab, Gitea or Azure DevOps Services ticket into an isolated,
governed merge or pull request. Pi works in a dedicated branch and
worktree using container or native local execution. A repository with AEGIS
runs stage by stage with agent-owned checks; a repository without
AEGIS runs a bounded direct implementation session and presents an explicitly
unverified candidate. By default both require fresh human approval; `delivery.require_human_approval`
can disable this gate while retaining candidate/target freshness. ADORE publishes
a draft or ready MR/PR according to `delivery.draft` and never merges.

[![Watch the ADORE product walkthrough (8:39, English captions)](09_Others/Promo/ADORE-Walkthrough-thumbnail.png)](09_Others/Promo/ADORE-Walkthrough.md)

Current release: **ADORE 0.23.0**.

## How it works

```text
eligible ticket
  -> ADORE run state (schema 1)
  -> isolated branch + worktree + container
  -> workflow selected from the worktree and recorded at claim:
       AEGIS present: task journal + fresh sessions per stage + agent-reported checks
       AEGIS absent: fresh direct implementation session + unverified evidence
  -> host-owned checkpoints + target integration
  -> candidate fingerprint + configured human approval policy
  -> push + draft MR/PR
  -> human review and merge
```

An AEGIS task runs `frame -> specify -> design -> build -> validate -> done`;
`specify` and `design` may be recorded as skipped when existing requirements
already cover the work.

A direct run uses `build -> validate -> done`. Pi implements the whole ticket
in one fresh bounded session per attempt, reads the project's own instructions
and reports its changes/checks in `ADORE_SUMMARY.md`. ADORE retains the summary,
removes that exchange file, excludes it and the questions file from checkpoints,
and presents the changed candidate with its agent-reported checks. Questions park either workflow; `agent-answered` resumes fresh
with the discussion. Summary-only work fails with `NO_CHANGES`.

Only payload absence selects direct. A present unsupported or broken AEGIS
payload is refused, not bypassed. A run keeps its recorded workflow on Retry,
clarification and review; later repository adoption affects new tickets only.
ADORE never installs or edits the target's AEGIS payload.

## What you get

- **Bounded, loud failure.** A stage gets a configurable number of attempts,
  three by default; the last one stops with durable JSONL evidence and a
  visible incident comment. Questions park the run without consuming attempts.
- **A configurable approval gate.** By default ADORE presents the agent-reported
  result and waits for a fresh `agent-approved` label bound to the exact candidate
  and target. Projects can disable this gate; drift always invalidates the binding.
- **The executor stays off the remote.** Pi runs in a container with no forge
  credentials and never commits, pushes, opens or merges. ADORE owns checkpoints,
  push and draft creation, and has no merge operation at all.
- **Truthful state.** One conductor per state root, a persisted notification
  outbox, typed failures instead of guesses, and retained evidence for
  explicit recovery.
- **One coding agent, four forges.** Pi as the executor, driven through its
  RPC mode; `gh`, `glab`, `tea` and `az` + `azure-devops` as the forge CLIs.
- **Optional web interface.** A local React/FastAPI dashboard adds project and
  job visibility, account/project permissions, reported usage, administrator
  costs, and a durable worker. See
  [Web_Interface.md](01_Documentation/Web_Interface.md) for the offline bundle
  and operating limits.

## Requirements

- Python 3.11 or newer and `uv` on the host; the runtime itself is
  standard-library only.
- Git with a target clone whose `origin` the run-as account can push to.
- Docker or rootless Podman, natively or as Docker Engine inside WSL2.
- An authenticated `gh`, `glab`, `tea`, or Azure CLI with its official
  `azure-devops` extension for the target forge. Azure cloud only; see
  [Azure DevOps Services](01_Documentation/Azure_DevOps_Services.md) for scope,
  unattended authentication, the complete configuration example and live acceptance.
- A target repository with documented build/test instructions and ignored
  generated artifacts. AEGIS is optional for CLI/configured projects. When
  `.agentic/aegis.py` is present, it must meet the supported version/schema
  contract declared in `04_Software/adore/aegis.py`.
- A model-provider key for the Pi model, kept in the environment or a
  gitignored `.env`.

## Quick start

For the packaged web application, extract the platform-specific archive from
`07_Delivery/`: `adore-<version>-<offline|online>-windows-x64.zip` or
`adore-<version>-<offline|online>-linux-x64.tar.gz`. Double-click `Start-ADORE.cmd` on Windows
or run `./start-adore.sh` on Linux. Python and the web dependencies are included;
the launcher starts both services and opens the ready interface. See the
package README for first sign-in, stopping, data and logs. Project tools and
credentials are configured separately through the interface. On a Linux server,
`adore-server` runs the offline package as services: see
[Linux server](01_Documentation/Administrator_Guide.md#linux-server).

For source/CLI operation:

From `04_Software`:

```bash
uv sync
adore init my-project
adore --profile my-project config validate
adore --profile my-project run --dry-run
adore --profile my-project run --once
```

`adore init` is a guided setup that probes the host tools and the target
repository's AEGIS payload when present and writes a validated profile. Without
it, setup reports: "No AEGIS found: tickets run in the direct workflow".
Web enrollment and CLI setup both accept repositories with or without AEGIS.
Label a small ticket
`agent-ready` with a priority such as `P2`, run one supervised poll, review the
presented evidence, add `agent-approved`, and poll again to see the draft MR/PR
open. Unattended command-line polling on Ubuntu (systemd) or Windows 11 (Task
Scheduler), without the web interface, is set up by the scripts in `02_Tools/setup/`.

## Documentation

| Read | For |
|---|---|
| [Documentation index](01_Documentation/README.md) | user, operator and engineering guides |
| [Getting started](01_Documentation/Getting_Started.md) | installation and first project |
| [Operations](01_Documentation/Operations_Guide.md) | system overview, workflows, approval, review and recovery |
| [Web interface](01_Documentation/Web_Interface.md) | current screens, scopes, job details and sessions |
| [CLI reference](01_Documentation/CLI_Reference.md) | commands and intervention flags |
| [Configuration reference](01_Documentation/Configuration_Reference.md) | settings, defaults and limits |
| [Security](01_Documentation/Security_And_Credentials.md) | credentials, account isolation and authority |

## Repository layout

| Path | Contents |
| --- | --- |
| `01_Documentation/` | current user, operator, administrator and engineering guides |
| `02_Tools/` | setup, installation, deployment, packaging and repository automation |
| `04_Software/` | runnable Python/frontend implementation and offline tests |
| `05_SoftwareDocu/` | one implementation contract per component |
| `07_Delivery/` | final user archives and optional SHA-256 files only |
| `.agentic/` | this repository's own AEGIS workflow, requirements and task journals |

## Development

```bash
cd 04_Software
uv sync
python -m pytest -q
python -m ruff check adore tests
```

The suite is fully offline. ADORE's own development follows the AEGIS
workflow installed in `.agentic/`; read `AGENTS.md` before contributing. A
release additionally passes `python 02_Tools/package/release_checks/check_release_consistency.py
--require-artifacts`. End-user Windows/Linux archives are built with
`python 02_Tools/package/create_delivery_package.py --runtime-mode offline` and
`--runtime-mode online`. Both include Python and application dependencies. Offline
adds Node, Pi, its web extension and search tools; online requires host Node/npm
and a later `pi install` with registry access for native execution.
`python 02_Tools/package/create_executor_image_archives.py --build` creates
a separate generic base-executor image archive for offline Docker/Podman import
on Linux or Docker/WSL on Windows. Project-specific and proxy images are prepared separately. `07_Delivery/` contains only final delivery archives and
their optional adjacent hashes; new media stays outside Git. Temporary build/verification work
is removed automatically and results are printed without saved reports.
Repository tools are grouped under `02_Tools/setup/`, `02_Tools/build/` and
`02_Tools/package/`. The public commands prepare development dependencies,
build production web assets, create delivery archives and verify those archives.
See the [tools guide](02_Tools/README.md). Release/license helpers are called
automatically. Setup/deployment scripts do not require automated tests.

## Versioning and AEGIS compatibility

AEGIS is a separate project with its own repository. ADORE consumes its companion
CLI; supported version and schema policy is declared once in
`04_Software/adore/aegis.py`. The AEGIS 0.16 contract is covered by
captured offline regression evidence; see [AEGIS compatibility](01_Documentation/Operations_Guide.md#workflows).
ADORE keeps its own Semantic Versioning and preserves saved job progress across
compatible companion updates. Run state remains schema 1.

## License

PolyForm Noncommercial License 1.0.0. Commercial use requires a separate
commercial license from DDP Engineering.

## Native local executor

Explicit local profiles run an installed, signed-in Pi under the ADORE machine
and service account with dedicated worktrees and verified Windows Job/Linux cgroup
process ownership. Project tools remain user-owned. See [Local execution](01_Documentation/Local_Execution.md).
