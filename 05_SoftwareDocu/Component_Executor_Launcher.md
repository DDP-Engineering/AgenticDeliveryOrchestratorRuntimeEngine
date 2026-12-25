# Component: Executor launcher

## Purpose and sources

`04_Software/adore/executor/base.py` defines `Executor`, `ExecTarget`,
`SessionOptions` and `GateRun`. `launcher.py` implements Pi launch/archival; `pi_rpc.py` owns the
bounded RPC client; `conversation.py` checks exact private Pi session bindings;
`one_shot.py` runs one prompt outside any job. Pi is the only executor implementation. The conductor chooses
the stage and handles its result; the backend owns resource/process lifetime.

`diagnostics.py` normalizes operational diagnostics at the host capture
boundary and bounds them (`LIMIT`, 64 KiB). `record_diagnostics` stores the
snapshot in the run directory, outside the executor's writable IO folder, and
returns the journal reference with its digest; `validate_diagnostics` accepts a
snapshot only when it holds exactly the canonical bounded streams.

## Launch contract

`run_gate` receives the bound target, host worktree and IO paths, prompt, timeout,
archive stem and optional cancellation/instruction/secret context. It returns a
`GateRun` with authoritative exit/timeout, questions, operational output, token
availability and archive references. Job gates resume one private Pi conversation
through bounded processes. Durable workflow state remains stage authority.
The optional `context_key` pins acknowledged ticket context; a changed ticket
is supplied again until Pi acknowledges the corresponding prompt.

Both production backends use Pi RPC: container `BoundTarget.spawn` and native
`LocalTarget.pi_session`. The latter uses verified managed Node/Pi and fresh
run-owned settings. The container path uses the image's pinned Pi. Prompt text
goes over stdin, never argv. Provider/model and explicit thinking level form
validated argv; custom endpoints use generated non-secret model configuration.

`PiExecutor` directly implements `Executor`. A target must provide container
spawn or a native pi_session; callable-only targets return a failed GateRun before
file writes or command execution. There is no shell/template launch or second
JSONL usage parser. The RPC client owns completion and token accounting.

Before launch, stale output and questions are removed. A descriptive `gate.sh`
records RPC argv without executing a shell or embedding prompt/secret values.
Target paths come from `ExecutionPaths`; bound identity is checked before effects.
See [Execution](Component_Execution.md) and
[Local execution](Component_Local_Execution.md).

## Separate sessions

`run_gate(..., session=SessionOptions(tools, model, thinking))` starts a session
apart from the job's implementation work, on the same target and worktree. A
stage passes no options and keeps the project's model, thinking level and default
tools.

| Option | Value | Effect |
|---|---|---|
| `tools` | `None` | The platform's default: Pi's own on container and Linux, `read,powershell,edit,write` on native Windows |
| `tools` | a tuple of names | `--tools` with exactly these names, also on Windows |
| `tools` | an empty tuple | `--no-tools` |
| `model` | `""` | The project's model; otherwise a model of the same provider |
| `thinking` | `""` | The project's thinking level |

- `READ_ONLY_TOOLS` is `read`, `grep`, `find`, `ls`. `NO_TOOLS` is the empty tuple.
- Only plain tool names are accepted; anything else raises `ValueError`. Pi reads
  `+name` and `-name` as changes to its default tools, which include the shell.
- A tool list also leaves out the web extension, even with internet access on.
- For a custom endpoint, the generated `models.json` declares the session's model.
- In a container the session gets its own new agent directory,
  `/home/adore/.adore-pi-agent-<id>`. Earlier stages can write the shared one, and Pi
  reads its system prompt and endpoints from there. A native session always has a new
  one. If the directory cannot be created, the session fails before Pi starts.
- The session runs with `--no-context-files`: Pi loads no `AGENTS.md`, `CLAUDE.md` or
  other context file of the worktree or its parents. The implementer can write them.
- The session runs with `--no-session`. It neither opens nor changes
  `pi-conversation` and publishes no `live.json`, whatever its archive name is. The one exception is a
  review of a published version (`verify-attempt-N`), which people can follow like a stage.
- The options are not checked against the provider: the caller validates the model
  id and whether that model supports the thinking level.

`GateRun.final_message` is the last assistant message as Pi sent it, kept in memory only. It is not
redacted, because masking serialized JSON can break it; mask every text taken from it before it is
kept. It is left out of the object's `repr`.
`GateRun.output` keeps only the end of the stream, and Pi's closing records repeat the whole run, so
the message can be missing there. The recording in the exchange folder is writable by the agent; a
caller that decides something from the answer uses `final_message`. An unreadable record that could
have been the last message takes its place, so that `final_json_object` refuses it.

`GateRun.failure` is the class of a provider failure from `pi_rpc` (`sign-in`, `credential`,
`rate-limit` and others), else empty. A used-up plan counts as `rate-limit` there, while the
message, which failure comments quote, says `provider`. `GateRun.model` is the model given to
the launch. The conductor writes it to the usage records.

