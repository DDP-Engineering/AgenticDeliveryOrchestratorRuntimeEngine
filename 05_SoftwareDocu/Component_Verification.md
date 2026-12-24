# Component: Verification of a candidate

## Purpose and sources

A second model session compares a finished Direct candidate with its ticket before it is presented
for approval or published. `04_Software/adore/verification.py` owns the question, the closed verdict,
the saved record and the texts. `04_Software/adore/orchestrator.py` owns the session, the budget and
what a verdict leads to. The question is `adore/prompts/verification/question.md`; the implementer
gets findings through `adore/prompts/recovery/verification-findings.md`.

AEGIS jobs are not verified. The job page shows no verdict yet. ADORE runs no repository tests and
the verifier cannot run any, so every text says so.

## Place in a Direct job

`_verify_candidate` runs at stage `validate`, after the target is integrated and the candidate
fingerprint, target commit and file count are stored, and before the job moves to `done`. Only then
the candidate is presented (`_present_for_approval`) or published (`_automatic_publication_ready`).
With `[verifier] enabled = false` nothing of this runs, and launches, evidence and texts are the same
as without the component. Settings are described in [Config](Component_Config.md).

| Result | Human approval on | Human approval off |
|---|---|---|
| `pass` | Present | Publish |
| `changes_requested`, a round and a launch left | Back to `build` with the findings | The same |
| `changes_requested` otherwise | Present, findings first | Stop with `VERIFICATION_REJECTED` |
| `not_completed` | Present, with the reason | Stop with `VERIFICATION_UNAVAILABLE` |

In both texts the verdict stands before the agent's summary. The summary is Markdown of the agent and
could otherwise hide or imitate a verdict below it. An unusable environment is no result of a
verification: it stops the job with `INFRASTRUCTURE_EXHAUSTED`, also with human approval on.

A stop keeps the worktree and the stage `validate` with the implementation completed. The provider's
failure class goes to `_diagnosis_mark`, so a refused sign-in, key or usage limit starts no
[failure diagnosis](Component_Failure_Diagnosis.md).

**Retry.** A saved verdict other than `not_completed` that still belongs to the candidate is used
again without a session. Without one, only the verification runs, not the implementation. When a
rejection stopped the job and its candidate is unchanged, Retry starts one more correction, also
beyond `max_rounds` and also when the target moved. When the budget allows no launch, the job stops
with `BUDGET_EXHAUSTED` and keeps the candidate and its verdict. When a person changed the candidate
since, it is verified instead. Human approval turned on before Retry presents the candidate with the
saved verdict.

## Session

`_launch_verifier` starts a [separate session](Component_Executor_Launcher.md#separate-sessions) in
the job's environment: `READ_ONLY_TOOLS`, the verifier's model and level, `timeout_seconds`, archive
`verify-attempt-N`. It is outside the job's conversation, loads no web tools and no context files.

- The question holds one line of JSON: ticket number, title and description, the complete list of
  changed files with Git's status letter, the implementer's report, and the path of the diff.
- `WorktreeManager.candidate_changes` reads list and diff from the committed candidate. Substituted
  Git objects (`git replace`), diff programs and ignored submodules do not change them. A
  `.gitattributes` file can still mark a file as binary; it then is in the list without its diff.
- The diff is `verify.diff` in the exchange folder, at most 1 MiB. A longer one ends at a complete
  line and a mark, and the question says so. The file is written with `write_agent_file` and removed
  after the session.
- `network` and `rate-limit` errors get one more session, after the first delay of
  `[recovery] retry_backoff_seconds`, when the budget allows it.
- A cancel or handoff request that arrived during the session wins over its answer.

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

`REASONS` holds `timeout`, `launch-budget`, `budget`, `changed`, `invalid-answer`, `session-failed` and the classes
of `GateRun.failure`: `subscription`, `sign-in`, `model`, `credential`, `rate-limit`, `network` and
`provider`.

Two more keys can stand in the evidence. `verification_round` counts the corrections, and
`verification_findings` (`summary`, `findings`) holds what the implementer has yet to deal with. It is
removed when an implementation attempt ends well. Both are absent in a job without a correction.

| Journal event | Fields |
|---|---|
| `verification-result` | The record |
| `verification-correction` | `fingerprint` of the rejected candidate, `round` that starts |
| `verification-discarded` | The record of a void result, about the candidate before the change |

## Interface

- `saved_record(evidence)` returns the checked record, whichever candidate it is about, or None.
- `current_record(evidence, fingerprint, target)` returns it only for exactly this candidate.
- `valid_evidence(evidence)` is false when the verification part is not as ADORE writes it.
- `corrections_made`, `begin_correction`, `lasting_evidence`, `close_findings` and
  `correction_prompt` keep the rounds and the open findings.
- `verdict_text(record, limit)` is the text for comments, PR/MR and failures.

## Invariants and failures

- A verdict is bound to fingerprint and target commit. Both are read again after the session; when
  one changed or a file appeared, the verdict is void and the new state is integrated.
- After that a moved target leads to a new verification. With the same target, something in the job
  itself changed the candidate: the result is `not_completed` with reason `changed`, without another
  session. A process of the implementer could otherwise void every rejection until one session
  passes. A person can ask for a new verification with Retry.
  A verdict that lets a candidate go on or that is shown goes through `current_record`. Only the
  correction after Retry compares the candidate with the target of the verdict itself.
- Automatic publication needs a `pass` for the current candidate, also after a restart, a moved
  target or a changed setting. Otherwise the job is conducted again. A damaged record is
  `PUBLICATION_EVIDENCE_INVALID`.
- A verdict never replaces the human approval and is no condition of it: a candidate presented before
  the option was turned on can still be approved. Publication starts no session.
- A verdict can only add a stop. Malformed answers, limits and provider errors never count as passed.
- Ticket, diff, report and answer are untrusted. Input is JSON data. Texts of the model are masked,
  limited, and shown as an indented literal block in which no marker, mention or forge command takes
  effect.
- A review revision or a pipeline repair starts the count of corrections again. A dropped approval
  keeps it.

The verifier shares the job's container or native account with everything that the implementer left
there. It reads the files, but a left-over process or a changed tool could disturb it. Its search
tools skip ignored files, and a `.gitattributes` file can hide a diff; the question therefore names
the list of changed files as complete.

## Dependencies and verification

`executor/answer.py`, `executor/base.py`, `redaction.py`, `prompts.py` and the conductor. Offline proof:
`tests/test_verification.py` (effects in both approval modes, rounds, binding, budget, Retry, cancel,
question, verdict and texts), `tests/test_pi_rpc.py` (final message, session arguments),
`tests/test_web_jobs.py` (a verified job stays readable). No test asks a real model.
