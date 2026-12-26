# Executors and models

An executor is what ADORE launches for every job: the Pi coding agent and the AI model it uses. Administrators choose the model in a project's Settings.


**Reasoning effort** offers levels supported by the selected model in the bundled Pi catalog. Pi default leaves its choice unchanged. Unlisted models and custom endpoints cannot claim unsupported levels. The selection applies to jobs and Test AI connection.

The bundled model catalog comes from Pi 1.11.0 and includes GPT-6.1 Terra and GPT-6.2 Sol. With OpenAI or a ChatGPT subscription, setup starts with **GPT-6.2 Sol** and **high** reasoning.

Windows/Linux delivery offers offline and online archives. Offline includes Node, Pi, its web extension and search tools. Online includes Python and application dependencies, but native execution needs separately prepared Node.js 22.23.4+ (22.x) with npm, then `pi install` with Internet access; Node is not downloaded automatically. Container images are separate archives imported with Docker or Podman; no image build or registry access is needed on the target. Source installations still require the documented tool setup. Remote AI providers and repositories require network access.

## What an executor is {#what}

For each job ADORE starts Pi, its only coding agent, in an isolated working copy, and Pi works through the repository's AEGIS stages with the configured provider and model. ADORE uses the Pi built into the image for container jobs and its managed Pi installation for server jobs.

## Choose the provider and model {#agent-and-model}

Open **Settings → Agent and model**. Edit **Provider**, **Model**, and, for an endpoint, **Endpoint base URL** and **Endpoint API type** together as one reviewed change.

