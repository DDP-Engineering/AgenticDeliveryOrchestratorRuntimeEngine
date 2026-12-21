# Proposal: an "AI access" step in project enrollment

Date: 2026-12-21 · Base: `de044f59` (0.22.1) · Status: proposal, not started
Lane: AEGIS (new product behaviour; revises active ChatGPT requirements)

## 1. Problem

Enrolling a project with **ChatGPT subscription** as the provider cannot be
completed in a sensible way:

1. **No sign-in in the wizard.** Step 2 (`EnrollmentWizard.tsx`) offers
   `provider = chatgpt` but has no sign-in control. The only sign-in UI is
   `ChatGptSignIn` in Settings of an *existing* project (`App.tsx`).
2. **Sign-in needs a finished project.** The start route is project-scoped:
   `POST /api/v1/projects/{name}/chatgpt-sign-in` (`app.py:4387`) reads the
   project's config, checks its container runtime **and its executor image**,
   and only then starts Pi's helper. During enrollment there is no project, and
   the image is often only built later, at `setup-environment`.
3. **Dead-end loop in the Check step.** Readiness adds the required check
   `executor_sign_in` for ChatGPT (`_probe_setup`, `app.py:1213/1245`). Without
   a server credential it is `false`, so the verdict is `failed`. The "Correct"
   link sends the user back to step 2, where nothing can fix it.
4. **The sign-in itself is awkward.** Pi's `openai-chatgpt` flow redirects to
   `http://127.0.0.1:1455/auth/callback`. On a remote server (DCP), the user's
   browser cannot load that address, so the user must copy the failing address
   from the address bar and paste it into ADORE within 15 minutes.

Evidence on DCP (192.168.1.15, release `0.22.1-32f5a97f`, Pi 1.10.0):
all successful sign-ins in the audit log (`chatgpt-sign-in-started/completed`)
were started from an existing project. On 2026-12-17 an enrollment attempt sent
`repository-source` then four `setup-preview` requests and never reached
`setup-check`. The preview findings of that attempt are not logged, so the exact
message the user saw is not confirmed (see Open questions).

## 2. Proposal in one sentence

Add a dedicated **"AI access"** step right after *Repository*. In that step the
administrator connects ADORE to an AI service **once per server**, with a
one-click or one-code sign-in that needs no project, no container image and no
pasted addresses. The step ends with a live *Test AI connection*.

## 3. User flow

New wizard order:

| # | Step | Change |
|---|------|--------|
| 1 | Repository | unchanged |
| 2 | **AI access** | **new** |
| 3 | Agent and environment | model/thinking now filtered to what step 2 connected; runtime/image unchanged |
| 4 | Rules and limits | unchanged |
| 5 | Check | `executor_sign_in` now passes because step 2 already did it |
| 6 | Review and create | unchanged |

Step 2 shows three choices as cards. The one that is already usable is
pre-selected:

```
How should ADORE reach an AI model?

( ) Sign in with a subscription          ← ChatGPT Plus/Pro, GitHub Copilot
    Status: ✓ Signed in (server-wide, since 18 Dec)     [Use it] [Sign out]

( ) API key                               ← OpenAI, OpenRouter, Mistral, … (Pi catalog)

( ) Local or on-prem endpoint             ← LM Studio, Ollama, vLLM (OpenAI-compatible URL)

                                   [Test AI connection]  ✓ gpt-6.2-sol answered in 2.1 s
```

### 3.1 Subscription sign-in: device code first

```
1. Open  https://auth.openai.com/codex/device   [Open] [Copy]
2. Enter this code:  ABCD-1234                    [Copy]
   Waiting for you to approve… (expires in 14:32)          [Cancel]
   ── Can't use a code? [Use the browser link instead]
```

* ADORE polls the provider itself. The user never copies an address back.
* This works from any browser on any OS, also on a phone, and also when ADORE
  runs on a remote Linux server or on Windows. There is no `127.0.0.1:1455`
  callback.
