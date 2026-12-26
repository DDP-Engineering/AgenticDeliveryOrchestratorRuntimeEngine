# Configuration Reference

`labels.selection.type_epic` names a nonempty label (default `epic`). Tickets bearing it are excluded from automatic pickup and manual Start.

`target_branch` is shown as **Target branch** (Romanian: **Ramura de integrare**). New jobs start from `origin/<target_branch>` and their PR/MR targets that branch. Enter an existing remote branch’s short name, such as `main`, `master` or `develop`, without `origin/`. A human performs the merge; changing this setting does not retarget existing PRs/MRs.

This reference describes the ADORE configuration. The canonical
annotated example is [config.example.toml](../04_Software/config.example.toml).
Unknown top-level sections fail validation. Every section and subtable,
including `labels.*`, `executor` and `container.egress`, refuses a key
this build does not read with `[section] unknown key 'x': remove it from
config.toml`. A missing key takes its documented default. Run `adore config
validate` after an edit. Secrets do not belong in TOML.

## Agent, Platform and State

| Key | Meaning | Default |
| --- | --- | --- |
| `agent.name` | Visible comment identity. | `ADORE` |
| `agent.slug` | Branch/container/state marker prefix. | derived |
| `agent.email` | Author for ADORE-owned local checkpoint commits. | derived |
| `platform.kind` | `github`, `gitlab`, `gitea`, or `azure_devops` (Services only). | `gitlab` |
| `platform.repo` | Forge repository identity. | required |
| `platform.login` | Named `tea` login; Gitea only. | empty |
| `platform.organization` | Azure canonical `https://dev.azure.com/ORG`; mandatory for Azure. | empty |
| `platform.project` | Exact Azure project name; mandatory for Azure. | empty |
| `platform.area_path` | Exact repository-owned child Area Path; mandatory for Azure, excludes subareas. | empty |
| `platform.work_item_types` | Azure allowed native process types, editable as a full list. | Bug, Task, Issue, User Story, Product Backlog Item, Requirement |
| `platform.closed_states` | Azure native terminal states, editable as a full list. | Closed, Done, Removed |
| `state.store_root` | Durable local run-state root; visible read-only in web Settings. | `.<slug>` |

Every run-state change is mirrored on the ticket by one status comment, edited
in place, and the lifecycle labels; there is no setting for it.

ADORE's run-state schema is `1`, numbered alongside the AEGIS JSON schema it
is conducted with and independent of any ADORE release number. Any other
value is rejected with an actionable message and never reinterpreted or
migrated. A `state.json` with unknown or missing keys, or a stage outside
`frame`, `specify`, `design`, `build`, `validate`, `done` and `publishing`, is
refused the same way, and the message names the run directory to delete.

For Azure, `platform.repo` is the repository name, not a URL or `owner/repo`.
Organization/project/area are Azure-only and must be empty for other providers.
Azure native Priority does not replace the configured priority tags; native type
and terminal-state names must match your process. PR revision labels are separate
from Work Item tags. Reviewers use Azure identity GUIDs. See
[Azure DevOps Services](Azure_DevOps_Services.md) and the complete
[Azure example](../04_Software/config.azure-devops.example.toml).

## Branch naming

Repository settings provides **Job branch name template** and **Optional branch name rule**. Administrators edit one field at a time, prepare the validated candidate, review active/proposed values, stop project pickup and apply while no jobs are active. Existing jobs retain their configuration. Developers see the same effective settings and example without edit actions. Worktree paths and runtime setup remain externally managed.

The template generates a name; the optional Python regular expression checks it. For example `feature/{slug}-{iid}` produces `feature/adore-1`, compatible with `^feature/.*$`. Empty rule means no extra naming rule. The repository convention is entered explicitly; ADORE does not fetch it automatically.

The server preview uses the effective agent slug, ticket number `1` and run identifier `sample-run-1`. It refreshes while editing and when reviewing a branch candidate, shows the generated name and rule result, and writes neither configuration nor Git branches. This is one example, not a guarantee for every future identifier. Missing/unsupported variables, invalid Git names or Python regex, mismatch and unavailable/slow checking block preparation; refresh after a stale revision. Allowed fields are `{slug}`, `{iid}` and `{run_id}` without format modifiers; include `{iid}` or `{run_id}`. Template and rule are bounded to 512 characters each; generated examples to 255 characters; regex matching to one second.

The `[worktree]` keys behind these settings:

| Key | Default | Meaning |
|---|---|---|
| `repo_path` | none, required | Local clone that job worktrees are created from |
| `root` | `worktrees` | Directory that holds one worktree per job |
| `branch_template` | `{slug}/{run_id}` | Job branch name template |
| `branch_rule` | empty | Optional Python regular expression the generated name must match |

## Polling and Readiness