- **Provider**: one of Pi's API-key providers (OpenAI, Anthropic, Google Gemini, OpenRouter, Mistral and others), **ChatGPT subscription** or **OpenAI-compatible endpoint**.
- **Model**: choose from Pi's list for that provider or type any model ID the provider accepts, for example `gpt-6.1-terra`. The list comes with the Pi version ADORE ships and is read without internet access. There is no universal default.
- **ChatGPT subscription**: Pi uses the ChatGPT Plus or Pro account this ADORE server is signed in to, see [Sign in with ChatGPT](#chatgpt). The model list holds the models a ChatGPT subscription serves, for example `gpt-5.6-luna`.

**Save** saves the edited settings together after confirmation of important effects; see [Project settings](/help/settings#editing) for pausing monitoring. ADORE starts a fresh Pi process for each stage and stops it on timeout or cancellation.

## OpenAI-compatible endpoint {#endpoint}

For a model served on your own network, such as LM Studio, Ollama or vLLM, choose **OpenAI-compatible endpoint** and fill in:

- **Endpoint base URL**: the address as seen by Pi. For **Container**, the address is as seen from the container; for a server job it is as seen from the server.
- **Endpoint API type**: `openai-completions` for LM Studio, Ollama and vLLM; `openai-responses`, `anthropic-messages` and `google-generative-ai` are also accepted.
- **Model**: the model ID the endpoint serves.

An endpoint key is optional: save it under Authentication as ADORE_ENDPOINT_API_KEY. ADORE describes the endpoint to Pi for every job; the address never carries a user name, password or query. With [internet access](#internet) Off, ADORE allows the endpoint's address itself. An endpoint is available for both container and server projects.

## Authentication {#credentials}

Open **Authentication** in the same group.

- **Provider API key.** The panel names the variable the configured provider needs, for example OPENAI_API_KEY for OpenAI or ANTHROPIC_API_KEY for Anthropic. Enter the **API key** and choose **Save API key**. ADORE stores it privately in the project's credential store on the server, never in the configuration file, passes it to Pi only as that variable and never shows it again; **Disconnect project API key** removes it. Changing a key needs monitoring paused, an idle project and no pending change, and does not test the key.
- **Server projects.** Save the provider key under **Provider API key** if required. ADORE ignores personal Pi sign-in. Use the server's shared [ChatGPT sign-in](#chatgpt) for a subscription on Windows or Linux, including WSL2.
- **Environment-managed values.** A variable already set in the ADORE server environment is labelled **Set on the ADORE server; manage it externally**. The web interface cannot overwrite it.
- **Web search key.** With internet access On and web search Brave or Tavily, the panel also lists BRAVE_API_KEY or TAVILY_API_KEY, saved the same way, also for a ChatGPT subscription.
- **Additional credential variables.** Names only (**Add credential variable**) of extra secrets Pi receives besides the provider's key; most projects need none.

Credential values never appear in the configuration file, reviews, audit records, logs or exports.

## Sign in with ChatGPT {#chatgpt}

One ChatGPT Plus or Pro account serves every project on this ADORE server whose provider is **ChatGPT subscription**.

Administrators sign in in the enrollment step **AI access** or under **Authentication** of such a project. ADORE runs Pi's own OpenAI sign-in on the server; you approve it in any browser, on any device.

1. Choose **Sign in with ChatGPT**. The panel shows a one-time code and OpenAI's page `https://auth.openai.com/codex/device`; **Copy code** and **Copy address** copy them.
2. Open that page on any device, sign in with the ChatGPT Plus or Pro account, enter the code and allow access. The code is valid for 15 minutes.
3. Leave the panel open: it changes to **Signed in** by itself. In enrollment you may **Continue** meanwhile, or without signing in at all, and sign in later in Settings.

If OpenAI offers no device code for the account, or you prefer it, choose **Use the browser link instead**: open **Open the ChatGPT sign-in page**, sign in, and the browser then opens an address at `localhost:1455` that may not load. Copy that full address from the address bar, paste it into **Redirect address** and choose **Complete sign-in**. The link is valid for 15 minutes.

The status is **Signed in**, **Not signed in** or **Sign in again**. **Sign in again** means OpenAI no longer accepts the stored sign-in; jobs fail until an administrator signs in again. An address from an older link is refused and the sign-in keeps waiting; **Cancel** ends it. When OpenAI refuses the account, for example because its plan cannot share the subscription, the sign-in ends with that reason. **Disconnect ChatGPT** deletes the stored sign-in.

The sign-in stays in a private folder on the ADORE server. Before each stage ADORE takes a fresh access token from it, valid for about an hour, and passes only that token to Pi; the sign-in itself never enters the job's container. ChatGPT projects run in containers or natively on Windows/Linux, including WSL2. Native sign-in uses ADORE-managed Pi without Docker; container images use the current ADORE executor image. Stage time limits are at most 3000 seconds on both backends. Only administrators see or change the sign-in; audit records name the action, never a token or address.

> ADORE is free today. Offering it as a hosted or paid service with ChatGPT sign-in would first need OpenAI's interest form.

## Test AI connection {#test-connection}

Administrators choose **Test AI connection** under **AI connection**. It starts Pi once in a temporary container, or in a temporary folder for Pi installed on the server, asks it to run one shell command and then to reply with a fixed text, and may incur provider charges. The project must be idle with valid saved settings and no pending change; for a container project the configured image must exist on the server.

The result is **AI model connected** only when the shell command ran and the reply arrived. Otherwise **AI connection could not be verified** comes with its own guidance for: no credential saved, no ChatGPT sign-in, a ChatGPT plan that cannot share its subscription, a reached ChatGPT usage limit, a key the provider rejected, a provider or endpoint Pi could not reach, a model the provider or endpoint does not know, a rate limit, another provider error, a timeout, a missing image or Pi, or a shell command Pi could not run. It starts no job. The saved result is bound to the current provider, model, settings and credentials and appears in the Summary host checks. Developers see it but cannot run the test.

## Internet access for the agent {#internet}

**Internet access for the agent** in Settings → Agent and model decides what a job's container can reach. It is **Off** by default.

- **Off**: the container reaches only the model provider. ADORE allows the provider's own addresses itself, for an OpenAI-compatible endpoint its address, through a separate network proxy for each job. Web search, page reading and downloads such as `curl`, `npm install` or `pip install` fail, and Pi is told so.
- **On**: the container has an open network. Pi can search the web and read pages, and download libraries with `curl`, `npm` or `pip`.

**Web search** chooses the search service while it is On: **Exa (no key)**, the default, **Brave (key needed)**, **Tavily (key needed)** or **None** (no web search or page reading). For Brave or Tavily, save BRAVE_API_KEY or TAVILY_API_KEY under **Authentication**.

> With internet access On, a malicious web page could try to make the agent send its API key or ChatGPT token out. Prefer limited, short-lived keys.

Use **Save** for both settings and confirm important effects. With internet access Off the proxy image must exist on the ADORE server; **Check host prerequisites** reports it, and the search key when one is needed. For a project installed on the server the switch is shown as **Not enforced**: Pi reaches whatever the server reaches.

## Where jobs run {#where-jobs-run}

| | Container | Native local execution |
|---|---|---|
| Runs in | A temporary Docker or Podman container on the ADORE server | The ADORE server itself, under the service's operating system account, in a dedicated worktree |
| Environment | A project image prepared by the administrator | Tools, versions and libraries you install yourself on that server |
| Sign-in | The provider's API key, or for a ChatGPT subscription a short-lived access token from the server's ChatGPT sign-in | The provider key or a temporary token from the server’s ChatGPT sign-in |
| Agent settings | The Pi built into the image, with settings fixed by ADORE; personal Pi settings and skills are not read | ADORE-managed Pi with its own settings and extensions |
| Isolation | Container; with internet access Off it reaches only the model provider | Only the worktree; commands can reach whatever the account can, so use a dedicated least-privilege account |
| Chosen | **Runs in** → **Container**, the default, on enrollment step 3 (Environment) or in Settings → Agent and model | **Runs in** → **Installed on the server**, or the server profile or TOML enrollment |

**Installed on the server** runs Pi under the operating system account running the ADORE service. **Project tools PATH** controls where Pi finds project tools. Leave it empty to use the service account’s PATH. The launch command is fixed.

**Check host prerequisites** skips the container engine and checks Node, the managed Pi installation and the selected provider credential.

## Install Pi on the server {#installed-executors}

Run `adore pi install` and `adore pi verify` on the ADORE server as its service account. Use Node 22.23.4 or later in the 22.x line with npm. If Node is outside the service PATH, set the server's `ADORE_NODE` to its absolute path.

Run `adore pi install` again when a new ADORE build pins a different Pi version. No global Pi is needed; personal settings and extensions are ignored.

Windows uses the PowerShell tool; Linux needs a delegated cgroup v2 root; `adore-server` sets it up, otherwise the server administrator does. Pi has no permission prompts. Use a dedicated OS account.

## Project image {#project-image}

For a container project, Settings → Agent and model shows **Executor runs in a container**, the **Image used** and an **Environment preparation instructions** disclosure. The web interface does not define or build the image, and adding a Dockerfile to the repository starts no build. The administrator prepares it on the server:

1. Create `executor/Dockerfile` in the repository, starting from the ADORE base image, with no credentials. The base image already contains Python, sh and the pinned Pi.
2. Build it with the server's Docker or Podman and verify the tool versions.
3. Select the image in the web interface as described below or, with monitoring paused and no active jobs, set `execution.backend`, `container.image` and `container.required_tool_checks` in the project's `config.toml` (administrators see its path in the disclosure), then validate the profile.

```
FROM adore-executor-base:1.0.0
USER root
# RUN ... install the project's system tools
USER adore
```

To use the image, choose the **Container runtime** (Docker or Podman) and the **Executor image** on step 3 (Environment) of enrollment, or edit **Container runtime command** and **Agent container image** in Settings. The image is free text with suggestions read from the images on the ADORE server for that runtime (administrators only); a notice appears when the typed image is not on the server and another when the list cannot be read.

In Settings, edit **Container runtime command** to choose Docker or Podman detected on the server, including commands in Windows WSL. Choose **Manual runtime command** to type your own, then use **Save**. The host prerequisites check looks for Pi in the selected image.

For a custom WSL runtime command, place `--` or `--exec` before the container command. Standard Docker and Podman entries are handled automatically.

Then confirm with **Check host prerequisites** and **Test AI connection**.

## System packages {#system-packages}

Administrators enable **Allow agent environment administration** in **Settings → Agent and model**. It is off by default and container-only. Pi may use `sudo -n` to install dependencies and configure the environment, including tool permissions; ordinary project files remain owned by the normal user. Network access stays separate. Start a fresh job after changing this permission. Installed dependencies remain in that container, not in the base image.

New enabled containers use a common seccomp policy that permits nested application sandboxes and 512 MiB of shared memory unless configured otherwise. On AppArmor hosts, the administrator must first install the bundled adore-executor policy on the runtime host. No application sandbox is disabled. Windows-native checks require Windows. Administrative access includes mounted project files; it does not grant host administration.
