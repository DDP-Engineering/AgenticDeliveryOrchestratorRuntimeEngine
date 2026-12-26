# Verification (AI review of a published version)

## Routing

Use this page for the second model that reviews each published version on its open MR/PR: `[verifier]`, the
verdict, its record and comment, and corrections after it. Start at `04_Software/adore/verification.py` and
`orchestrator.py::_reconcile_review`; verify with `04_Software/tests/test_verification.py` (both workflows) and
`test_verification_aegis.py`. Session flags belong to `executor-launcher.md`, the table to `config.md`, the diff to
`isolation.md` and the Settings rows to `web-interface.md`.

## Purpose and boundaries

One developer implements and opens the MR/PR, another reviews it there; this is the second one. A verdict is
advice. It never delays approval or publication and never ends, closes, approves or merges. No repository tests run.

## Invariants

- Texts for people say AI review (Revue IA, KI-Review, Review AI); code, keys, codes, events and archives
  say verification or verifier.
- Off means the same launches, evidence and texts as without the component.
- The journal is the only record (`last_review`); the job state has no field for it. The lifecycle stays `in-review`.
- `verification-started` is journaled before anything is paid for. Each published version gets one review, whatever
  becomes of it; an interrupted one is recorded and not repeated.
- The comment is posted before its result leads to anything, except for a person's label. `_post_once` finds it by
  its marker with a hash of the record.
- After a session the poll starts again from the forge, so people win.
- A round is unchanged when `published` in its event `revision-task-created` is the fingerprint that is published now
  (`left_unchanged`; `unchanged_round` until people are told). Do not decide it in `_enter_review`: Retry passes there with a published version. The page
  state `unchanged` and the comment share `findings_open`.
- A failed pipeline starts no repair while `left_unchanged` is true. Do not derive that from `pipeline_reported`: it is
  cleared at each round, and `running` in between makes the same failure new. A correction overrides it. `_post_once` returns the comment that stands on
  the MR/PR; decide what people know from that text, not from the text of this poll.
- One limit for people, pipelines and AI reviews: `review.max_review_rounds`. `follow_up` is decided once.
- A correction, and after a review a pipeline repair, starts only with launches for a whole round
  (`_revision_affordable`): one in a Direct job, five in an AEGIS job.
- `docker stop` of a missing container and of a dead runtime look alike, so `_stop_environment` is bounded.
- The job is in review during a session; `StateStore.save(run, worked=True)` counts its time as work.
- A merge or close also ends a correction that waits for approval (`_settle_request`).
- The findings reach the agent only through `review/findings.md`; own comments are left out of the discussion.
- The answer comes from `GateRun.final_message`, never from the agent-writable recording. Parse first,
  then mask each text: redaction of serialized JSON breaks valid answers.
- The order is the ticket plus every accepted round of answers: answers from `clarification.json`, questions from the
  `parked` events, joined by `round` (`answered_questions`). A missing or damaged one ends the review as `answers`
  before a launch. Without a round the question keeps its bytes. Mask first, then cut the oldest text.
- `verification_findings` alone does not make a task closed; use `_task_closed`, not the truth value of the evidence.
- The session gets `READ_ONLY_TOOLS`, `--no-context-files` and all input as one JSON line.
- Each session is a launch of the job, journal stage and context `verify`, and holds an execution slot.

## Change map