| Key | Meaning | Default |
| --- | --- | --- |
| `polling.mode` | Standalone CLI startup: `once` or `loop`, configured in TOML; explicit `--once`/`--loop` override it. Web schedules its own rounds; GUI controls show cadence settings. | `loop` |
| `poll_interval_seconds` | Base wait after each completed CLI loop/web round. | `60` |
| `poll_jitter_seconds` | Add 0..maximum random seconds after backoff, CLI loop/web. | `5` |
| `poll_backoff` | Double failed-round waits up to 8x, reset on success; CLI loop/web. | `true` |
| `max_concurrent_runs` | Maximum admitted execution places per project, including manual Start, Retry/Restart and resumed work. Queued web commands use no executor; a durably admitted job reserves a place until dispatch. Settled clarification, approval and review waits release capacity. Initialization, handoff-pending and active cleanup keep their reservation. Lowering the limit preserves existing executions. | `1` |
| `quiet_hours` | Server-local `HH:MM-HH:MM` automatic polling pause windows, CLI loop/web. | `[]` |
| `readiness.require_acceptance_criteria` | Optional text gate: `acceptance criteria` or an unchecked `- [ ]` item. | `false` |
| `readiness.require_priority_label` | Require a configured priority. | `true` |


The web supervisor starts independent project workers and up to the current
project limit of run conductors. A and B at `1` can each execute one job at the
same time; A at `2` can execute two while a third request waits. A standalone
`poll_once` call remains synchronous. Increasing the limit enables more web run
processes; it does not parallelize stages inside a job. After a staged reduction,
started executors continue and initial reservations wait for the current limit.

Acceptance checking defaults to false; priority checking stays true. Explicit values override these defaults. Maximum additional revision rounds defaults to five (minimum one), excluding initial implementation and sharing the budget between human requests, automatic pipeline repairs and corrections after an AI review. After exhaustion ADORE starts no revision by itself and the job stays in review; a revision label gets one comment and is removed, so that it can be added again after the limit was raised.

## Labels

Lifecycle defaults are `agent-ready`, `agent-working`, `agent-clarify`,
`agent-answered`, `agent-mr`, `agent-failed`, and `agent-done`. Selection
defaults include priorities `P1/P2/P3` and type labels. Control defaults are
`agent-hold` and `no-agent`. The review trigger defaults to `agent-revise`.

The delivery approval label is configured separately and must not collide with
lifecycle or control labels.

`labels.control.exclude` names the **Exclude from pickup label** (default `no-agent`). ADORE skips a ticket while that label is present, including tickets carrying the ready label. Removing it permits pickup if all other eligibility conditions hold. Adding it does not stop an already-started job. Apply the configured label on the GitHub, GitLab or Gitea ticket, or the
corresponding tag on an in-scope Azure DevOps Work Item.

The GUI exposes `labels.lifecycle.ready` directly in Tickets as **Ready for pickup label**. `answered` is **Clarification answered label** and needs a new reply comment as well as the label. `answered`, `clarify`, `done`, `failed`, `review` and `working` are in the initially closed **Status labels** group; ADORE manages their ticket state presentation. `working` includes waiting for publication approval, `review` covers a published draft or ready PR/MR, and `done` follows a human merge. Manual status-label changes do not transition the saved job; retry is a separate action. There is no `[labels.executor]` table: a ticket cannot choose the coding agent, and the key is refused with `[labels] unknown key 'executor': remove it from config.toml`.

## Executor and Container

Pi is ADORE's only coding agent. The `[executor]` table holds:

