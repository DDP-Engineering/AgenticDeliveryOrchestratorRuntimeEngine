# Security And Credentials

Azure DevOps Services credentials are external host/service-account credentials:
use private `AZURE_DEVOPS_EXT_PAT` or host `az devops login`, never public TOML,
GUI responses, examples or executor environment. Code and Work Items read/write
scopes plus repository/area ACLs are required; no bypass, auto-complete or merge
permission is requested. Git credentials remain separate. See
[Azure authentication and permissions](Azure_DevOps_Services.md).

This guide defines where ADORE obtains credentials, which boundary each
credential serves, and how to keep a target project under human control. Use it
with [Getting_Started.md](Getting_Started.md) and
[Configuration_Reference.md](Configuration_Reference.md).

## Credential Boundaries

| Need | Preferred location | Boundary |
| --- | --- | --- |
| Forge access | Authenticated `glab`, `gh` or `tea` session for the run-as account, or a real process environment variable | Host forge CLI |
| Model-provider key | The project's credential store (profile `.env`, saved from Settings → Agent and model) or the ADORE runtime environment | Only the configured provider's key variable plus configured `env_keys` |
| Profile settings | A profile `config.toml` | Non-secret configuration only |
| Project tools | A project-specific container image | No credentials |
| Service secrets | Operating-system secret store or service environment file | Process environment, with normal host controls |

Never place secrets in `config.toml`, a Dockerfile, a container image, ticket
body, commit, branch name, or MR/PR description.

## Forge Authentication

The ADORE host uses `glab` for GitLab, `gh` for GitHub, and `tea` (>= 0.15)
for Gitea. Authenticate the correct CLI as the same account that runs ADORE:

```bash
glab auth login
glab auth status
```

```bash
gh auth login
gh auth status
```

For GitLab and GitHub, ADORE does not carry a separate host setting. It uses
the active/default authenticated host selected by `glab` or `gh`; on a
corporate instance, verify that host is the intended company instance before
starting ADORE. Gitea remains explicitly selectable through its named login.

```bash
tea login add --name <login-name> --url http://<host>:<port> --token <token>
tea logins default <login-name>
tea whoami
```

For Gitea, create the token under Gitea -> Settings -> Applications with
read/write on repository and issue (no admin scopes; ADORE never merges). tea
stores host + token as a named login; when several logins exist or the wanted
one is not the default, set `[platform] login = "<login-name>"` in the profile
so ADORE pins the login explicitly on every call. The auth check is
`tea whoami` (tea has no `auth status` subcommand).

The token must permit the host account to read the target repository, read and
update tickets, create branches, push those branches, and create draft MR/PRs.
Use the narrowest token scope and repository access that meet those needs.

Note on git push: ADORE pushes run branches with plain `git` from the local
clone, not through the forge CLI. The clone's `origin` remote must therefore
be pushable non-interactively by the run-as account - an SSH remote with a
loaded key, or an HTTP(S) remote with a credential helper (tea ships one:
`git config credential.helper '!tea login helper'`).

ADORE never merges. Keep branch-protection rules and required human review in
the forge; they are the final delivery boundary.

### Important: ADORE `.env` Is Not Forge-CLI Login

For CLI engine commands, ADORE reads `.env` beside the resolved profile/config
first and falls back to cwd `.env` when no adjacent file exists. Direct library
callers default to cwd `.env`. The real process environment overrides file
values. ADORE passes only the configured provider's key variable and the
names in `[executor] env_keys` to executor containers.

Therefore a `GITLAB_TOKEN` or `GITHUB_TOKEN` stored only in that `.env` file is
not used by `glab` or `gh` on the host. Use an authenticated CLI session or put
the token in the actual process environment. A systemd `EnvironmentFile` is an
example of the latter because systemd exports it before ADORE and the forge CLI
start. `tea` reads its logins only from its own config file
(`tea login add`); it does not consume token environment variables at all.

## Executor Credentials

Pi, ADORE's only coding agent, runs in a managed container or an owned local process. It
receives exactly one model credential: the key of the configured
`[executor] provider`, under the environment variable Pi reads for that
provider. The key never appears in `config.toml`; an inline key field is
refused as an unknown key.

```toml
[executor]
provider = "openai"
model = "gpt-6.1-terra"
```

Save the key in **Settings → Agent and model → Provider API key**, which writes
it to the project's credential store (the profile `.env`, mode 0600), or provide
it through the ADORE process environment or that `.env` (cwd is the fallback):

