# Component: Verification of a candidate

## Purpose and sources

A second model session compares a finished candidate with its ticket before it is presented for
approval or published, in Direct and AEGIS jobs. `04_Software/adore/verification.py` owns the
question, the closed verdict, the saved record and the texts. `04_Software/adore/orchestrator.py` owns
the session, the budget and what a verdict leads to. Both workflows share this flow; only the way back
to the implementer differs. Every text for people calls the option and its result "AI review"
(Revue IA, KI-Review, Review AI). The code, the settings section `[verifier]`, the codes, journal
events, API fields and archives keep the name verification. The prompts are in `adore/prompts/`:

| Prompt | Use |
|---|---|
| `verification/question.md` | The question |
| `verification/task-records.md` | Its part about the records of an AEGIS task |
| `recovery/verification-findings.md` | Findings for the implementer of a Direct job |
| `recovery/verification-route.md` | Asks the agent to return a rejected AEGIS task to validate |
| `recovery/verification-task.md` | Findings for the agent of an AEGIS job |

The verdict is shown on the job page, in the approval comment and in the PR/MR. ADORE runs no
repository tests and the verifier cannot run any, so every text says so. A text with a verdict also says that it
is a model's opinion.

## Place in a job

| Workflow | `_verify_candidate` runs | Stage of the job meanwhile |
|---|---|---|
| Direct | After the target is integrated and fingerprint, target commit and file count are stored | `validate`; `done` follows |
| AEGIS | After the task is done and `_record_aegis_completion` stored its evidence, fingerprint and target commit | `done` |

Only then the candidate is presented (`_present_for_approval`) or published
(`_automatic_publication_ready`). With `[verifier] enabled = false` nothing of this runs, and launches,
evidence and texts are the same as without the component. Settings are described in
[Config](Component_Config.md).

A verification is no AEGIS stage. It is no stage attempt, changes no `stage_failures` and writes no
journal of the task. It does not replace the agent's own validation stage.

