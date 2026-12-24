# Component: Failure diagnosis

## Purpose and sources

`04_Software/adore/diagnosis.py` asks a model why a failed job failed and saves its checked
answer with the job. It only reads the job: it takes no lock, never changes `state.json` or the
journal and never touches the worktree, so Retry and Delete work while it runs. ADORE shows the
suggested steps and never performs one.

`adore/executor/answer.py` reads the final answer of a session as one JSON object and
`adore/redaction.py` masks recognizable credentials. Both are shared with other components.
[CLI](Component_CLI.md) owns the command `adore diagnose`. The
[conductor](Component_Orchestrator.md) marks the failures that deserve one, the
[project's worker](Component_Web_Worker.md#failure-diagnoses) starts the command for them, and
`adore/web/diagnosis_queue.py` tells the worker which job is next. The
[web API](Component_Web_API.md) serves the record and takes the requests of users.

## Public contract

```python
diagnose(config, store, run_id, runner, env_file, *,
         popen, cancelled, chatgpt_dir, cleanup) -> DiagnosisResult
recorded_failure(store, run_id) -> Failure | None
read_diagnosis(store, run_id) -> dict | None
is_current(record, failure) -> bool

automatic_diagnosis(config, code, failure_class="") -> bool     # conductor
awaits_diagnosis(store, run_id) -> Failure | None               # worker
begin_diagnosis(config, store, run_id) -> dict | None
close_diagnosis(store, run_id, record, reason) -> bool
time_limit(config) -> float
request_diagnosis(config, store, run_id) -> dict                # web API
```

`diagnose` reads the job, builds the evidence packet, runs one session with
[run_one_shot](Component_Executor_Launcher.md#one-prompt-outside-a-job) and saves the record.
It does not read `diagnosis.enabled`; the conductor, the worker and the web API do.
`DiagnosisResult` holds:

- `record`: the saved record, described below;
- `saved`: `saved`, `deleted` when the job no longer exists or was started again under the same
  name, or `superseded` when the job failed
  again and already has a diagnosis of that newer failure;
- `current`: whether the diagnosed failure is still the job's failure;
- `detail`: a safe explanation of an unavailable result. It is never saved.

`DiagnosisError` means that no model was asked and nothing was saved: an unknown job, no recorded
failure, a job that changed while its evidence was read, or a thinking level that the diagnosis
model does not support. `StateError` reports an unsafe run ID,
unreadable state or unavailable storage.

## The failure

A failure is the pair `{at, code}`: time and error code of the journal event that recorded it.
`recorded_failure` returns it only while the job's lifecycle is `failed`. It takes the last
`stage-failed`, `immediate-failure`, `failed` or `notification-blocked` event since the last
operator Retry whose code is the one in the job's outcome. A failed status comment afterwards has
another code and is skipped. A job reset or abandoned by an operator has no recorded failure.

The same code at another time is another failure. So a record saved before a Retry is recognized
as old by `is_current`, also when the job fails again in the same way.

## Automatic start and requests

`diagnosis.json` is the only state between the conductor, the worker, the job page and the
command. No other file or queue has to agree with it.

1. When a failure is recorded, the conductor asks `automatic_diagnosis`. If it agrees, the journal
   event of the failure gets the field `"diagnosis": true`. The switch counts at this moment, so
   turning it on later starts nothing for older failures.
2. `awaits_diagnosis` names the failure to the worker once no message about it waits for delivery
   and while no record of this failure exists. A message that was given up, because ticket and
   merge request are gone, ends the wait without a diagnosis.
3. `begin_diagnosis` saves `running` before the process starts. This record is the one automatic
   attempt: no worker starts another for the same failure, whatever became of the first.
4. `diagnose` replaces it with the result. If the process ends without one, `close_diagnosis`
   saves `timeout`, `cancelled` or `runtime-error`. It closes only the very record that
   `begin_diagnosis` returned: a request about a newer failure may stand there by then.

`automatic_diagnosis` refuses `MR_CLOSED`, `MR_DELETED`, `TICKET_CLOSED` and `TICKET_DELETED`, which
say everything, and a job that failed because its session ended with the `GateRun.failure` class
`sign-in`, `subscription`, `credential` or `rate-limit`, because the same provider cannot answer. A
job that runs into a budget right after such a session failed for the budget and is diagnosed.
Cancelled jobs and jobs that failed before the claim get no mark. A failure whose comment could not
be posted becomes `NOTIFICATION_DELIVERY` and keeps the decision of the failure it was about;
`NOTIFICATION_UNDELIVERABLE` is never diagnosed.

`request_diagnosis` saves `requested` for the current failure, with or without a mark, and replaces
an earlier result. `DiagnosisRefused` says `diagnosis_disabled`, `diagnosis_no_failure` or
`diagnosis_active`. The worker takes requests before failures that wait by themselves.

A project that was run by the command-line loop while the switch was on has marked failures. A web
worker that runs it later diagnoses each of them once, unless they were retried meanwhile.

## The record

`diagnosis.json` in the job's folder has the closed schema 1. [State Store](Component_State_Store.md)
writes it atomically, refuses more than 128 KiB and never recreates the folder of a deleted job.

| Field | Content |
|---|---|
| `schema` | `1` |
| `failure` | `{"at", "code"}` |
| `created_at` | UTC time when the result was ready, or when an open record was saved |
| `model` | Model ID that was asked |
| `status` | `requested` or `running` (`OPEN_STATUSES`), `completed` or `unavailable` |
| `reason` | One word of `REASONS` when unavailable, else empty |
| `usage` | `null` while open, when Pi did not start or `reason` is `cleanup-unconfirmed`, else `input`, `output`, `cache_read`, `cache_write`, `turns` and `complete` |
| `answer` | `null` unless completed, else `category`, `confidence`, `cause`, `evidence` and `next_steps` |

`REASONS` are the closed words of the one-shot run, plus `invalid-answer` and
`cleanup-unconfirmed`. The last one means that the removal of the temporary container, native
session or folder could not be confirmed: `IsolationError` for a container, `released = False` for
a native session. An answer that arrived is then not used, and `detail` says what remains.

A second diagnosis of the same failure replaces the first. A record of another shape is a
`StateError` that names the file to delete; it is never repaired. The usage stays in this record
and does not count toward the job's budgets or statistics.

## The answer

`final_json_object` accepts only a finished session whose last assistant message is, as a whole,
one JSON object without duplicate keys. Text around it, a code fence, an answer cut at the length
limit, or an unreadable record after that message raises `AnswerError`. It never searches prose.
It reads `final_message` of the session, not its `output`: there a mask can replace a word of the
closed lists, and Pi's closing records, which repeat the run, can push the answer out.

`check_answer` then requires exactly the five fields. `category`, `confidence` and each `action`
come from the closed lists `CATEGORIES`, `CONFIDENCES` and `ACTIONS`. `cause` has at most 2000
characters, an evidence item 500 and a step text 1000; each list has at most 10 items. Control
characters are refused. Known and recognizable credentials in an accepted answer are masked,
and those of the session itself, such as a ChatGPT token issued for it.

## The evidence packet

`evidence_packet` returns one line of JSON of at most 64 KiB (`PACKET_BYTES`), which the prompt
`diagnosis/question.md` carries as literal data. It holds only:

- `job`: stage, backend, image and model;
- `failure`: time, code, outcome and the last 10 failure history entries;
- `limits`: launches, active work, launch time and files, used against the limits in force now;
- `journal`: the last 40 events, each at most 4 KiB; they can hold the ticket's title and the
  agent's questions, while the ticket's description is never read;
- `session`: the last assistant message and the last tool error that the latest recording holds;
- `files`: names of changed files and of files in conflict, at most 100 each, with their totals.

Evidence that cannot be read is marked `"available": false`; the diagnosis continues without it.
When the packet is too large, the oldest journal events go first, then file names and history.

`_Cleaner` handles every text in this order: control and colour codes out, known credential values
masked, recognizable credentials masked, then the cut. Known values are those of the project's
secret file, of the provider, web search and forge variables and of the server's ChatGPT sign-in,
from 4 characters on, also as they appear inside JSON or a URL. Older ChatGPT tokens are
recognized by their form. A text whose key names a credential is masked whole; numbers stay, such
as token counts. The patterns take linear time, because no time limit covers this step.

## Invariants and failures

- The session always gets `NO_TOOLS`. `tools=None` would mean Pi's normal tools with a shell.
- A worker that stops ends its diagnosis as `cancelled` and lets it remove its container or native
  session. A worker that is killed cannot: its container `adore-diagnosis-*` can remain, and the
  next worker saves `cancelled` for the record.
- `diagnosis.timeout_seconds` limits the answer. Setup and answer together get 60 seconds more.
- `IsolationError` is never hidden behind a normal answer: it gives `cleanup-unconfirmed`.
- A credential that ADORE does not know and that has no recognizable form can remain in the
  packet. The packet goes to the project's own model provider.
- An empty model or thinking level means the project's own. A level that the chosen model does not
  support is refused, also when it comes from `[executor]`: by validation while the switch is on,
  and by `diagnose` always. With the switch off, Settings hides both fields, so validation must not
  block another change because of them. The offline catalog has no levels for a model it does not
  list, so such a model needs a project without a level.

## Dependencies and verification

[Config](Component_Config.md), [Prompts](Component_Prompts.md), [State Store](Component_State_Store.md),
[Isolation](Component_Isolation.md) (`changed_names`) and the one-shot launcher; no web dependency.

`tests/test_diagnosis.py`, `tests/test_diagnose_command.py` and `tests/test_final_answer.py` run
offline with the fake Pi of `tests/diagnosis_fakes.py`. `tests/test_diagnosis_start.py` covers the
mark, the queue and the worker, also with real processes (`tests/diagnosis_helper.py`);
`tests/test_web_diagnosis.py` covers the API; `web/tests/diagnosis.test.mjs` and
`web/e2e/jobDiagnosis.spec.ts` cover the page. A run against a real provider remains a manual
check.