## One prompt outside a job

`one_shot.run_one_shot` sends one prompt to Pi in a temporary environment and
returns a `OneShotResult(model, reason, session, released, redact)`; `redact` masks the
credentials of that session in a text taken from `session.final_message`. A container project gets a new
container with empty `repo`, `work` and `io` folders; a native project gets the
owned scope of `local_probe`. The session receives the provider's credential and the
variables of `executor.env_keys`, and loads no web tools. A container follows the
project's network rule, gets no web search key and its image is never pulled. A native
session uses the host's network, and its environment also holds the web search key
when internet access is on and the project uses one.

- `reason` is empty only when Pi finished its answer. Otherwise it is one closed
  word, for example `timeout`, `cancelled`, `image-missing`, `credential-missing`,
  `sign-in-required` or `runtime-error`.
- `session` is the `PiRpcResult` with redacted output and token usage, or None when
  Pi did not start. `output_bytes` bounds the output in memory (64 KiB to 1 MiB).
- `timeout` bounds the answer. `total_seconds` bounds setup and answer together; its
  last 10 seconds are kept free for cleanup. After a cancel or timeout Pi gets 2 seconds to
  abort and 2 to exit. The few commands that set up a native scope have their own limits.
  A ChatGPT token outlives this limit.
- `cancelled` is checked first, before every container setup command, before Pi starts
  and while it runs. A ChatGPT token request in progress ends first. Container cleanup
  ignores a cancel and a spent limit; each of its commands has 8 seconds.
- The environment is removed before the function returns. When the removal of a
  container or of its folder cannot be confirmed, `IsolationError` is raised; if both
  fail, it names the container. When a
  native scope or its folder cannot be released, the result is `runtime-error`
  with `released = False`, and the folder stays for inspection.
- The module needs no web dependencies. A web worker passes its own `cleanup` context.

The [model connection test](Component_Model_Connection.md) and the
[failure diagnosis](Component_Failure_Diagnosis.md) are built on this function.

`answer.final_json_object(output)` reads the output or `final_message` of a finished session and
returns its last assistant message as one JSON object. The whole message must be that
object, the session must have ended normally and no unreadable record may follow;
otherwise it raises `AnswerError`. The caller checks the fields.

## Private conversation contract

Canonical stage-attempt archive stems, `done-attempt-N` of the session that returns a closed AEGIS
task included, select `io/pi-conversation/session.jsonl`
with `--session` and its explicit `--session-dir`. Non-job probes retain
`--no-session`; no launch uses personal recent-session selection. The job-owned
binding receipt pins schema 1, host IO, backend cwd, Pi session ID, required-history
status and acknowledged ticket fingerprint. It contains no credentials.

`PiConversation` validates regular files and ancestry, rejects hardlinks and
reparse/symlink redirection, and streams strict current Pi schema-3 JSONL before
resume. Compaction requires a summary, finite nonnegative prior token count and
a kept-entry reference to an ancestor or to the compaction itself. It never
repairs or imports histories. Missing binding for an already
launched job, missing required history, foreign identity and corrupt records raise
`ExecutionRecoveryError` with explicit inspect/delete-job guidance. POSIX storage is private;
Windows inherits the existing account-owned job directory controls.

RPC checks `get_state` identity and a usage baseline before sending the prompt.
Those two startup checks share a 30-second window, bounded by any shorter stage
deadline and still cancellable. The final usage cross-check keeps its separate
five-second grace; startup does not extend implementation or shutdown limits.
Prompt acceptance makes history mandatory and saves the ticket fingerprint. Pi
owns transcript persistence and compaction; temporary native settings remain
separate and container/WSL targets use the existing IO bind mount.

## RPC completion, cancellation and usage

`run_pi_rpc` owns one process and one serialized stdin queue. It sends the initial
prompt, reads bounded complete events and completes on Pi's `agent_settled`.
Timeout/cancel sends abort, allows a bounded grace and then terminates the owned
process if necessary. The backend confirms process/container settlement before
another command. Exit 124 without the authoritative timeout flag is not a timeout.
Malformed protocol, invalid UTF-8, rejected commands or incomplete completion
cannot be treated as success.

Usage includes only new complete assistant turn reports from the current RPC
process. The final cumulative statistics cross-check subtracts the pre-prompt
baseline, so earlier stages are never re-counted. History is not requested or
replayed into attempt recordings. Usage includes input, output and
cache read/write tokens. Missing/partial evidence remains unavailable; an explicit
complete zero report remains reported. Pi's embedded costs are estimates, not
provider-reported billing, so `GateRun.cost_reported` remains false. The conductor
journals telemetry availability separately from numeric measurements.

