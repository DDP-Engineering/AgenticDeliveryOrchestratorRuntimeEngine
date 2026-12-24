# Failure diagnosis

## Routing

Use this page for `adore diagnose`, its automatic start, Diagnose again, `diagnosis.json`, the
evidence packet of a failed job, the closed answer of the model, and masking of credentials in
free text (`redact_text`). Start at
`04_Software/adore/diagnosis.py`; verify with `04_Software/tests/test_diagnosis.py`. The temporary
session belongs to `executor-launcher.md` (`run_one_shot`), the `[diagnosis]` table to `config.md`,
the file storage to `state-store.md` and the Settings rows to `web-interface.md`.

## Purpose and boundaries

A diagnosis reads one failed job, asks the project's provider one question without tools and saves
the checked answer beside the job state. It is a reader of the job: the conductor keeps lifecycle,
locks and recovery. The suggested steps are shown and performed by people.

## Public interface

- `diagnose(config, store, run_id, runner, env_file, *, popen, cancelled, chatgpt_dir, cleanup)
  -> DiagnosisResult(record, saved, current, detail)`; `DiagnosisError` when no model was asked.
- `recorded_failure(store, run_id) -> Failure(at, code) | None`, `read_diagnosis(store, run_id)`
  and `is_current(record, failure)` serve readers of a saved result.
- `executor/answer.py::final_json_object(output) -> dict` reads the final message of a finished
  session as one strict JSON object; `AnswerError` refuses everything else.
- `redaction.py::redact_text(value)` masks recognizable credentials.

- `automatic_diagnosis(config, code, failure_class)` is the conductor's decision when a failure is
  recorded; `awaits_diagnosis`, `begin_diagnosis`, `close_diagnosis` and `time_limit` serve the
  worker; `request_diagnosis` serves the web API and raises `DiagnosisRefused(code)`.
- `web/diagnosis_queue.py::DiagnosisQueue.next(store, config, run_ids, owned)` names the next job.

The record fields are in `05_SoftwareDocu/Component_Failure_Diagnosis.md`.

## Invariants

- No lock is taken and `state.json`, the journal and the worktree stay unchanged.
- The session always gets `NO_TOOLS`, because `tools=None` means Pi's normal tools with a shell.
- Texts are cleaned in one order: control characters, known values, patterns, then the cut.
- Evidence is literal data in the prompt; the answer passes closed lists and length limits.
- A failure is identified by time and code, so the same code after a Retry is another failure.
- An environment that stays gives `cleanup-unconfirmed`, also when an answer arrived: a container
  raises `IsolationError`, a native session returns `released = False`.
- Building the packet has no time limit, so every masking pattern must take linear time.
- `created_at` tells a job from one started again under the same run ID.
- The module works without the web extra.
- `diagnosis.json` is the only state between conductor, worker, page and command. `running` is saved
  before the process starts and is the one automatic attempt; no other marker or queue exists.
- The mark `"diagnosis": true` is written only into the journal event, not into `failure_history`,
  and only while the switch is on. So the switch counts when the job fails, not later.

## Change map

| Change requested | Start with | Focused verification |
|---|---|---|
| Evidence, size or masking | `evidence_packet`, `_fit`, `_Cleaner` | `test_diagnosis.py` packet and credential cases |
| Answer fields, lists or limits | `check_answer`, `prompts/diagnosis/question.md` | `test_diagnosis.py`, `test_final_answer.py` |
| Which failure a record belongs to | `_snapshot`, `is_current` | `test_diagnosis.py` failure and Retry cases |
| Which failures start one | `automatic_diagnosis`, `orchestrator.py::_diagnosis_mark` | `test_diagnosis_start.py` excluded cases |
| Order, one attempt, abandoned records | `web/diagnosis_queue.py` | `test_diagnosis_start.py` |
| Process, limits and stop | `web/supervisor.py::_diagnose_next`, `web/processes.py::follow_owner` | `test_diagnosis_start.py`, `test_web_supervisor.py` |
| API and page | `web/app.py::diagnosis_view`, `JobDiagnosis.tsx` | `test_web_diagnosis.py`, `diagnosis.test.mjs`, `jobDiagnosis.spec.ts` |
| Command output and exit code | `cli.py::_cmd_diagnose` | `test_diagnose_command.py` |

## Key behaviors

- `REQ-FUNC-20fbaf2a`, `REQ-FUNC-57083bb4` - one question by hand, also while the switch is off.
- `REQ-FUNC-99377253` - a job without a recorded failure costs no model request.
- `REQ-REL-33c0d812`, `REQ-REL-b124ac5a` - an unavailable result is saved with its closed reason.
- `REQ-SEC-3a52398f` - only the exact JSON answer is accepted.
- `REQ-REL-37571bb4`, `REQ-REL-23b91b82` - Retry and Delete stay possible at any moment.
- `REQ-DATA-fc0f5a8a`, `REQ-DATA-8b56d889` - results are bound to one failure and replaced in order.
- `REQ-SEC-b00b9df2`, `REQ-NFR-d23a18cf`, `REQ-FUNC-7fd22e70`, `REQ-REL-27a3fa20` - content, masking
  and size of the packet, also with evidence missing.
- `REQ-DATA-ef2915a3` - tokens are recorded only in the diagnosis.
- `REQ-FUNC-ec34ee6b`, `REQ-FUNC-e0c67690`, `REQ-FUNC-ef23db5b`, `REQ-FUNC-583544f1` - which failures
  the worker diagnoses by itself.
- `REQ-REL-e10b3ea9`, `REQ-REL-ad87976f` - one attempt per failure, always with an end.
- `REQ-FUNC-61fd5d3c`, `REQ-FUNC-3c2d34c1`, `REQ-REL-15f9deca` - outside the job slots, one per
  project, ended with its worker.
- `REQ-FUNC-5ec3b571`, `REQ-FUNC-268ab3b9`, `REQ-SEC-f768eca6`, `REQ-SEC-fbf4faa2` - requests, their
  refusals and access.
- `REQ-UX-3406d031`, `REQ-UX-c1f70373`, `REQ-SEC-c88fa672`, `REQ-UX-b93be9db` - panel, old results,
  plain text and help.
- `REQ-FUNC-c41680cd` - an empty model or level means the project's own.

## Files

- `04_Software/adore/diagnosis.py` - evidence, question, answer check and record.
- `04_Software/adore/executor/answer.py` - strict final answer of a session.
- `04_Software/adore/redaction.py` - credential patterns, shared with the web job views.
- `04_Software/adore/prompts/diagnosis/question.md` - the question.
- `04_Software/adore/web/diagnosis_queue.py` - the next job of a project's worker.
- `04_Software/web/src/JobDiagnosis.tsx`, `diagnosisModel.ts`, `diagnosisCopy.ts` - the panel.
- `04_Software/tests/test_diagnosis.py`, `test_diagnose_command.py`, `test_final_answer.py`,
  `diagnosis_fakes.py` - offline proof with a fake Pi.
- `04_Software/tests/test_diagnosis_start.py`, `diagnosis_helper.py`, `test_web_diagnosis.py` -
  mark, queue, worker processes and API.
- `05_SoftwareDocu/Component_Failure_Diagnosis.md` - detailed contract.