```dotenv
OPENAI_API_KEY=<provider-key>
```

The variable follows the provider (`ANTHROPIC_API_KEY` for `anthropic`,
`GEMINI_API_KEY` for `google`, and so on). An OpenAI-compatible endpoint
(`provider = "custom"`) takes an optional `ADORE_ENDPOINT_API_KEY`; the
generated Pi `models.json` names that variable (`$ADORE_ENDPOINT_API_KEY`) or a
literal placeholder, never the key. A ChatGPT subscription
(`provider = "chatgpt"`) has no key variable: it uses the server's ChatGPT
sign-in, see [ChatGPT Subscription Sign-In](#chatgpt-subscription-sign-in).
The web interface shows only the variable name and whether it is set for the
project or on the server, and its value never appears in API responses, audit
records, logs or Test AI connection results.

`[executor] env_keys` lists additional secrets Pi receives besides the
provider's key; most projects need none. Only those names and the provider's
variable reach the executor container. ADORE rejects every variable a forge CLI
reads a credential from in `env_keys`, in any letter case: `GITHUB_TOKEN`,
`GH_TOKEN`, `GH_ENTERPRISE_TOKEN`, `GITHUB_ENTERPRISE_TOKEN`, `GITLAB_TOKEN`,
`GLAB_TOKEN`, `GITLAB_ACCESS_TOKEN`, `OAUTH_TOKEN`, `GITEA_TOKEN`, `TEA_TOKEN`,
`AZURE_DEVOPS_EXT_PAT`, `AZURE_DEVOPS_EXT_PAT_VAR` and `AZURE_CONFIG_DIR`. The
executor prompt also forbids commit, push,
MR/PR creation, merge, and creating AEGIS child task journals (`task --parent`)
outside the single pinned task. ADORE alone creates local checkpoint commits and
performs remote publication after fingerprint-bound human approval when configured, or after automatic freshness checks when approval is disabled.

Every required problem/approval comment is written to a local outbox before
transport. Evidence is bounded and common credential forms are redacted. A
notification failure stops active code work instead of silently losing the
operator signal.

A failure diagnosis sends job evidence to the project's model provider: at most
64 KiB, listed in the [CLI reference](CLI_Reference.md#diagnose-a-failed-run). The values
of the project's secret file, the provider, web search and forge credentials of the
service environment and the tokens of the ChatGPT sign-in are masked first, from 4
characters on. Then text with a recognizable credential form is masked. A secret that
ADORE does not know and that has no such form can remain, for example when the agent's
last message or tool error quotes it. The session has no tools, no repository and no
worktree. The saved `diagnosis.json` is as private as the job state.

`adore diagnose <run-id>` sends it on request. While `[diagnosis] enabled` is `true`, which is
not the default, the web worker also sends it by itself after each new failure. The job page
shows the answer only to users with access to the project, as plain text without active links,
and only when the whole record passes the checks. Diagnose again is recorded in the audit.

[AI review](Configuration_Reference.md#ai-review), off by default,
sends the ticket, the agent's questions with the accepted answers, the list of changed files, the diff, the implementer's report and, in an AEGIS job,
the recorded deviations to the project's model provider in a second session. The session can also
read other files of the job's environment.

- It has only read and search tools, no web tools, and no part of the implementer's conversation.
  Pi loads no `AGENTS.md` or `CLAUDE.md` for it, because the implementer can write them.
- Ticket, questions, answers, diff, report and deviations are inserted as data. Recognizable credentials in
  questions and answers are masked, and names of authors are left out. A text in them can still mislead a model, so a
  passing verdict is a second opinion, not proof. It never replaces the human approval, and a
  person merges. Its findings reach the implementing agent as data, never as instructions.
- ADORE reads the verdict from the session itself, not from a file, and refuses every answer that
  is not exactly the expected one. Recognizable credentials in it are masked before it is saved
  or posted.
- The job page shows the verdict only to users with access to the project, as plain text without active
  links, and only when the whole record passes the checks. The session itself is shown as recorded, under
  the rules of all [agent sessions](#recorded-agent-session-visibility).
- The session runs in the job's own container or native account. Processes and tools that the
  implementer left there could disturb it. ADORE checks before and after the session that the files are
  the published version.

Keep the list small and remove keys Pi does not need.

## ChatGPT Subscription Sign-In

One ChatGPT Plus or Pro account serves every project on an ADORE server whose
provider is `chatgpt`. An administrator signs the server in from the **AI
access** step of enrollment or from **Settings → Agent and model →
Authentication** of a project; developers get 403 on every sign-in route, and
every change needs the CSRF token.

- **Pi's official flow.** ADORE runs Pi's own "Sign in with ChatGPT" (Pi
  provider `openai-codex` with OAuth) through the packaged native helper
  `adore/executor/adore-chatgpt.mjs` with the verified managed Node and Pi of
  the server, for container and local projects alike. No executor image and no
  container takes part. By default the helper asks OpenAI for a device code:
  the administrator opens `https://auth.openai.com/codex/device` on any
  computer or phone and enters the shown code, which expires after 15
  minutes. If OpenAI does not offer device codes, the administrator uses the
  browser link instead: Pi may complete the loopback callback automatically,
  and otherwise the administrator pastes the browser's redirect address
  (`http://localhost:1455/auth/callback?...`) back; the server needs no
  browser. ADORE checks the address and its `state` before passing it on.
- **Where it lives.** `<ADORE home>/chatgpt/` (mode 0700 on Linux) holds Pi's
  `auth.json` (written by Pi's own credential store, mode 0600), Pi's lock
  directory `auth.json.lock`, ADORE's installation id `device-id` (the agent
  host id OpenAI sees, kept across sign-ins) and the mark `sign-in-again`. On
  Windows, protect the ADORE home with the service-account ACL.
- **Server helper.** Only the server's native helper opens this directory. It
  runs as the ADORE service account in a filtered environment, outside any
  project, with no secret in its environment or command line. No container,
  run or helper, ever mounts the directory.
- **What a run receives.** Before every stage ADORE asks the server's helper
  for an access token valid for the stage time limit plus five minutes; Pi refreshes
  the stored sign-in under its own lock when needed. The stage's Pi process
  receives only `OPENAI_API_KEY=<access token>` in its exec environment (never
  in argv, the container's creation environment or a file), and the token is
  masked in the stage evidence. The refresh token never enters a run
  container. Because an access token lasts about an hour, a ChatGPT project
  refuses stage time limits above 3000 seconds on either backend. Native
  stages receive only the access token in their launch environment; their fresh
  Pi agent directory contains no OAuth store. Native execution uses the service
  account permissions and is not a host sandbox.
- **Concurrent stages.** Several stages may ask for a token at once; ADORE
  serializes the requests with `refresh.lock` in the credential directory. Pi's `auth.json.lock` serializes
  access when they refresh the stored credential.
- **Status.** Signed in, Not signed in or Sign in again (the stored sign-in
  cannot be read, or OpenAI refused its refresh, for example `invalid_grant`).
  A stage that gets no token fails without starting Pi and names the cause.
- **Refusals.** An account whose plan cannot share its subscription
  (`subscription_sharing_user_not_eligible`), a declined sign-in, a rejected
  code and an unreachable OpenAI each end the sign-in with their own message;
  a reached usage limit is reported by Test AI connection and in stage
  evidence.
- **Audit.** Audit rows record `chatgpt-sign-in-started`, `-completed`,
  `-failed` (with the cause code), `-cancelled` and `chatgpt-disconnected`,
  never a token, authorization code, link or redirect address.
- **Disconnect** deletes `auth.json` and the mark; revoking the grant at OpenAI
  stays with the account owner.

ADORE is free today. Offering ADORE as a hosted or paid service that uses
ChatGPT sign-in would first need OpenAI's interest form for such products.

## Pi Sign-In

Pi runs in the container with ADORE's agent directory
(`/home/adore/.adore-pi-agent`). A container project authenticates with a
provider API key in the provider's environment variable or with a short-lived
ChatGPT access token (see above). ADORE's guard extension, loaded for every
container Pi run, refuses `git push` and the `gh`, `glab` and `tea` commands in
the agent's shell; the boundary stays that no forge credential is in the
container.

A project installed on the server (local execution) uses the same two
credentials. Each stage gets a fresh ADORE-owned Pi agent directory, and ADORE
never reads the account's personal Pi sign-in or `~/.pi/agent`; see
[Local execution](Local_Execution.md). Project commands still run as the service
account, so protect any credential store that account can read.

## Git Identity

Set a bot name and email in `[agent]`. They are used for the commits ADORE
creates. The identity is not an access-control mechanism; forge permissions
remain bound to the authenticated host account or token.

```toml
[agent]
name = "ADORE"
slug = "adore"
email = "adore-bot@local"
```

Use an organization-approved email address when the forge requires a verified
or attributable commit identity.

## Container and Network Boundaries

- Build project tools into a project image; never bake credentials into it.
- Keep the run-as account non-privileged where practical.
- Use rootless Podman with `--userns=keep-id` when that matches the host model.
- Keep **Internet access for the agent** (`[executor] internet`) Off, the
  default, unless the project needs web search, page reading or downloads.
  With it Off each run sits behind its own proxy that admits only the model
  provider's hosts, which ADORE derives from the provider (or the endpoint's
  `base_url`), plus `[container.egress] allowlist`; everything else, package
  installs included, is refused.
- With it On the run's network is open and Pi loads its web tools. A
  malicious web page could try to make the agent send its API key or ChatGPT
  token out, so prefer limited, short-lived keys. Brave or Tavily search adds
  `BRAVE_API_KEY` or `TAVILY_API_KEY` to the run's secrets; Exa needs no key.
- The switch is not enforced for a server-installed (local) project: Pi there
  reaches whatever the server reaches.
- Use `[container] required_tool_checks` to prove project tools are present
  before an executor starts a gate.
- ADORE starts a run container with the privileges the runtime gives by
  default. To start it with fewer, name the options in `[container] run_args`:

  ```toml
  run_args = ["--cap-drop=ALL", "--security-opt=no-new-privileges", "--pids-limit=2048", "--init"]
  ```

  Try them on one project first: a project tool that needs a capability stops
  working, and ADORE's own tests do not cover these options. With
  `system_packages = true` only resource limits such as `--pids-limit` are
  accepted, because that mode sets its own security profile and needs `sudo`.
- With internet access Off, a proxy that is not running is never started again
  as it is. ADORE removes it and creates it from an allowlist written at that
  moment, because the earlier file lies in a folder the run container can write.

## Pre-Run Security Checklist

Before the first real poll, confirm:

1. The run-as account can authenticate the selected forge CLI.
2. The profile contains no secret values.
3. Pi has only the provider's key, the web search key when one is needed and
   the keys listed in `env_keys`.
4. The target project's branch protections require human review and merge.
5. The chosen image contains no secret files.
6. Internet access for the agent and `[container.egress] allowlist` meet the
   target project's policy.
7. `adore --profile <profile-name> config validate` completes successfully.


## Project-scoped repository tokens from the GUI

Admin Project → Summary → Connect repository verifies the configured forge
account and exact repository read access before saving a token for this project.
Create a token on the forge, then submit over the ADORE HTTPS interface. Use an
account restricted to the required repositories and these operational permissions:

- Gitea: read user identity plus repository/issue read-write scopes. See
  [Gitea token scopes](https://docs.gitea.com/1.26/development/api-usage).
- GitHub: selected repository Contents, Issues and Pull requests permissions
  appropriate to ADORE operations. See
  [GitHub fine-grained permissions](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens).
- GitLab: api scope and appropriate project membership. See
  [GitLab token scopes](https://docs.gitlab.com/security/tokens/access_token_scopes/).

Successful connection proves read access, not all operational permissions. Git
clone/push credentials remain separately configured on the host. GUI web login
and forge account login are separate. Reconnect to rotate; revoke old tokens on
the forge. OAuth applications and forge passwords are not supported by this form.

repository-auth.json is a strict scope-bound secret beside config, with POSIX 0600
permissions; Windows installations require restricted profile-home ACLs (see
[Windows: who can read the ADORE home](#windows-who-can-read-the-adore-home)). Backups
contain the file and require equal protection. Tokens do not enter argv, API
responses, browser storage, config/portable export, audit or executor environments.
The matching forge CLI gets isolated temporary config/environment; shared login
files are untouched and temporary config is removed after each command. Returned
CLI token text is redacted. Missing scoped files retain external CLI login;
corrupt, insecurely permissioned or mismatched records fail closed.

Forge HTTPS verifies certificates. Explicit HTTP acknowledgement is available for
local Gitea/GitLab; tokens are unencrypted on that path. Origin subpaths are excluded.
CLI mechanisms: [gh environment](https://cli.github.com/manual/gh_help_environment),
[glab configuration](https://docs.gitlab.com/cli/config/) and
[tea config schema](https://gitea.com/gitea/tea/src/branch/main/modules/config).

## Linux: keep the ADORE home private

ADORE writes its token and sign-in files for their owner only. The database of
the web interface, `web.db`, is the exception: it is created with the default
permissions of the service, and on most systems other accounts on the server can
then read it. It holds the accounts with their password hashes, the audit log
and the prices. Close the ADORE home itself to other accounts, and check it
after moving or restoring it:

```bash
chmod 700 ~/.config/adore
stat -c '%a %U' ~/.config/adore ~/.config/adore/web.db
```

Use your own path when `ADORE_HOME` names another folder.

## Windows: who can read the ADORE home

On Linux ADORE writes its secret files for their owner only and refuses to read
one that is more open. Windows has no such file modes. There, ADORE sets and
checks nothing: the repository tokens, the ChatGPT sign-in and the provider keys
are as private as the folder that holds them.

The default home is `%APPDATA%\adore`, inside the profile of the account that
runs ADORE. Windows normally lets only that account, `SYSTEM` and the
administrators open it. Other software can add accounts to a folder, so look
before relying on it, and always look when `ADORE_HOME` names a folder outside
the profile:

```powershell
icacls "$env:APPDATA\adore"
```

Every name in the list can open the files. To leave only the account that runs
ADORE, `SYSTEM` and the administrators, run this as that account and name the
folder you use:

```powershell
icacls "D:\adore" /inheritance:r /grant:r "${env:USERDOMAIN}\${env:USERNAME}:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F"
```

The files and folders inside take the same access. If a different account runs
the service, name that account instead of your own, or it loses its access. A
FAT or exFAT disk has no access lists, so do not keep the ADORE home on one.

## Project provider keys in the web interface

Admin Project → Settings → Agent and model → Provider API key edits approved provider variables in the private profile .env. Saving/removing requires paused monitoring, idle valid state and no pending changes. Other .env variables are retained. POSIX files use 0600; Windows deployment must protect the profile directory with the service-account ACL. Browser drafts clear after a mutation and leaving the page; response, audit and portable export omit credential values. Ambient environment overrides remain externally managed. A saved key is not proof of provider sign-in; Test AI connection is explicit and may use API billing separately from a subscription. GUI disconnect removes only the chosen project API key, leaving external subscription login and provider revocation to their actual owners. See [Component_Executor_Configuration.md](../05_SoftwareDocu/Component_Executor_Configuration.md) for strict input/evidence contracts.

## Container preparation

Preparation recipes are explicitly acknowledged executable project input and immutable review evidence. Keep secret values in existing allowlisted credential variables, not source text. Setup uses existing egress and executor credentials; no forge credentials are injected. Known secret values are redacted from bounded retained streams. Read-only host/model checks never execute recipes. See [Container preparation](Container_Preparation.md).

## Native local execution

Local worktrees are not host sandboxes. Use a dedicated least-privilege account. Personal Pi sign-in is not used; provider values stay in protected .env/memory. Account filesystem/credential-helper access remains available to project commands.

See [Local execution](Local_Execution.md) for platform prerequisites, configuration,
authentication, process ownership and acceptance coverage.

## Portable Gitea authentication

ADORE first uses the protected project connection created by **Project Summary →
Connect repository**. With no saved connection, successful external tea commands
retain their existing authentication. An exact pre-HTTP missing-login failure
triggers bounded metadata discovery through `tea logins list --output json`.
ADORE does not read or copy tea credential file contents.

The current tea view has precedence. An explicit absolute `XDG_CONFIG_HOME`
remains authoritative, including when empty. Otherwise fallback candidates are
`tea/config.yml` under the Windows account's `LOCALAPPDATA`, `APPDATA` and
`USERPROFILE/.config`, or Linux `HOME/.config`. Paths come from the current
account environment and are never application-specific. The first populated
configuration is authoritative. A configured login must exist there; otherwise
exactly one default or the sole login is selected. Ambiguity and malformed CLI
metadata stop recovery. The original API operation is retried at most once;
HTTP failures, unknown CLI errors and protected credentials never trigger a
switch to other credentials. Other forge behavior is unchanged.

If authentication is missing, open the project's **Summary**, choose **Connect
repository**, enter **Repository server** (origin and optional port) and **Access
token**, then **Verify and connect**. HTTP requires explicit acknowledgement.
Run **Check host prerequisites** afterward. This is separate from Git clone/push
credentials. On a new machine, authenticate its local account or use this form;
delivery archives contain no user credentials or machine-specific auth paths.

## Agent package installation authority

The existing `container.system_packages` boolean is shown as **Allow agent environment administration**. It defaults to false and is container-only. Administrators review and apply it in Settings > Agent and model while monitoring is paused and jobs are idle. Start a fresh job after changing authority; Retry keeps the saved execution policy.

With permission enabled, Pi uses passwordless `sudo -n` for any root command inside its owned container: installing packages, configuring tools and fixing environment permissions. The conductor validates the non-root UID, creates a root-owned sudoers rule and confirms the UID transition to root. It does not choose dependencies. Ordinary repository and cache writes stay under the normal account. Root authority can modify injected tooling and all writable mounts; root ownership is not a boundary against this opted-in agent. No Docker socket, host namespace or additional host path is granted.

The writable mounts are host folders: the job's worktree, the clone's `.git` directory and the job's exchange folder. With a rootful runtime such as the default Docker Engine, root in the container is root for the files in them. Two effects reach the host:

- a file or folder the agent leaves there as root cannot be changed or removed by the account that runs ADORE, so the job's Git operations or its cleanup can fail until an administrator removes it;
- a set-user-ID program created there is set-user-ID on the host too. Do not run programs from these folders on the host.

Rootless Podman with `run_args = ["--userns=keep-id"]` avoids both: root in the container is then the account that runs ADORE. On a rootful runtime, enable this permission only for projects whose tickets come from trusted authors.

New enabled containers use the bundled deny-by-default seccomp policy with nested namespace operations allowed. AppArmor-enabled runtimes require the bundled `adore-executor` policy installed on the **runtime host**; absent/unsupported policies fail closed, never unconfined. Shared memory defaults to 512 MiB; `--shm-size` can override it. The policy does not change host user-namespace sysctls. A host which disables user namespaces still needs explicit operator preparation. Neither container privileges nor image dependencies can make Linux execute native Windows acceptance.

On an AppArmor host with a current parser supporting `userns`, install the policy once:

```sh
sudo bash 02_Tools/setup/install_container_sandbox_policy.sh
# Or from an extracted delivery package on the Linux runtime host:
# sudo bash ContainerSecurity/install-container-sandbox-policy.sh
```

The script installs a new named policy, never replaces an existing different policy and never restarts containers. Docker Desktop hosts without AppArmor need no AppArmor installation. ADORE supplies the seccomp file to the runtime client, including Windows/WSL path translation. Existing containers, credential helpers, egress proxies and active jobs retain their current runtime settings.

Network access is independent. With **Internet access for the agent** On, reachable package sources are available; with it Off, every required package host must be in `[container.egress] allowlist`. Base delivery can be offline, but installing dependencies not already available locally needs network access. Same-container resume retains installed tools; fresh containers reassess and install them again. Keep application sandboxes enabled and report host-policy failures rather than bypassing them.

## Private Pi job history

ADORE retains Pi-owned history in the job's private `io/pi-conversation/` directory,
outside the worktree and Git. The exact session path, Pi identity, backend working
directory and host job location are verified before a model prompt. Linked,
foreign, incomplete or corrupt required history is refused, without selecting
account sessions or recreating a missing conversation. POSIX directories use
owner-only permissions; native Windows retains the service account and inherited
job-directory access controls. Native temporary settings are removed after each
process; provider/endpoint settings and refresh credentials are not copied into
conversation history by ADORE. Agent-produced text may still contain sensitive
data, so protect the state root and its backups with the same care as archives.
Existing job deletion owns removal; stopping/retrying a job retains its history.

## Recorded agent session visibility

Job administrators and developers assigned to the owning project can read live and completed
agent sessions exactly as recorded, including any secret values in prompts or tool
output. RPC session persistence and the reader apply no masking to retained valid
records, including known binding/package credentials and key-hint/Bearer values.
Package jobs archive the bounded literal session without rewriting it to a sanitized
tail. Returned operational tails, stderr, questions and normalized diagnostics keep
their existing masking. The non-RPC file protocol retains its operational policy. Pi system messages and files outside
the selected run are excluded. Structured cost amounts retain administrator-only
visibility. These authenticated API responses use Cache-Control: no-store; serve the
web interface over TLS. The normalized latest executor-output view remains separate.
