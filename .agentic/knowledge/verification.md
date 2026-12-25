# Verification of a candidate

## Routing

Use this page for the second model that checks a finished candidate before approval or publication:
`[verifier]`, the verdict, its record and `VERIFICATION_*` failures. Start at
`04_Software/adore/verification.py` and `orchestrator.py::_verify_candidate`; verify with
`04_Software/tests/test_verification.py` (Direct) and `test_verification_aegis.py`. Session flags belong to `executor-launcher.md`, the table to
`config.md`, the diff to `isolation.md` and the Settings rows to `web-interface.md`.

## Purpose and boundaries

The conductor asks, `verification.py` judges the answer. A verdict can only add a stop; it never
replaces human approval or a freshness check. Direct and AEGIS jobs share one flow; only the way back
differs. ADORE never edits the AEGIS journal. No repository tests run.

## Invariants

- Texts for people say AI review (Revue IA, KI-Review, Review AI); code, keys, codes, events and archives
  say verification or verifier.
- Off means the same launches, evidence and texts as without the component.
- A verdict that authorizes or is shown goes through `current_record(evidence, fingerprint, target)`.
- The answer comes from `GateRun.final_message`, never from the agent-writable recording. Parse first,
  then mask each text: redaction of serialized JSON breaks valid answers.
- After a void result only a moved target starts another session; a candidate that changed by itself
  is `not_completed` (`changed`), so nothing in the job can ask until a session passes.
- The verdict stands before what the agent wrote, which is raw Markdown of the agent.
- An AEGIS job is verified at `done`. Its correction takes two launches: the agent returns the task
  (`agent_review_required`), then corrects it. It starts only with both launches left.
- The round count survives every return to validate, a restart and a moved target. `EVIDENCE_KEYS`
  alone do not make a task closed; use `_task_closed`, not the truth value of the evidence.
- Only `not_completed` with a closed reason describes a failure; nothing is repaired or guessed.
- The session gets `READ_ONLY_TOOLS`, `--no-context-files` and all input as one JSON line.
- Each session is a launch of the job, journal stage and context `verify`.
- Records are part of `validation_evidence`; the stored job-state format has no new field.
- The page derives its state from state and journal (`web/job_verification.py`): "running" needs an open
  launch and a held run lock, "correcting" needs open findings. A reused verdict is journaled first.
- An instruction never reaches the verifier nor, while it is on or findings are open, the session that
  returns the AEGIS task; it stays queued for the correcting session.

## Change map

| Change requested | Start with | Focused verification |
|---|---|---|
| Effects of a verdict, rounds, Retry | `_verify_candidate`, `_begin_correction`, `_correct_stopped_candidate`, `_stopped_at_verification` | effects, round and Retry cases |
| Session, repeat, budget | `_run_verification`, `_launch_verifier` | network, budget, cancel cases |
| Answer fields or limits | `check_verdict`, `prompts/verification/question.md` | verdict cases, `test_prompts.py` |
| Record or binding | `new_record`, `_check_record`, `valid_evidence`, `_changed_by_itself` | binding and damaged-record cases |
| Texts | `verdict_text`, `_verdict_lead` | literal-text and size cases |
| Job page tolerance | `web/jobs.py::_event_stage`, `_job_history` | `test_web_jobs.py` verified job |
| Panel states and record check | `web/job_verification.py`, `JobVerification.tsx`, `verificationCopy.ts` | `test_web_verification.py`, `verification.test.mjs`, `jobVerification.spec.ts` |

## Key behaviors

- `REQ-FUNC-9826527e`, `REQ-FUNC-2c40fbb5` - one separate session; nothing changes while off.
- `REQ-FUNC-afbb41c5`, `REQ-FUNC-a3e462aa`, `REQ-FUNC-b471f358`, `REQ-FUNC-4b09f86c` - pass,
  correction, final rejection with and without approval.
- `REQ-REL-393a64ac`, `REQ-REL-cd0b522c`, `REQ-REL-1e453f5b`, `REQ-REL-203ef3b1` - not completed, one
  repeat, launch budget.
- `REQ-REL-99187b84`, `REQ-REL-feaf43ab` - Retry and cancel.
- `REQ-FUNC-1361c7a5`, `REQ-REL-276f6aad`, `REQ-REL-e6fb7a3c`, `REQ-REL-25c9a272` - return of a rejected
  AEGIS task, its two launches, the lasting count, a task that is not returned.
- `REQ-SEC-aa7d3fd9`, `REQ-UX-8bbf33e9` - deviations are claims; a refreshed PR/MR description.
- `REQ-SEC-b6fc2422`, `REQ-SEC-12d4d7e8`, `REQ-SEC-55436df8`, `REQ-SEC-eb84c20f`, `REQ-SEC-80445dfa` -
  strict answer, binding, input as data, trusted source, literal texts.
- `REQ-DATA-bb52f67f`, `REQ-UX-a4d7fecf` - usage and record; the job page stays readable.
- `REQ-UX-98dadfd5`, `REQ-UX-1b0de242`, `REQ-UX-cace6f88`, `REQ-UX-7084fb4b`, `REQ-UX-4f74f98e`,
  `REQ-REL-0bfcab4b` - panel states, correction, earlier candidate, hint, absence, abandoned launch.
- `REQ-SEC-f7638763`, `REQ-SEC-f5ddeaf0`, `REQ-SEC-afabae00` - damaged record, access, inactive text.
- `REQ-FUNC-8ddf1f18`, `REQ-FUNC-6c209290`, `REQ-UX-3fabf199`, `REQ-UX-7b0b4db6`, `REQ-UX-2cdbd4c2` - session
  type, held messages, note, undelivered message, help.

## Files

- `04_Software/adore/verification.py`, `04_Software/adore/prompts/verification/`,
  `04_Software/adore/prompts/recovery/verification-{findings,route,task}.md`.
- `04_Software/adore/web/job_verification.py`, `04_Software/web/src/JobVerification.tsx`.
- `05_SoftwareDocu/Component_Verification.md` - record format and detailed contract.