| Key | Meaning | Default |
| --- | --- | --- |
| `executor.provider` | A Pi API-key provider id (for example `openai`, `anthropic`, `google`, `openrouter`, `mistral`; Settings → Agent and model lists them all), `chatgpt` (the server's ChatGPT Plus/Pro sign-in, made in the web interface; container or native Windows/Linux execution, stage time limits at most 3000 seconds) or `custom` (an OpenAI-compatible endpoint). | required |
| `executor.model` | Model ID within the provider, for example `gpt-6.1-terra`; Pi's list or any ID the provider accepts. | required |
| `executor.endpoint.base_url` | Only with `custom`: the endpoint address as seen from the container. | required with `custom` |
| `executor.endpoint.api` | Only with `custom`: `openai-completions`, `openai-responses`, `anthropic-messages` or `google-generative-ai`. | `openai-completions` |
| `executor.internet` | **Internet access for the agent**: `false` limits a container run to the model provider's hosts; `true` opens its network and loads Pi's web tools. | `false` |
| `executor.web.search` | Web search while `internet = true`: `exa` (no key), `brave`, `tavily` or `none`. | `exa` |
| `executor.questions_file` | Clarification questions file the agent writes in the worktree. | `<SLUG>_QUESTIONS.md` |
| `executor.env_keys` | Additional secret variables passed to Pi besides the provider's key variable. | `[]` |

```toml
[executor]
provider = "openai"
model = "gpt-6.1-terra"
```

An OpenAI-compatible endpoint (LM Studio, Ollama, vLLM):

```toml
[executor]
provider = "custom"
model = "qwen/qwen3.5-9b"

[executor.endpoint]
base_url = "http://192.168.1.20:1234/v1"
api = "openai-completions"
```

The provider list and each provider's models come from the Pi version ADORE
pins (Pi 1.11.0), generated offline into `adore/pi_catalog.json` by
`02_Tools/build/generate_pi_model_catalog.py`; a model ID outside the list is accepted.
`provider` is refused when missing or unknown, `model` when missing or not one
ID (no spaces, quotes or control characters, at most 200 characters).
`[executor.endpoint]` is required for `custom` and refused for any other
provider; its `base_url` must be `http` or `https` with a host and no user
name, password, query or fragment. Use the address as seen by Pi. An inline key such as
`[executor] api_key` or `[executor.endpoint] key` is refused as an unknown key.

New OpenAI and ChatGPT projects default to `gpt-6.2-sol` with `high` reasoning.
Existing projects keep their configured selections.

The provider's API key is a credential, never a value in `config.toml`: save it
in Settings → Agent and model or put it in the profile `.env` under the
variable Pi reads for the provider (`OPENAI_API_KEY` for `openai`,
`ANTHROPIC_API_KEY` for `anthropic`, `GEMINI_API_KEY` for `google`, and so on;
`ADORE_ENDPOINT_API_KEY`, optional, for `custom`). Pi receives it only as that
variable. For `custom` ADORE writes Pi's `models.json` into the ADORE-owned
agent directory before every stage: one provider `adore-endpoint` with the
base URL, API type and model, and `apiKey` set to `$ADORE_ENDPOINT_API_KEY`
when that key is set or to the placeholder `adore-no-key` when it is not.
`base_url` is the address as seen from the container: `localhost` is the
container itself, and `host.docker.internal` reaches the host only on Docker
Desktop; with Docker Engine on Linux or in WSL use the host's network address
(for a server on Windows reached from Docker in WSL, the WSL default gateway).
With internet access off the run reaches the endpoint through the per-run
proxy, which admits the `base_url` host (a name or an IP address).

`executor.internet` decides a container run's network. With `false` (the
default) every stage container and the **Test AI connection** container sit
behind a per-run Squid proxy that admits only the provider's hosts
plus `[container.egress] allowlist`. ADORE derives the provider's hosts: for an
API-key provider the hosts of Pi's own base URLs for it in
`adore/pi_catalog.json` (for example `api.openai.com` for `openai`,
`api.anthropic.com` for `anthropic`), for `chatgpt` the `openai` hosts, and for
`custom` the endpoint's host. Pi's web tools are not loaded and its system
prompt says that only the model provider is reachable and web search, page
reading and downloads are unavailable. With `true` the container network is
open; unless `executor.web.search` is `none`, Pi loads its web search and page
reading tools (pi-web-access) with the chosen search provider, and downloads
use bash (`curl`, `npm`, `pip`). `brave` and `tavily` need `BRAVE_API_KEY` or
`TAVILY_API_KEY`, saved like the provider key; Exa needs no key. A malicious web
page could try to make the agent send its API key or ChatGPT token out: with
internet on prefer limited, short-lived keys. A local (server-installed) run is
not restricted by this switch. Package installs (`pip install`, `npm install`)
in an internet-off run fail unless their hosts are in `[container.egress]
allowlist`.

Pi uses one fixed RPC command on container and managed native backends. There
is no configurable command template or execution mode. Unknown executor keys
are refused with the field to remove from config.toml.

`executor.env_keys` lists additional secret variables copied into a container; the provider's key variable is always added. Forge credential
names are rejected in any letter case; the full list is in
[Security and credentials](Security_And_Credentials.md).

`container.runtime` is Docker/Podman or a WSL-wrapped equivalent. Standard WSL prefixes use direct argument execution internally; custom wrappers place `--` or `--exec` before the container command.
`container.image`, cache volumes, `run_args`, `runtime_env`,
`required_tool_checks`, `selinux_relabel`, `executor.internet` and
`[container.egress]` configure isolation. Unit tests remain offline. ADORE
never places forge credentials in the executor environment.

`container.build_definition` optionally registers a reviewed Docker build
manifest as `relative/path.json@full-commit` for the configured image.
Its default is empty. This setting supplies the raw configuration ZIP export
when no managed recipe is attached, and has no effect on executor launch.
Administrators normally retain definitions in **Settings → Export raw
configuration**, using a Dockerfile or source ZIP; no Git reference is typed.
Managed recipes are shared by exact image tag and kept outside project config,
pending changes and jobs. The standard ADORE base is bundled automatically.
See [Project executor images](Project_Executor_Images.md).

`[container.egress]` holds the per-run proxy of an internet-off run:

| Key | Meaning | Default |
| --- | --- | --- |
| `allowlist` | Extra hosts an internet-off run may reach besides the model provider: exact names or `*.` wildcards. Refused for a local project unless empty. | `[]` |
| `no_proxy` | Hosts proxy-aware tools reach without the proxy. | `["localhost", "127.0.0.1", "::1"]` |
| `proxy_image` | Squid image of the proxy, built by ADORE when a project is created or imported (from `docker/Dockerfile.egress-proxy`, packaged in `adore/container_assets/`); never pulled. | `adore-egress-proxy:1.0.0` |
| `proxy_port` | Proxy port. | `3128` |
| `network_prefix` | Prefix of each run's internal network. | `adore-egress` |

