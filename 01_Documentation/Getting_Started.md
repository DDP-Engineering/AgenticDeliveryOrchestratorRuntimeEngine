# Getting Started

For Azure Repos and Boards, follow [Azure DevOps Services](Azure_DevOps_Services.md)
for host `az` + `azure-devops` installation, private unattended authentication,
CLI/GUI enrollment and an exact repository-owned Area Path. Cloud Services only;
Server is not supported. The same polling and human approval workflow applies.

For the complete portable web application, extract the matching Windows ZIP
or Linux TAR.GZ from `07_Delivery/`. Start `Start-ADORE.cmd` (Windows) or
`./start-adore.sh` (Linux). The included Python starts the API and worker and
opens the browser when ready. No system Python, uv or Node.js setup is needed
to open either package. Choose the **offline** archive for included Node, Pi,
its web extension, fd and ripgrep. The smaller **online** archive needs host
Node.js 22.23.4+ in the 22.x line with npm, then `pi install` with Internet access
for native execution; it does not download Node automatically. Container images are delivered separately as loadable archives. Read its README for first sign-in, stop controls, data and
logs. Prepare Git/forge/executor/container tools when configuring projects.
Normal start and stop do not hash the installation. Use `Start-ADORE.cmd --verify`
or `./start-adore.sh --verify` separately for complete integrity/dependency
verification after extraction or when diagnosing damaged media.
On a Linux server for several people, install the offline package with `adore-server`;
see [Linux server](Administrator_Guide.md#linux-server).
The following sections describe source/CLI setup.

ADORE selects eligible GitHub, GitLab, Gitea or Azure DevOps Services tickets, conducts either the
repository's AEGIS workflow or a direct implementation inside a dedicated
worktree with container or native local execution, and opens draft or ready
MR/PRs after fresh human approval. It never merges.

## Prerequisites

- Python 3.11 or newer for ADORE;
- Git and a non-interactively pushable target clone;
- Docker or rootless Podman for container profiles; native scope controls for local profiles;
- authenticated `gh`, `glab`, `tea`, or Azure CLI with the azure-devops extension on the host;
- Pi, ADORE's only coding agent: built into the executor base image for container
  profiles, installed for the service account (check with `adore pi verify`) for local profiles;
- documented project build/test instructions and ignore rules for generated files;
- for AEGIS jobs, `.agentic/aegis.py` with a supported payload,
  schema 1 from `status --all --json` and valid configured AEGIS tests.

Automatic workflow detection selects Direct when AEGIS is absent, and refuses
an unusable installed payload. An explicit **Without AEGIS** choice or project
`workflow.mode = "direct"` skips AEGIS even when installed. Candidates of either workflow
get no repository tests from ADORE; a second model can review the published PR/MR when
[AI review](Configuration_Reference.md#ai-review) is on. Publication
follows the project's approval policy. Both web enrollment and CLI setup accept
Direct projects. Azure scope and authentication are described in
[Azure DevOps Services](Azure_DevOps_Services.md).

ADORE reads only its current stored formats. Unsupported data is refused with
explicit cleanup guidance; it is never converted or recreated automatically.
Every admitted job has a pinned execution plan, including jobs without preparation.

## Install and Configure

From `04_Software`:

```text
python -m pip install -e .
adore init my-project
adore --profile my-project config validate
```

The wizard creates non-secret configuration. Put only model-provider values in
the ADORE process environment or `.env` beside the generated profile
`config.toml` (cwd `.env` is the fallback); forge authentication belongs to the
host CLI and is not exposed to executor containers. For corporate GitLab or
GitHub, ensure `glab`/`gh` has the intended instance selected as its
active/default authenticated host. ADORE adds no separate host route.

Minimum project-specific settings:

```toml
[platform]
kind = "github" # or gitlab / gitea
repo = "owner/repository"

[worktree]
repo_path = "D:/source/runtime-project"

[container]
runtime = "docker"
image = "my-project-adore:latest"

[executor]
provider = "openai"   # Pi API-key provider, "chatgpt" or "custom" (an endpoint)
model = "your-model-id" # choose an available model for the provider
# The key goes in .env beside config.toml as OPENAI_API_KEY (never here),
# or in Settings -> Agent and model.

[workflow]
aegis_python = "python"

[recovery]
max_stage_failures = 3
max_transient_retries = 3
retry_backoff_seconds = [5, 30, 120]

[delivery]
target_branch = "main"
reviewers = ["human-reviewer"]
approval_label = "agent-approved"
draft = true
```

## Verify the Environment and Optional AEGIS

When using AEGIS or automatic detection and the target clone contains
`.agentic/aegis.py`, `adore init` reads that file without running it: its
literal `VERSION` must be AEGIS 0.16.0 or newer within major 0, the range the
client declares, and its `SCHEMA` must be `1`. A present malformed or
incompatible payload is reported as CHECK and refused in those modes. If you
trust the repository, you can also run the companion yourself:

```text
python .agentic/aegis.py --version
python .agentic/aegis.py status --all --json
```

Explicit Direct bypasses the payload and does not require this check.
Without that file, `adore init` and doctor report the information:
"No AEGIS found: tickets run in the direct workflow". ADORE does not install
the payload for you.

Build the executor image and verify the configured container runtime. For
rootless Podman, the typical setting is:

```toml
[container]
runtime = "podman"
run_args = ["--userns=keep-id"]
```

## Create the Labels First

GitHub and Gitea reject an unknown label name, so a missing label makes the
very first poll fail before it can post anything to the ticket; the reason is
printed to the console and `adore.log`. All of these must exist in the forge
repository before the first run. The web interface creates the missing ones when
you enroll a project (**Create the ADORE labels in the repository**, ticked by
default) or from Settings → Repository → **Create missing labels**; it never
changes existing labels. `adore init` does not create them, so after a CLI setup
create them in the forge or use that Settings button. Rename them here only if you
also change the matching configuration key:

| Label | Config key |
| --- | --- |
| `agent-ready` | `labels.lifecycle.ready` |
| `agent-working` | `labels.lifecycle.working` |
| `agent-clarify` | `labels.lifecycle.clarify` |
| `agent-answered` | `labels.lifecycle.answered` |
| `agent-mr` | `labels.lifecycle.review` |
| `agent-failed` | `labels.lifecycle.failed` |
| `agent-done` | `labels.lifecycle.done` |
| `agent-approved` | `delivery.approval_label` |
| `agent-revise` | `review.revise_label` |

All seven lifecycle labels are needed, not only the ones you expect to see: on
every status update ADORE removes the five it is not currently applying.

## Prepare a Ticket

An eligible ticket normally needs:

- `agent-ready`;
- one configured priority label such as `P1`, `P2`, or `P3`;
- acceptance criteria in the body when `readiness.require_acceptance_criteria` is enabled
  (off by default; a clear goal and acceptance criteria remain recommended);
- optionally `bug`, `fix`, or `change` for AEGIS task type.

Run selection without mutation:

```text
adore --profile my-project run --dry-run
```

Then conduct one poll:

```text
adore --profile my-project run --once
```

## Approval and Draft Publication

The agent owns repository tests. With AEGIS, ADORE observes the task journal;
without AEGIS, it records a completed implementation session and its summary.
A direct session must make product changes and leave no blocking questions.

Human approval is required by default. ADORE removes the old approval label,
presents the candidate and waits for a fresh `agent-approved` label bound to its
fingerprint and target commit. Candidate or target drift invalidates that binding.
Projects may disable `delivery.require_human_approval`; ADORE then checks candidate
and target freshness before publishing. Both policies keep tests with the agent.

ADORE opens the configured draft or ready MR/PR and enters `in-review` at `done`.
A human reviews and merges. Progress checkpoints may already be on the owned
branch when `delivery.publish_checkpoints` is enabled; they do not bypass the
publication policy.

## Failure and Recovery

A stage receives three failed attempts by default; the third stops. Questions
park without consuming that counter. Every problem is durable in local JSONL
and visible on the active ticket or MR/PR. A notification outage stops code
work and remains queued for later polling.

Inspect and explicitly retry after remediation:

```text
adore --profile my-project logs <run-id>
adore --profile my-project retry <run-id>
```

Retry is refused while a required notification remains pending.

## Native local execution

Choose server or container execution in setup. Server profiles require the
[managed Pi installation](Local_Execution.md) and Windows Jobs or delegated
Linux cgroup v2; AEGIS projects also require the configured native Python.
Prepare project tools and forge login for the service account on the ADORE machine.

See [Local execution](Local_Execution.md) for platform prerequisites, configuration,
authentication, process ownership and acceptance coverage.

## Start the web application from source

A checkout includes the committed frontend bundle. From `04_Software`, install
its web dependencies and run the API and supervisor in separate terminals with
the same absolute home path:

```text
uv sync --extra web --group dev
uv run --extra web adore-web --home <ADORE_HOME>
uv run --extra web adore-web-worker --home <ADORE_HOME>
```

Open the default `http://127.0.0.1:8765`. Only a fresh identity store gets the
initial admin/admin account; change its password in My account.
Do not add a standalone CLI loop over web-managed profiles. A server runs the package,
not a checkout: see [Linux server](Administrator_Guide.md#linux-server) and
[Web interface](Web_Interface.md).

For container projects, prepare the runtime and images externally; see
[Project executor images](Project_Executor_Images.md). For server execution,
follow [Local execution](Local_Execution.md). Optional per-job setup is described
in [Container preparation](Container_Preparation.md).