The optional instruction handoff shares the existing queue and cancellation tick.
Live steer/follow_up is sent after initial prompt start. Matching command IDs and
successful acknowledgements confirm delivery; captured fallback instructions need
the matching prompt-start acknowledgement. Spawn, composition or outgoing
recording alone cannot mark an instruction delivered. Abort/timeout wins over
new delivery. See [Instructions](Component_Instructions.md).

## Retained files and live ownership

Current exchange lives in the run IO directory. Immutable launches use
`io/archive/<stage>-attempt-<n>-attempt1/`, with a collision suffix when needed.
Each archive retains gate description, `output.jsonl`, `stderr.log` and physical
launch metadata. Reused stems never overwrite accepted history.

For a valid stage-attempt stem and for `verify-attempt-N`, the launcher clears stale output, creates the
output file and publishes current `io/live.json` with random launch ID, planned
archive ID and start time. It holds the IO StateStore's agent-session kernel lock
through RPC and archive completion. The marker is removed on normal/exceptional
exit; a crash releases the lock. Marker presence, PID reuse or file mtime alone
cannot establish a live session. Non-job model/package probes do not advertise
job-session ownership.

Complete persisted records are flushed for live readers. Outgoing prompt,
steer and follow_up commands are recorded as adore_prompt with UTC adore_at and
instruction identity before dispatch. Pi's user echoes are omitted; other retained
complete records receive capture timestamps. These timestamps record observation,
not reconstructed earlier history.

Session stdout is literal bounded conversation evidence, including credentials
printed by an agent. Text/reasoning/tools are retained within the 16 MiB record
parse bound and 32 MiB total producer bound; deltas are omitted and oversized
records become explicit stubs/notices. Authorized web readers exclude system
messages and restrict structured costs by role. No missing earlier text is
recreated. See [Web jobs](Component_Web_Jobs.md).

Operational tails, stderr, questions, errors and normalized diagnostics have a
separate sanitized path. Known binding/package credentials and recognizable key
or Authorization values are masked there. Raw session records never become
operational tail content. Package-job retention does not rewrite the raw transcript.

Archival streams the literal recording with source size and stable file-identity
checks. Symlink/reparse/hardlinked files and unsafe archive parents are refused.
A required recording that disappeared is an archive failure, not permission to
substitute a sanitized tail as a conversation.

## Configuration, credentials and guard

`build_executor` creates `PiExecutor` with the selected provider/model, endpoint,
internet/search and thinking settings and the shared `PromptCatalog`. The native
server notice is always selected for native RPC. The offline notice applies to
internet-off container RPC; internet-on container RPC needs neither notice.
The fixed catalog is validated eagerly. See [Prompts](Component_Prompts.md).

Provider credentials enter only the explicitly bound launch environment.
ChatGPT subscription obtains a temporary access token through the trusted
server helper; refresh credentials never reach the executor's agent directory.
Token failure starts no Pi process and follows bounded conductor recovery.
Forge credentials are not injected. See [ChatGPT sign-in](Component_ChatGPT_Sign_In.md).

The native and image guard sources have identical policy text. The Pi extension
blocks publication commands in bash/PowerShell tools and refuses project trust.
This is defense in depth; native processes still have the service account's host
permissions. Container networking belongs to isolation, not the prompt or guard.

## Dependencies and validation coverage

Offline delivery includes the exact Node/Pi/web dependencies and search tools.
Online delivery omits this payload and uses the managed native installation after
separate host Node/npm setup and `pi install` with registry access.
Native jobs use the verified application-owned payload and bundled executable
directories. Container delivery images include fd/ripgrep in PATH, so an
internet-off Pi does not need a first-use tool download.

Pi 1.11.0, Node and web-extension pins are owned by `pi_installation.py` and the runtime
image assets under `04_Software/docker/`. The image verifier is
`02_Tools/build/verify_container_runtime.sh`. The launcher itself uses the shared
runner, execution target, state lock, prompt and instruction contracts.

Existing `04_Software/tests/test_executor.py`, `test_pi_rpc.py`, `test_one_shot.py`,
`test_pi_installation.py`, `test_native_chatgpt.py`, `test_web_executor_session.py`
and `test_shared_resources.py` cover injected launch/transport failures, bounded
usage, cancellation, credentials, literal archive safety and ownership. Current
captured RPC fixtures live in `04_Software/tests/fixtures/pi_rpc/` and are shared
with session/browser fixture consumers. They do not depend on planning documents.

## Limitations

Retained evidence is bounded; truncation is explicit. A job's private Pi
session is resumed across its stages; separate sessions and probes start without one.
A separate session with a read tool can still read files in the exchange folder,
the conversation file included; one with a shell could also write there. Raw conversations may contain sensitive agent output. RPC
acknowledgement proves instruction receipt, not completed implementation. Lifecycle,
publication authority and operator cleanup remain conductor responsibilities.