There is no egress mode: `[container.egress] mode` is refused with
`[container.egress] unknown key 'mode': remove it from config.toml; [executor]
internet decides the agent's network access`. The proxy container receives the
`--add-host` options of `container.run_args`, so a host alias such as
`host.docker.internal:host-gateway` resolves in the proxy too.

An internet-off project requires Podman 4.0 or newer with the netavark backend,
because the executor resolves the proxy by DNS alias on an internal network.
Podman 3.x with CNI cannot serve that alias. Docker is unconstrained, as is a
project with internet on.

`container.selinux_relabel` is `off` or `shared` and defaults to `off`. Set it
to `shared` on a host with SELinux enforcing, which is the default on Fedora,
RHEL, CentOS Stream, Rocky, and Alma. It appends `z` to ADORE's host bind
mounts, namely the clone, the worktree, the run io directory, and the generated
egress-proxy config, so the container may read them; without it every stage
fails on permission denied. Named cache volumes are not relabeled because the
runtime already labels them. The private `Z` label is rejected: it labels
content per container, and the clone is shared by every run and by host git, so
`Z` would bind the clone to one container and break the next run.

Each job uses one persistent Pi implementation conversation, resumed by bounded
RPC processes at stage/attempt boundaries without an additional setting. Parked containers are stopped and retained for resume
or explicit cleanup. There is no configurable parked-container TTL.

For CLI engine commands, `.env` beside the resolved `config.toml` is loaded
first; if absent, cwd `.env` is used. The real process environment has highest
precedence, and only the provider's key variable, the web search key (internet on with `brave` or `tavily`) and the names in `executor.env_keys` reach the executor container.

## Workflow

```toml
[workflow]
mode = "auto"
default_kind = "feature"
kind_labels = { bug = "fix", fix = "fix", change = "change" }
aegis_python = "python"
stage_timeout_overrides = { build = 5400, validate = 3600 }
```

- `mode` accepts `auto` (default) or `direct` for new jobs. `auto` detects
  AEGIS, refuses a present unusable payload, and uses Direct when absent.
  `direct` skips AEGIS even when installed. Manual Start and Restart carry an
  explicit `aegis` or `direct` override. Retry and continuation use the saved workflow.
- `default_kind` and mapping values accept `feature`, `fix`, or `change`.
- Bug/fix labels win over change, configured feature labels follow, and
  `default_kind` is used only when no configured label matches.
- `aegis_python` is the one-token executable used with `.agentic/aegis.py`.
- timeout override keys are `frame`, `specify`, `design`, `build`, or
  `validate`; any other key, `deliver` included, fails validation as not an AEGIS stage. Each positive override bounds one executor attempt, replacing the general stage-attempt limit. In the GUI, all five stages offer General or Custom seconds; General removes that stage’s entry.