* The current paste-the-redirect flow stays as the **fallback** ("Use the
  browser link instead").
* When the server is already signed in, the step is a single click: **Use it**.

### 3.2 API key and local endpoint

* API key: choose a provider from Pi's catalog and type the key. It is stored
  on creation in the same place `ExecutorCredentials` uses today. Today the
  key can only be entered after the project exists.
* Local endpoint: base URL, API kind and an optional key (today's `custom`
  provider fields, moved here from step 2).

### 3.3 Prove it before leaving the step

**Test AI connection** runs the existing `model_connection` probe against the
*draft* rather than a saved project. Continue is enabled when the test passes. A
secondary **Continue without testing** keeps the step from ever being a hard
blocker. In that case the Check step shows the sign-in check as *partial*.

## 4. Technical design

### 4.1 Server-scoped AI access (no project, no image)

Replace the project-scoped start route with one server-scoped resource:

| Method | Route | Purpose |
|--------|-------|---------|
| GET | `/api/v1/ai-access` | Status per subscription provider (`signed-in` / `not-signed-in` / `sign-in-again`) and pending attempt |
| POST | `/api/v1/ai-access/{provider}/sign-in` | Body `{method: "device_code" \| "browser"}` → `{user_code, verification_uri, expires_in}` or `{authorize_url, expires_in}` |
| PUT | `/api/v1/ai-access/{provider}/sign-in` | Browser fallback only: pasted redirect address |
| DELETE | `/api/v1/ai-access/{provider}/sign-in/pending` | Cancel the waiting attempt |
| DELETE | `/api/v1/ai-access/{provider}` | Disconnect (delete the credential) |
| POST | `/api/v1/projects/setup-model-test` | *Test AI connection* for an unsaved draft |

All routes stay admin-only, CSRF-protected and audited (REQ-SEC-2689e1f5 keeps
its intent; only the paths change). The old `/chatgpt-sign-in` routes are
removed, not kept as aliases. This is a pre-release, so no migration is needed.

### 4.2 One generic helper on the managed native Pi

* Sign-in **always** runs the managed native Node/Pi that ADORE already ships in
  `adore/_native_tools`, on both Windows and Linux. REQ-FUNC-a1b69eda already
  points this way. The executor container is not involved, so no runtime or
  image is needed to sign in.
* Generalize `adore-chatgpt.mjs` into `adore-ai-login.mjs <provider> login
  [--method device_code|browser]` / `token`. It drives Pi's own OAuth registry
  (`pi-ai/dist/auth/oauth/*.js`, `load.js`). It emits JSON lines such as
  `{"event":"device_code","user_code","verification_uri","interval"}`,
  `{"event":"auth_url","url"}`, `{"event":"signed-in"}` and
  `{"event":"error","code"}`.
* Credentials go to one Pi `auth.json` under `ADORE_HOME/ai-access/`. This is
  the same `AuthStorage` format and lock Pi uses at run time, so the
  token-refresh code (REQ-REL-acf4c32d) is reused unchanged.
* Runs keep receiving only a short-lived access token (REQ-SEC-0fb2bba3),
  mapped per provider instead of the fixed `OPENAI_API_KEY`.

### 4.3 What Pi 1.10.0 already gives us (checked on DCP)

| Pi module | Login methods | Notes |
|-----------|---------------|-------|
| `oauth/openai-chatgpt.js` | browser + paste only | what ADORE uses today; can fail with `subscription_sharing_user_not_eligible` on some plans |
| `oauth/openai-codex.js` "OpenAI (ChatGPT Plus/Pro)" | **browser (default)** and **"Device code login (headless)"** | device flow: `auth.openai.com/api/accounts/deviceauth/usercode` + token polling via `device-code.js` (RFC 8628) |
| `oauth/github-copilot.js` | device code | candidate second subscription |
| `oauth/device-code.js` | shared RFC 8628 poller | reused by all of the above |

So device-code sign-in needs **no new dependency**. It means signing in through
Pi's `openai-codex` provider rather than `openai-chatgpt`, which changes the Pi
provider id a ChatGPT project launches with. That trade-off is open question 1.

Anthropic Claude Pro/Max sign-in (`oauth/anthropic.js`) should **not** be
offered: Anthropic's terms do not allow consumer-subscription sign-in to be
used by third-party tools. Check each provider's terms before adding it to the
list.

### 4.4 Wizard and Settings share one component

* New `AiAccess.tsx` replaces `ChatGptSignIn.tsx`. It is used in wizard step 2
  and in **Settings → AI access** (server-wide). It no longer appears per
  project, because the credential was always server-wide.
* `fields` / `validateLocal` / `correct()` gain step 2. Readiness findings for
  `executor_sign_in` route to step 2, which now has the control that fixes them.
* Provider/model lists in step 3 come from the access chosen in step 2,
  through the existing `readProviderCatalog`.
* Help pages in en/fr/de/ro (`help/content/*/executors.md`, `projects.md`).

## 5. Requirements impact (AEGIS)

Revise: REQ-FUNC-09ac930a (start from projects → server-scoped),
REQ-FUNC-055f8047 and REQ-FUNC-74d90036 (paste becomes fallback),
REQ-FUNC-5607e5cb, REQ-FUNC-4efa960e, REQ-FUNC-f0076585 (new routes),
REQ-UX-0d58a662 (panel moves to Settings → AI access and the wizard),
REQ-FUNC-11308471 (correction routes to step 2), REQ-SEC-2689e1f5 (paths).
Possibly REQ-UX-8a06e183, if the default model follows the chosen access.

New: device-code sign-in with polling and expiry; wizard AI-access step with
draft connection test; generic multi-provider native login helper.

Out of scope (owner decision 2026-12-21): data privacy and secret masking
beyond what exists. ADORE runs on closed, owner-operated systems. Backward
compatibility and migration of the old `chatgpt/` credential directory: not
needed (pre-release); the user signs in again once.

## 6. Delivery slices

1. **Server-scoped sign-in + native helper + device code** for ChatGPT
   (backend, helper, tests with a fake helper on Windows and Linux).
2. **Wizard step "AI access"** with the shared component, draft connection
   test and readiness correction routing (frontend + e2e `enrollment.spec.ts`).
3. **Settings → AI access** replaces the per-project panel; help in 4 locales.
4. *(optional)* GitHub Copilot as a second subscription provider.

Slices 1–2 alone remove the blocker.

## 7. Open questions for the owner

1. ~~Device code means switching ChatGPT runs to Pi's `openai-codex` provider.~~
   **Decided 2026-12-21 (owner): use device code.** ChatGPT subscription
   sign-in and runs move to Pi's `openai-codex` provider; device code is the
   default method, browser + paste the fallback.
2. Include GitHub Copilot in the first delivery, or ChatGPT only?
3. May enrollment finish **without** a working AI connection (sign in later), or
   should step 2 require a passing test?
4. On 2026-12-17, what did the Check step show? The four `setup-preview` calls
   without a `setup-check` suggest the preview itself returned findings. That
   might be a second, separate issue.