| Change requested | Start with | Focused verification |
|---|---|---|
| Order of a poll, triggers, limit | `_reconcile_review`, `_refuse_revision` | correction, label and limit cases |
| Session, repeat, budget, capacity | `_review_version`, `_run_review`, `_launch_reviewer` | network, budget, capacity, cancel cases |
| Stopped conductor | `_last_review`, `_post_once` | stopped-conductor cases |
| Answer fields or limits | `check_verdict`, `prompts/verification/question.md` | verdict cases, `test_prompts.py` |
| Questions and answers, their limit | `answered_questions`, `_bounded_rounds`, `prompts/verification/order-with-answers.md`, `state.py::clarifications` | answers cases, `test_state.py` rounds |
| Record | `new_record`, `_check_record` | damaged-record cases |
| Comments | `comment_text`, `_review_next_step`, `_announce_correction` | literal-text and size cases |
| Round without a change | `_comment_unchanged`, `_unchanged_text`, `left_unchanged`, `unchanged_round`, `_tell_unrepaired`, `agent_report` | unchanged, report and stopped-conductor cases |
| Job page tolerance | `web/jobs.py::_event_stage`, `_job_history` | `test_web_jobs.py` reviewed job |
| Panel states and record check | `web/job_verification.py`, `JobVerification.tsx`, `verificationCopy.ts` | `test_web_verification.py`, `verification.test.mjs`, `jobVerification.spec.ts` |

## Key behaviors

- `REQ-FUNC-9826527e`, `REQ-FUNC-2c40fbb5` - one separate session per published version; nothing changes while off.
- `REQ-FUNC-a3e462aa`, `REQ-FUNC-74f0e479`, `REQ-FUNC-04d968f4`, `REQ-REL-ec2f05e7` - correction, together with a
  pipeline, label after the last round, the job stays in review.
- `REQ-UX-9fb2986c`, `REQ-UX-4072b301`, `REQ-REL-c632f695` - comments, posted without a second review.
- `REQ-UX-04c30178`, `REQ-UX-63217a81`, `REQ-REL-7916a9d6`, `REQ-SEC-e2d1f4c2` - a round without a change: its
  comment, how to go on, once after any stop, masked report.
- `REQ-REL-0438151d`, `REQ-UX-fad29e5a` - no pipeline repair of an unchanged version, and the notice about it.
- `REQ-FUNC-05b94f56`, `REQ-REL-feaf43ab`, `REQ-REL-fe13b772`, `REQ-REL-3d24ef49` - people win, cancel, capacity,
  interrupted review.
- `REQ-REL-1e453f5b`, `REQ-REL-203ef3b1` - one repeat, launch budget.
- `REQ-REL-25c9a272` - a closed AEGIS task that is not returned after its candidate changed.
- `REQ-SEC-aa7d3fd9`, `REQ-SEC-b6fc2422`, `REQ-SEC-12d4d7e8`, `REQ-SEC-55436df8`, `REQ-SEC-eb84c20f`,
  `REQ-SEC-80445dfa`, `REQ-SEC-eeacf2c8` - deviations are claims, strict answer, binding, input as data, trusted
  source, literal texts, own comments are no wish of a person.
- `REQ-FUNC-163ff55b`, `REQ-FUNC-d91b4596`, `REQ-DATA-59b9942d`, `REQ-REL-5293a824`, `REQ-SEC-9d65c589` - accepted
  answers in the question, their wording, limit, damage and masking.
- `REQ-DATA-bb52f67f`, `REQ-UX-a4d7fecf` - usage and record; the job page stays readable.
- `REQ-UX-98dadfd5`, `REQ-UX-1b0de242`, `REQ-UX-cace6f88`, `REQ-UX-7084fb4b`, `REQ-UX-4f74f98e`,
  `REQ-REL-0bfcab4b` - panel states, correction, earlier version, hint, absence, abandoned review.
- `REQ-SEC-f7638763`, `REQ-SEC-f5ddeaf0`, `REQ-SEC-afabae00` - damaged record, access, inactive text.
- `REQ-FUNC-8ddf1f18`, `REQ-UX-3fabf199`, `REQ-UX-7b0b4db6`, `REQ-UX-2cdbd4c2` - session type, note, undelivered
  message, help.

## Files

- `04_Software/adore/verification.py`, `04_Software/adore/prompts/verification/`,
  `04_Software/adore/prompts/review/findings.md`.
- `04_Software/adore/web/job_verification.py`, `04_Software/web/src/JobVerification.tsx`.
- `05_SoftwareDocu/Component_Verification.md` - record format and detailed contract.