ADORE does not execute a separately configured repository verification command.
The agent selects and reports checks from the repository instructions. A second model
can do an [AI review of each published version](#ai-review) by reading it. AEGIS
completion comes from its task journal; Direct retains the implementation summary.
Direct implementation uses the build timeout override or the general attempt limit.

## Recovery

```toml
[recovery]
max_stage_failures = 3
max_transient_retries = 3
retry_backoff_seconds = [5, 30, 120]
```

`max_stage_failures` is the number of total failed attempts for the current
stage. With the default, attempts 1 and 2 may remediate; attempt 3 stops and
there is no fourth launch. A check invocation counts once even when it reports
many findings. The counter resets after a successful legal stage transition.

`max_transient_retries` independently bounds container, fetch, and forge
transport retries. Those attempts do not consume the stage counter. The first attempt counts toward this limit. Backoff delays run in order before each retry and repeat the final value when exhausted; the same schedule paces forge notification replay. With three attempts, the first two delays are used.

## Failure diagnosis

```toml
[diagnosis]
enabled = false
model = ""
thinking = ""
timeout_seconds = 180
```

A model can explain why a job failed. The answer is a suggestion that can be wrong; ADORE never
performs one of its steps. The provider receives the job evidence listed in the
[CLI reference](CLI_Reference.md#diagnose-a-failed-run) and may charge for the session.

While `enabled` is `true`, the project's web worker starts one diagnosis after each new failure, as
soon as the failure comment is posted. It uses no job slot, and one runs at a time per project. The
result is on the [job page](Web_Interface.md#job-details). No diagnosis starts by itself for:

- a failure recorded while `enabled` was `false`;
- a cancelled job, or a job that failed before it claimed its ticket;
- `MR_CLOSED`, `MR_DELETED`, `TICKET_CLOSED` and `TICKET_DELETED`;
- a job that failed because the provider refused the sign-in, the key or more usage, including a
  rate limit: the same provider could not answer;
- a job whose ticket and merge request are both gone, so that the failure could not be reported.

A project that is run only by the command-line loop has no web worker. Start the command
[`adore diagnose <run-id>`](CLI_Reference.md#diagnose-a-failed-run) by hand there. If a web worker
runs such a project later, it diagnoses the failures that were recorded while `enabled` was `true`.

| Key | Meaning | Default |
| --- | --- | --- |
| `enabled` | Start a diagnosis after each new failure and allow **Diagnose again** on the job page. In Settings it also shows the other three fields. `adore diagnose` works while it is `false` too. | `false` |
| `model` | Model of the project's own provider that explains the failure. Empty means `[executor] model`. | `""` |
| `thinking` | Thinking level of that model. Empty means `[executor] thinking`. | `""` |
| `timeout_seconds` | Time for the answer, 30..1800 seconds. It does not count toward the job's budgets. | `180` |

The resulting level must be supported by the resulting model. A level inherited from
`[executor]` is checked too: set `thinking` when the diagnosis model does not support it. The
offline model list has no levels for a model it does not name, so such a model works only while
neither section sets a level; an OpenAI-compatible endpoint also accepts `off`. While `enabled` is
`false`, configuration validation does not compare level and model; `adore diagnose` always does.

## AI review

```toml
[verifier]
enabled = false
model = ""
thinking = ""
timeout_seconds = 900
```

A second model session reviews each version that ADORE publishes, on the open PR/MR, as another developer
would. It compares the change with its ticket and with the answers that people gave to the agent's questions, in
AEGIS and Direct jobs. The session can read and search the
job's files, but cannot change or run anything, and ADORE runs no repository tests. The change goes to the
project's model provider, which may charge for the session.

Users see this option and its result as **AI review**; the settings section `[verifier]` is its technical
name. A verdict is the opinion of a model. It is no approval and no review by a person: approval and
publication never wait for it, and it never closes, approves or merges a PR/MR.

ADORE writes one comment for each reviewed version. It names the commit, the verdict, the findings and what
follows.

| Verdict | What follows |
| --- | --- |
| Passed | Nothing. The PR/MR stays open, and a person decides. |
| Changes requested | The agent corrects the change on the same PR/MR in one revision round. The new version follows `require_human_approval` and is then reviewed again. |
| Changes requested, no round or budget left | Nothing. The comment says why, and the job stays in review. |
| Not completed | Nothing. The comment gives the reason, and this version is not reviewed again. |

A correction can end without a change. ADORE then writes [one more comment](#delivery-and-review), and that version is not
reviewed again.

Not completed means a time limit, a provider error, a used-up budget, an answer that is not exactly the
expected verdict, an environment that could not start, job files that are no longer the published version, saved
answers that are missing or damaged, or an ADORE that was stopped during the review. ADORE never counts it as passed. A network or rate-limit error is
tried once more, after the first delay of `retry_backoff_seconds`.

`[review] max_review_rounds` limits the corrections, together with the revisions that people request and
automatic pipeline repairs. When the pipeline fails and the AI review requests changes for the same version,
one revision handles both. After a review, a pipeline repair starts only when the job's budget is large enough
for it; otherwise ADORE comments that and the job stays in review. People come first: a revision label, a merge, a closed PR/MR or ticket and Cancel
win over a review that waits or runs. Commits that people push to the branch are not reviewed.

A review needs a free place within the project's and the server's limit of concurrent jobs, and it waits when
there is none. The job's container is started for it and stopped afterwards.

The session about an AEGIS job also gets the deviations that the task records. A recorded deviation is no
blocking finding by itself, but it is a statement of the implementer and excuses nothing.

| Key | Meaning | Default |
| --- | --- | --- |
| `enabled` | Let a second model review each published version. In Settings it also shows the other three fields. | `false` |
| `model` | Model of the project's own provider that does the AI review. Empty means `[executor] model`. | `""` |
| `thinking` | Thinking level of that model. Empty means `[executor] thinking`. | `""` |
| `timeout_seconds` | Time for one session, 60..3000 seconds. | `900` |

Each session counts as one launch and adds to the active time and cost of the job. When the budget allows no
further launch, the AI review is not completed; the job does not fail for that. The model and level rules are
those of [Failure diagnosis](#failure-diagnosis).

| Course of the job | Direct job | AEGIS job |
| --- | --- | --- |
| Passed at once | 1 more launch | 1 more launch |
| One correction, then passed | 3 more launches | about 7 more launches |

An AEGIS job works through all stages of a new task for a correction. A repeated session adds one more launch.
Check `[budgets] max_iterations` before you turn the option on. A session reads the ticket, at most 32,000
characters of the agent's questions and their answers, the change and files of the repository, so a large change uses more tokens. Set `model` to another model than the one that implements:
the same model easily misses its own mistakes a second time.

The [job page](Web_Interface.md#job-details) shows a waiting or running AI review and its result, also after the
option was turned off. The session can be read under Agent sessions. It gets no messages of a user.

## Clarification

| Key | Meaning | Default |
| --- | --- | --- |
| `max_rounds` | Human question/answer rounds, 1..100. | `10` |
| `answer_timeout` | 60 seconds..90 days per question; expiry fails the run. | `7d` |

Questions park the run, stop the container, release the slot, and do not count
as stage failures. Resume requires a human comment plus `agent-answered`.

## Budgets

| Key | Meaning | Default |
| --- | --- | --- |
| `max_iterations` | Total executor launches across stages, including failed attempts, retries and revisions throughout the job lifetime. | `40` |
| `max_wall_clock_seconds` | Cumulative active-work time across retries, clarification resume and revisions; waiting is excluded. | `28800` |
| `per_gate_timeout_seconds` | One agent stage attempt; recovery may retry a timed-out attempt. Stage overrides bound agent sessions. ADORE does not separately run repository tests. With `provider = "chatgpt"`, this value and each stage override must be at most 3000. | `3000` |
| `max_cost_usd` | Recorded executor-reported model cost in US dollars over the job lifetime; `0` disables the cap. | `0.0` |
| `max_files_touched` | Distinct product and AEGIS paths changed from the job base, including committed, pending and new files. | `500` |

Core validation and web metadata use `adore/setting_limits.json`. The browser reads
that same resource. Creation, edits, portable settings and CLI use these bounds:

| Setting | Inclusive range |
|---|---|
| Executor attempt and stage overrides | 60..14400 seconds; 60..3000 with ChatGPT |
| Cumulative active work | 60..604800 seconds (7 days); default 28800 (8 hours) |
| Executor launches | 1..1000; default 40 |
| Changed files | 1..100000; default 500 |
| Reported cost | 0..1000000 USD; default 0 disables only this cap |
| Project concurrent jobs | 1..32; default 1; capacity still depends on the server |
| Poll interval / jitter | 10..86400 / 0..300 seconds; defaults 60 / 5 |
| Clarification rounds / answer wait | 1..100 / 60..7776000 seconds; defaults 10 / 7 days |
| Stage failures / transient attempts | 1..10 each; default 3 each |
| Retry schedule | 1..10 whole-second delays, each 0..3600; default 5, 30, 120 |
| Failure diagnosis | 30..1800 seconds; default 180 |
| AI review | 60..3000 seconds; default 900 |
| Additional review rounds | 1..20; default 5 |
| Preparation step / total | 1..3600 / 1..14400 seconds; defaults 900 / 3600 |
| Preparation attempts | 1..3; default 2 |
| Egress proxy port | 1..65535; default 3128 |

Durations accept whole seconds or s/m/h/d notation. Integer settings reject booleans
and fractions. Zero does not disable time, launch or file limits. A provider change
revalidates the whole candidate, including its stage overrides. Existing job usage
is retained; a running attempt keeps its original timeout. Reported-cost enforcement
depends on available reported cost, not reconstructed UI price estimates.

Labels are trimmed names of 1..120 characters without controls; lifecycle/control
roles remain distinct. A reviewer list has at most 100 names, with forge-specific
name/GUID rules. Custom endpoint URLs have at most 2048 characters. Variable-name
and Azure process-name collections retain their documented 32-entry bounds.

The GUI names `max_iterations` **Maximum executor launches per job** and
`max_wall_clock_seconds` **Active work time limit (seconds)**. The active clock
preserves consumed work on retry, clarification resume, revision and approval invalidation.
Time and cost are checked between attempts; an attempt may exceed either cap
before the next check. Its own timeout bounds that executor launch.

Cost accounting sums recorded usage across the job lifetime. Recording new
usage requires `metrics.capture_tokens = true` and executor token telemetry;
cost-only reports do not enter this sum. Values use reported USD without
currency conversion, subscription allocation or reconstruction of missing cost.
Previously recorded usage continues to count. The file-count check runs outside
an unfinished merge; an unavailable Git count skips that check and conduction
continues. A count exceeding the limit fails the job.

Detected budget exhaustion preserves evidence and requires `adore retry` after
operator remediation.

## Delivery and Review

```toml
[delivery]
target_branch = "main"
draft = true
reviewers = ["reviewer"]
remove_source_branch = true
approval_label = "agent-approved"
require_human_approval = true

[review]
trigger = "label"
revise_label = "agent-revise"
max_review_rounds = 5
```

The example shows a project's choices, not the defaults. An omitted
`delivery.target_branch` is `develop`. `delivery.publish_checkpoints` defaults to
`true`: guarded progress commits are pushed to the ticket branch without opening an
MR/PR; `false` keeps them local until final publication.

`review.on_pipeline_failure` is `revise` (default), `notify`, or `ignore`, and
decides what a newly `failed` forge pipeline on the published draft does.
`revise` starts a governed repair round on the same bounded path the revise
label uses, so the repair ends at strict validation and follows the project
approval policy before publication; `notify` posts one comment and waits; `ignore` skips
the pipeline read. `max_review_rounds` bounds repairs, human-requested revisions and
corrections after an [AI review](#ai-review) together. A revision label after the last round, or without
the launch, time or cost budget for a whole revision, gets one comment and is removed, and the job stays in
review; raise the limit that the comment names and add the label again. A repair without that budget does
not start; one comment says so. A round of any kind can end without a change. Then no new commits appear, and
one comment says so, with the agent's report, the findings of the last AI review that are still open and how to get
another round. After such a round, `revise` starts no repair for that version any more, also when its pipeline
fails again: a comment says so and a person decides. A new version is repaired again. When the AI review requests
changes for the unchanged version, its correction handles the failed pipeline too. Only a changed verdict is a signal, and an
unreadable verdict is silent. Nobody asked for an automatic repair round, so it
is not given the comments on the MR/PR. A revision requested with the revise
label is given the newest 20 that people wrote; ADORE's own comments are left out.

`reviewers` lists the forge accounts to request a review from when a new
PR/MR is created; an empty list requests no review. Each account is 1–255
characters without whitespace, controls or a leading `-`. In GUI, **Request review from** accepts one account per line;
an administrator prepares the candidate, reviews the old/new lists and applies
it through the existing configuration flow. Review requests grant no publication
approval or merge permissions. GitHub/GitLab submit reviewers at creation;
Gitea requests them separately and retains the PR if the request is rejected.

`remove_source_branch` accepts only booleans and defaults to `true`. On GitHub,
GitLab and Gitea, ADORE removes its remote run branch on the next reconciliation
after a human merge. An exact commit lease protects branches changed since
publication; an already absent branch succeeds. GitLab also receives its native
delete-on-merge flag. With `false`, ADORE requests no remote deletion; the
repository's own auto-delete policy remains independent. Closed unmerged reviews
keep their remote branches. Cleanup uses bounded infrastructure retries; an
unverified deletion completes the human-merged job with a branch-retained warning
and preserves its local worktree for operator remediation.

`draft` accepts only booleans: `true` (default) creates a draft; `false` creates a PR/MR ready for review. Both follow `require_human_approval`; ADORE never merges. Existing PR/MRs retain their current state, including during revisions and crash recovery. ADORE removes `approval_label` before presenting a
candidate and accepts only a fresh re-add after presentation. Approval is
bound to candidate fingerprint and target commit. Every revision creates a
new task, repeats validation and follows the configured approval policy. Review reminder behavior remains
reserved; the hard round limit is enforced.

`require_human_approval` is a per-project boolean, enabled by default. An
administrator may change it in **PR/MR and review** through the reviewed settings
flow when the project has no unfinished jobs. When disabled, ADORE publishes a
validated candidate automatically after checking its fingerprint and target;
validation, guarded pushes and the human merge decision remain required. The
policy also applies to revisions and explicit publication retries. A project
already in review stays there. Changing TOML outside the UI takes effect at the
next safe reconciliation, and drift still forces revalidation.

`awaiting-approval` and `in-review` are intentionally human-paced and have no
timers. They wait until reconciliation observes approval, revision, merge,
close, deletion, or source-ticket closure.

## Reconciliation and Metrics

Ticket reconciliation behavior is fixed; there is no `[reconcile]` configuration section.
For a run waiting for approval, a clarification answer or review, a deleted
source ticket fails the run visibly (`TICKET_DELETED`; the container stops and
the worktree and evidence stay), and a closed source ticket cancels it with
outcome `ticket closed`, removing its container, worktree and local branch
while its state history stays. A run in review checks its MR/PR first: a
merged MR/PR completes the run and a closed-unmerged MR/PR fails it
(`MR_CLOSED`), whatever the ticket's state, and an MR/PR that stays missing
for `recovery.max_transient_retries` polls fails it (`MR_DELETED`). Stale
`working` runs become loud failures, pending notifications replay without
consuming a slot, and terminal runs retain state evidence.

`[metrics]` controls SQLite/JSONL/static HTML summaries; `metrics.enabled`
(default `true`) turns the capture off when set to `false`. Metrics are
best-effort and can never change governance outcomes. ADORE performs no CPU,
memory or disk resource-usage probing.

Statistics displays **Statistics database file** as an informational row with
four-locale guidance. Server `config.toml` owns `metrics.db_path`,
`metrics.export_jsonl` and `metrics.html_out`; web candidate preparation rejects
all three. JSONL and static HTML paths remain available through TOML/CLI and
are omitted from Project Settings controls. Project/global statistics, usage
and their CSV exports read summaries from the configured database with the
same relative-path semantics as CLI. Missing databases contribute no summaries
and remain absent; malformed configuration or database evidence returns the
existing typed 503 response. Metadata-only profiles retain their state-root
summary history until a configuration file exists. Analytical reads preserve
SQLite bytes, authorization, scope and financial redaction.

## Web executor configuration

**Project → Settings → Agent and model** shows **Test AI connection**, the provider (`executor.provider`), the model (`executor.model`), for an endpoint its base URL and API type (`executor.endpoint.*`), **Internet access for the agent** (`executor.internet`), **Web search** (`executor.web.search`), the additional credential variables (`executor.env_keys`), **Provider API key**, the execution environment and estimated prices. There is no agent choice: Pi is the only coding agent. Provider, model and endpoint are edited together and staged as one reviewed candidate (`executor.connection`); the model list comes from the pinned Pi and any typed ID is accepted. One Save writes all edited settings together after confirmation of important effects and existing paused/idle checks. Both production backends use fixed Pi RPC. **Provider API key** saves or removes only the configured provider's variable (none for a ChatGPT subscription) and, with internet on and Brave or Tavily search, `BRAVE_API_KEY` or `TAVILY_API_KEY`. Runtime preparation remains external. Developers read non-secret settings/results without mutation actions.

The names-only credential selector offers known provider names and retained custom names. Most projects leave this list empty and use the selected provider's credential. Applying names does not delete saved `.env` values. Provider API keys offers private Save/Disconnect for known allowed variables and shows sources only; key changes require paused pickup and idle/pending-free state. A container or native project uses its provider API key, or for a ChatGPT subscription a short-lived access token from the server's ChatGPT sign-in; no host sign-in is copied into the container. A ChatGPT project's model evidence counts only while the server stays signed in. Explicit Test AI connection runs Pi and remains the evidence of model access; it may incur provider charges. New jobs use applied values; active jobs retain their durable configuration. Current model evidence is invalidated by configuration/credential drift.

## Container preparation

The optional closed `[execution]` table selects a reviewed `path.yml#job@full-commit` recipe. Defaults are container backend, no preparation, `preparation_step_timeout_seconds = 900`, `preparation_total_timeout_seconds = 3600` and `preparation_max_attempts = 2`. [Container preparation](Container_Preparation.md) defines the authoritative grammar, image precedence, selection/review commands and recovery.

## Native local execution

execution.backend accepts container (default) or local. The local project setting is optional `path` for project tools; the real process account is observed, not selected. Configure Linux cgroup delegation on the service with `ADORE_LOCAL_CGROUP_ROOT`. Local selection rejects recipes, a non-empty `[container.egress] allowlist`, staging/container-only options; `executor.internet` does not restrict a local run; policy pins machine/account/environment/executable. Unknown execution/local fields reject.

See [Local execution](Local_Execution.md) for platform prerequisites, configuration,
authentication, process ownership and acceptance coverage.

## Agent container administration

`container.system_packages` is a strict boolean, false by default, shown as **Allow agent environment administration**. It permits passwordless sudo for dependency installation and tool configuration in an owned container and is rejected for native execution. New enabled containers use the common sandbox-capable runtime policy; network policy remains independent. See [authority and host preparation](Security_And_Credentials.md#agent-package-installation-authority).


### Budget changes and observations

The CLI, web enrollment, Settings and imports share the same domains and defaults.
New jobs default to 40 executor launches, 28800 active seconds, 3000 seconds per
attempt, 500 changed files and no reported-cost cap.
Job details shows launches and cumulative active seconds against current project
limits, separately from token/cost statistics. A 90% warning covers either displayed
limit; reaching it shows adjustment guidance.

The conductor rereads the selected configuration before provision and between
executor attempts, including retry/resume. Only `[budgets]` is rebound. Unchanged non-budget settings retain startup validation;
the branch-rule matcher and other probes are not rerun at this boundary. Invalid,
missing or non-budget semantic drift fails the job as `BUDGET_CONFIG_INVALID`
before another launch; restore the configuration and Retry. An in-flight attempt
retains its timeout. Stage-specific timeout overrides remain authoritative and
require the normal idle edit boundary. Preparation checks the current run limits
before each step and uses the next reread at an executor boundary.

In web Settings, administrators may apply an exact reviewed candidate containing
only the five `[budgets]` settings while jobs are parked for clarification. The
conductor lock, state-root binding, valid state, no unfinished operations and
base/candidate revision checks still apply. Direct API edits keep their idle
restriction. A mixed batch gets no parked-job exception. Limits remain project-wide,
not per-job overrides, and changing them writes no job state, resets no consumption
and grants no approval. An exhausted failed job still requires Retry.

Non-budget binding preserves scalar types as well as values: boolean false and numeric zero are distinct. Canonical typed JSON comparison launches no probes.


`executor.thinking` is optional: omit it or use an empty string for Pi default. An explicit level must be supported by the selected exact provider and model in the pinned Pi catalog; unknown models have no explicit levels, and custom endpoints support only `off`. The selected level reaches both jobs and Test AI connection.

## Project concurrency and staged reductions

`polling.max_concurrent_runs` is the sole project parallel-job limit, default 1, shared by CLI admission, supervisor dispatch and web Settings/portable transfer. It is a positive integer; there is no separate parallelism boolean. A current reviewed pending candidate can only lower admission capacity before safe application. Saved and effective values are distinct during staging; queued starts/resumptions wait until occupied slots are below the effective ceiling. Already admitted jobs continue against their unchanged active revision. Staged increases wait for safe application, and explicit discard removes the staged lower ceiling. Corrupt or stale pending evidence refuses admission and names the pending record to inspect/discard.

After a lower N, already-started executors continue, while queued initial reservations wait for actual start capacity. Pending reservations retain their dispatch evidence; they do not block each other indefinitely. Initial activation rechecks current N atomically in the conductor as well as limiting supervisor dispatch.