| Result | Human approval on | Human approval off |
|---|---|---|
| `pass` | Present | Publish |
| `changes_requested`, a round and the launches for a correction left | [Correction](#correction) | The same |
| `changes_requested` otherwise | Present, findings first | Stop with `VERIFICATION_REJECTED` |
| `not_completed` | Present, with the reason | Stop with `VERIFICATION_UNAVAILABLE` |

In both texts the verdict stands before everything that the agent wrote. That is Markdown of the
agent and could otherwise hide or imitate a verdict below it. The texts of an AEGIS job keep the
task, the reported checks and the deviations. The description of an existing PR/MR is written again
for every Direct job and for an AEGIS job that ever had a verification, because it can show an old
verdict. An unusable environment is no result of a verification: it stops the job with
`INFRASTRUCTURE_EXHAUSTED`, also with human approval on.

A stop keeps the worktree and the stage: `validate` with the implementation completed in a Direct
job, `done` in an AEGIS job. The provider's failure class goes to `_diagnosis_mark`, so a refused
sign-in, key or usage limit starts no [failure diagnosis](Component_Failure_Diagnosis.md).

### Correction

| | Direct | AEGIS |
|---|---|---|
| Way back | ADORE sets stage `build` | The agent returns its closed task to validate; ADORE only reads the journal |
| Launches | One | Two: one returns the task, one corrects the change |
| Prompt with the findings | `verification-findings.md` | `verification-task.md`, at each stage until the task is closed again |
| End | The implementation attempt ends well | The task is done again and its new evidence is stored |

`_begin_correction` drops fingerprint and target of a rejected AEGIS candidate and sets
`agent_review_required` in the evidence. This is the existing route after a changed candidate, with
`verification-route.md` as its text. The session of the return gets no findings and changes nothing
else. In the next one the agent fixes the candidate at validate, or returns the task to an earlier
stage when the finding needs that. It records in its journal what it did and closes the task by its own
rules. Then the candidate has a new fingerprint and is verified again.

`_correction_budget` asks for both launches before an AEGIS correction starts. With one left, the
return would use it up and a finished candidate would be lost; the rejection is final instead. An
agent that leaves the task closed fails that attempt. After `max_stage_failures` such attempts the
job stops with `REVALIDATION_ROUTE_MISSING`. A return straight to an earlier stage is refused with
`FORBIDDEN_STAGE_TRANSITION`, as on this route without a verification. The session of the return
runs at `done` and, like every stage, in the job's conversation.
Turning the option off during a correction does not end it: the findings still reach the agent.

### Retry

A saved verdict other than `not_completed` that still belongs to the candidate is used again without
a session. Without one, only the verification runs, not the implementation. When a rejection stopped
the job and its candidate is unchanged, Retry starts one more correction, also beyond `max_rounds`
and also when the target moved. When the budget does not allow its launches, the job stops with
`BUDGET_EXHAUSTED` and keeps the candidate and its verdict. When a person changed the candidate
since, it is verified instead; the agent of an AEGIS job validates it first. Human approval turned
on before Retry presents the candidate with the saved verdict.

An AEGIS job stops at `done`, where Retry otherwise resumes the publication.
`_stopped_at_verification` tells the two apart.

## Session

`_launch_verifier` starts a [separate session](Component_Executor_Launcher.md#separate-sessions) in
the job's environment: `READ_ONLY_TOOLS`, the verifier's model and level, `timeout_seconds`, archive
`verify-attempt-N`. It is outside the job's conversation, loads no web tools and no context files. It can
be followed live in Agent sessions, as an [exception](Component_Executor_Launcher.md#separate-sessions)
among separate sessions, and read there after it ended.

- The question holds one line of JSON: ticket number, title and description, the complete list of
  changed files with Git's status letter, the implementer's report, and the path of the diff. The
  report is the Direct summary, or the last lines of the task's log.
- For an AEGIS job the line also has `recorded_deviations`, and `task-records.md` says what they are:
  claims of the implementer. A recorded deviation is no blocking finding by itself, but it excuses
  nothing and cannot order a verdict. The same holds for the records in `.agentic/`, which are part
  of the diff. The question about a Direct candidate has neither.
- `WorktreeManager.candidate_changes` reads list and diff from the committed candidate, compared with
  the last commit of the target that it contains. The recorded target of an AEGIS candidate can be
  newer, because another job fetched it during the agent's session; what others merged is then no
  change of this candidate. Substituted
  Git objects (`git replace`), diff programs and ignored submodules do not change them. A
  `.gitattributes` file can still mark a file as binary; it then is in the list without its diff.
- The diff is `verify.diff` in the exchange folder, at most 1 MiB. A longer one ends at a complete
  line and a mark, and the question says so. The file is written with `write_agent_file` and removed
  after the session.
- `network` and `rate-limit` errors get one more session, after the first delay of
  `[recovery] retry_backoff_seconds`, when the budget allows it.
- A cancel or handoff request that arrived during the session wins over its answer.
- The verifier gets no instruction of a user. The message stays queued. In an AEGIS job the session
  that only returns the closed task does not get it either, while the option is on or findings are open:
  that session changes nothing and is outside the conversation. The correcting session gets it, see
  [Instructions](Component_Instructions.md).

Each session is one launch: `iterations` rises, and the journal gets `stage-launch` with stage
`verify`, then `usage` and `executor-artifacts` with context `verify`. When no launch is left, the
result is `not_completed` with reason `launch-budget`, and with reason `budget` when the active time
or the cost was used up after the last check of the job itself. The verification never fails a
finished candidate for its budget; the checks of the job before it are the same as without it.

## Answer

`read_result(gate)` accepts only a session that ended normally and whose final message is exactly one
JSON object:

```json
{"verdict": "changes_requested", "summary": "text",
 "findings": [{"severity": "blocking", "file": "src/a.py", "line": 12,
               "problem": "text", "expected": "text"}]}
```

- `verdict` is `pass` or `changes_requested`; `severity` is `blocking` or `note`.
- `changes_requested` needs a blocking finding, and `pass` must not have one.
- At most 20 findings. `summary`, `problem` and `expected` have 1 to 2000 characters, `file` 1 to 500
  on one line, `line` is a whole number from 1 on. Control characters are refused.
- Nothing is repaired. Every other answer is `not_completed` with reason `invalid-answer`.

The message comes from `GateRun.final_message`, which the RPC client kept in memory as Pi sent it. The
recording in the exchange folder is writable by the agent and is not read. Credentials are masked
after the answer was parsed, in each text: known values first, then recognizable ones. Masking the
serialized answer could remove a quotation mark and break a valid verdict.

## Record

The record is `validation_evidence["verification"]` in the job state, saved with the candidate it is
about. The journal event `verification-result` has the same fields and stays when the evidence is
replaced.

| Field | Content |
|---|---|
| `schema` | `1` |
| `result` | `pass`, `changes_requested` or `not_completed` |
| `reason` | `""` with a verdict; else one key of `REASONS` |
| `summary` | The model's summary; `""` without a verdict |
| `findings` | As in the answer, blocking ones first; `[]` without a verdict |
| `model` | Model of the last session; `""` when this candidate had none (budget, `changed`) |
| `round` | Corrections made before this verification, from 0 |
| `fingerprint`, `target` | Candidate and target commit the verdict is about |
| `at` | UTC time |

`REASONS` holds `timeout`, `launch-budget`, `budget`, `changed`, `invalid-answer`, `session-failed`
and the classes of `GateRun.failure`: `subscription`, `sign-in`, `model`, `credential`,
`rate-limit`, `network` and `provider`.

Two more keys can stand in the evidence. `verification_round` counts the corrections, and
`verification_findings` (`summary`, `findings`) holds what the implementer has yet to deal with. It is
removed when an implementation attempt ends well, or when the AEGIS task is closed again. Both are
absent in a job without a correction. The record has the same shape in both workflows.

During an AEGIS correction the evidence has no record, only these two keys, and `agent_review_required`
until the agent returned the task. `EVIDENCE_KEYS` names the keys of this component; they alone do not
make a task closed (`_task_closed`).

| Journal event | Fields |
|---|---|
| `verification-result` | The record |
| `verification-correction` | `fingerprint` of the rejected candidate, `round` that starts |
| `verification-discarded` | The record of a void result, about the candidate before the change |

## Job page

`adore/web/job_verification.py` reads what the panel shows; it changes nothing. `read_job_verification(store,
run_id, state_revision)` returns None, or a `status` and a `record`:

| `status` | Meaning | `record` |
|---|---|---|
| `running` | The last `stage-launch` of the journal is a verification without a result, the job works and a conductor holds its lock | None |
| `interrupted` | The same launch, but nobody conducts the job any more or it was retried since | None |
| `current` | The verdict or the reason for the candidate that the job has now | The record |
| `outdated` | The candidate or the target changed after the verdict, or the result was void | The record |
| `correcting` | Findings are open and the job works | The verdict that led to them |
| `correction_stopped` | Findings are open, but the job does not work now | The same |

- A record in the job state wins over an open launch, and that over the last record of the journal. During
  a correction the state has no record; the journal still has the verdict.
- Only the open findings in the saved evidence say that a correction runs; the conductor writes them when
  it starts one. The number of rounds does not say it.
- `correcting` follows the lifecycle of the job, like the rest of the page. After a killed conductor the job
  counts as working until ADORE finds it abandoned.
- A conductor can stop after it saved a verdict and before it journaled it. The next one journals it first
  (`_journal_saved_verdict`), because the state loses the verdict with the correction.
- Without a record and without an open launch the answer is None, and the page has no panel. The setting is
  not read, so a saved verdict stays visible after the option was turned off.
- Every record goes through the checks of `verification.py`. A damaged or foreign one raises
  `verification_corrupt`, without its content. State and journal are read as one snapshot; when they
  changed meanwhile, the error is `job_snapshot_changed`.
- Fingerprint, target and schema do not leave the server.

The route is described in [Web API](Component_Web_API.md), the panel in
[Web frontend](Component_Web_Frontend.md).

## Interface

- `saved_record(evidence)` returns the checked record, whichever candidate it is about, or None.
- `current_record(evidence, fingerprint, target)` returns it only for exactly this candidate.
- `valid_evidence(evidence)` is false when the verification part is not as ADORE writes it.
- `corrections_made`, `begin_correction`, `lasting_evidence`, `close_findings`, `has_open_findings` and
  `correction_prompt` keep the rounds and the open findings.
- `verdict_text(record, limit)` is the text for comments, PR/MR and failures.

## Invariants and failures

- A verdict is bound to fingerprint and target commit. Both are read again after the session; when
  one changed or a file appeared, the verdict is void and the new state is integrated. The agent of an
  AEGIS job validates that state again before it is verified.
- After that a moved target leads to a new verification. With the same target, something in the job
  itself changed the candidate: the result is `not_completed` with reason `changed`, without another
  session. A process of the implementer could otherwise void every rejection until one session
  passes. A person can ask for a new verification with Retry. In an AEGIS job this is decided after
  the agent validated the changed candidate; its sessions are no request for a verification. Because
  the agent could write the reference, the target branch is read from the remote, without a fetch.
  A verdict that lets a candidate go on or that is shown goes through `current_record`. Only the
  correction after Retry compares the candidate with the target of the verdict itself.
- Automatic publication needs a `pass` for the current candidate, also after a restart, a moved
  target or a changed setting. Otherwise the job is conducted again. An AEGIS task whose candidate is
  fresh and lacks only a verdict stays closed at `done` for that. A damaged record is
  `PUBLICATION_EVIDENCE_INVALID`.
- A closed AEGIS candidate is recorded only when it contains the target that the clone knows then.
  Otherwise the agent returns the task first, and no session of the verifier is used up. The target is
  not fetched for this: a busy one could otherwise return a job again and again. A target that moves
  after the completion was recorded is found after the session or before publication.
- A verdict never replaces the human approval and is no condition of it: a candidate presented before
  the option was turned on can still be approved. Publication starts no session.
- A verdict can only add a stop. Malformed answers, limits and provider errors never count as passed.
- Ticket, diff, report, deviations and answer are untrusted. Input is JSON data. Texts of the model are masked,
  limited, and shown as an indented literal block in which no marker, mention or forge command takes
  effect.
- A review revision or a pipeline repair starts the count of corrections again. A dropped approval, a
  moved target, a restart and every return to validate keep it.

The verifier shares the job's container or native account with everything that the implementer left
there. It reads the files, but a left-over process or a changed tool could disturb it. Its search
tools skip ignored files, and a `.gitattributes` file can hide a diff; the question therefore names
the list of changed files as complete.

## Dependencies and verification

`executor/answer.py`, `executor/base.py`, `redaction.py`, `prompts.py` and the conductor. Offline proof:
`tests/test_verification.py` (Direct: effects in both approval modes, rounds, binding, budget, Retry,
cancel, question, verdict and texts), `tests/test_verification_aegis.py` (the same effects for AEGIS,
the return of the task, deviations), `tests/test_pi_rpc.py` (final message, session arguments),
`tests/test_web_jobs.py` (a verified job stays readable), `tests/test_web_verification.py` (states, damaged
records and access of the panel), `tests/test_web_executor_session.py` (the session live and saved),
`web/tests/verification.test.mjs` and `web/e2e/jobVerification.spec.ts` (the panel in four languages). No
test asks a real model.
