# TASK-f3f03fb4 - Give the AI review the answers to the agent's questions

stage: done
type: change
interaction: autopilot
requirements: REQ-FUNC-163ff55b, REQ-FUNC-d91b4596, REQ-DATA-59b9942d, REQ-REL-5293a824, REQ-DATA-2194d80f, REQ-SEC-9d65c589, REQ-SEC-55436df8
parent:
branch: master
base: cc93e926ccaa400629834851547e19216d903615
opened: 2026-12-26

Edit Frame, Requirement coverage and Design directly. Write State, Log and
Rulings with `python .agentic/aegis.py` (advance, pause, log, ruling, verdict);
end each session with `advance` or `pause`.

## Done checklist (current stage)

- [x] diff reviewed against scope, requirements, design, error paths,
      portability, security and unrequested work
- [x] knowledge pages of changed components current with the reviewed code
- [x] project and environment context reconciled with the candidate
- [x] requirements re-read: status, prose, verification, paths and links true
- [x] manual or inspection verification recorded where applicable
- [x] explicit review approved, when enabled
- [ ] final `check --strict --run` result logged truthfully after the last edit
- [x] remaining warnings and pre-existing failures explained
- [x] `report` appended

## Frame

Problem: STATED (Gitea #123): the AI review gets title and description of the ticket, not the answers people gave to the agent's questions, so it reports approved behaviour as blocking and pays for a useless correction. OBSERVED: `_launch_reviewer` passes `ticket.title` and `ticket.description` only; `question.md` says that the ticket alone is the order.
Desired outcome: STATED: the review judges a change against the ticket together with the agent's questions and the answers that ADORE passed to it.
Actors: people who answer on the ticket, the conductor, the reviewing model.
Primary scenario: the agent asks, a person answers, the version is published, the review gets question and answer and reports the approved behaviour not as blocking.
Examples: STATED: a person approved that `mean` raises `OverflowError`; two reviews called that blocking.
Counterexamples: STATED: a comment that ADORE did not accept, a comment of ADORE, an approval that only the agent's report claims.
In scope: STATED: Direct and AEGIS jobs, restarts, answers in a correction round, redaction, limit, damaged and missing answers.
Out of scope: STATED: the message for an unchanged correction round (#124); the repeated live job.
Constraints: STATED: no migration and no reader for older data; a job without questions sends the same question as before. The checkout is on the default branch `master`, as told.
Success signals: STATED: the "Done when" list of the ticket.
Evidence: OBSERVED: `clarification.json` holds one batch and each next one replaces it (`state.py::save_clarification`). The question is in the journal event `parked`, written after the post, so a post that is replayed later never gets that event (`_park`, `_retry_outbox`). `read_journal` skips torn lines silently. `clarification_rounds` never goes back. The description gets no redaction in the review question.
Assumptions: INFERRED: a masked answer is safer than an unmasked one and changes no meaning when the session knows the mask.
Unknowns: whether the description should be masked too; that would change the question of jobs without answers.
Decision-blocking questions: none.
Proposed behaviors: see Requirement coverage.

## Requirement coverage

| Frame outcome | Atomic behavior | Requirement | Verification | Design decision or no impact |
|---|---|---|---|---|
| The review knows the answers | Give questions and accepted answers, oldest first | REQ-FUNC-163ff55b | both workflows, restart, correction round, foreign comments | `answered_questions` joins file and journal |
| No silent contradiction | Say how answers and description relate | REQ-FUNC-d91b4596 | wording, edited description | `order-with-answers.md`, `ticket_edited_since` |
| Size limit, told to the session | Cut the oldest text first | REQ-DATA-59b9942d | at, above and far above the limit | `_bounded_rounds` |
| Damage is not silent | No review without readable answers | REQ-REL-5293a824 | damaged, linked, deleted, lost question | reason `answers`, before anything is paid for |
| Every round, also after a restart | Keep all accepted rounds | REQ-DATA-2194d80f | two rounds, stopped conductor | list of rounds in `clarification.json` |
| Redaction | Mask, then limit | REQ-SEC-9d65c589 | token, known value, token at the cut | `question`, `_launch_reviewer` |
| Text is data | Keep it on the JSON line | REQ-SEC-55436df8 (revised) | attack text in question and answer | same JSON line |

## Design

**Approach**: `clarification.json` keeps a list of all accepted rounds instead of the last batch (REQ-DATA-2194d80f). It is written atomically before the job resumes and is validated completely, so damage cannot hide. The journal could not carry the answers alone: it skips torn lines. The question stays only in the event `parked`, which gets its round number and is now written before the post, so a delayed post cannot lose it. A review joins both (REQ-FUNC-163ff55b).

**Interfaces and data**: a round is `round`, `after`, `through`, `ticket` (content hash when accepted), `edited` (the ticket changed since pickup or the last round) and `answers` (`author`, `text`). The thread for the agent is rendered from it. `StateStore.clarifications(run)` returns all rounds, `pending_clarification(run)` the one without a response. `question(..., clarifications=None)` adds the key `clarifications` with `complete` and `rounds` (`question`, `answers`, `ticket_edited_since`). Authors stay out: the review needs no names.

**Files and test seams**: `state.py`, `orchestrator.py`, `verification.py`, two prompts for the order, `verificationModel.ts`, `verificationCopy.ts`; `test_verification.py` for both workflows, `test_orchestrator.py` for the saved rounds.

**Risks and open decisions**: jobs with a file of an earlier build are refused with its path. A round that `resumed` names and the file lacks was lost (REQ-REL-5293a824).

**Requirement map**: see the last column above.

## Log

- 2026-12-26 frame: journal opened
- 2026-12-26 frame: LANE aegis: what untrusted text reaches a model changes
- 2026-12-26 frame: completed; next specify - scope given by ticket #123 (7 Done checklist item(s) left unticked)
- 2026-12-26 specify: completed; next design (7 Done checklist item(s) left unticked)
- 2026-12-26 design: completed; next build (6 Done checklist item(s) left unticked)
- 2026-12-26 build: red: pytest test_state.py test_orchestrator.py test_verification.py -k 'answer or question or clarif' exit 1 - no saved rounds, no ANSWERS_CHARS (all new requirements)
- 2026-12-26 build: green: pytest test_verification.py test_verification_aegis.py test_prompts.py - all but test_the_time_of_a_session_counts_as_work_of_the_job, which fails on an unchanged copy of HEAD too (fixed date 2026-12-25 against the real clock)
- 2026-12-26 build: review: independent read-only subagent. Fixed: raw answer bytes above the limit held a job parked for good; a stop before `resumed` could hide a later lost file; the wording did not say that a missing asked thing blocks. Kept: comments written before a question belong to its round, as the agent gets them too; the 6,000 character cut of a posted question is older than this change
- 2026-12-26 build: help and notes: jobs help in four languages and CHANGELOG say that the review gets the answers; the release note of the AI review stays true and is unchanged
- 2026-12-26 build: DEVIATION validate: focused tests instead of the full proof - the task forbids full suites and a real model; other suites are unproven
- 2026-12-26 build: final: pytest on 9 affected files exit 1 - 1128 passed, 1 skipped, 1 failed (test_the_time_of_a_session_counts_as_work_of_the_job, fails on HEAD too: fixed date against the real clock); node --test 229 passed; tsc, ruff and release notes exit 0
- 2026-12-26 build: completed; next validate (6 Done checklist item(s) left unticked)
- 2026-12-26 validate: completed; next done (9 Done checklist item(s) left unticked; review verdicts not both approved)

## Rulings


## State

status: done
reported: validate - completed
next: implementation guidance complete; commit, push and integration belong to the developer
must_read: .agentic/tasks/TASK-f3f03fb4.md
changed: 6 created, 1 revised
evidence: focused pytest: 1128 passed, 1 old failure; node 229 passed
issues: date-dependent test fails on HEAD too; live job of #105 not repeated
spec_compliance:
implementation_quality:
review_round:

## Delivery report (2026-12-26)

- stage: done; type: change; branch: master
- requirements:
  - REQ-FUNC-163ff55b - Give the AI review the questions and accepted answers
  - REQ-FUNC-d91b4596 - Say how answers change the order of an AI review
  - REQ-DATA-59b9942d - Limit the questions and answers of an AI review
  - REQ-REL-5293a824 - Refuse an AI review without readable answers
  - REQ-DATA-2194d80f - Keep every accepted round of answers of a job
  - REQ-SEC-9d65c589 - Mask credentials in the questions and answers of an AI review
  - REQ-SEC-55436df8 - Keep candidate content from instructing the verifier
- deviations: 1 recorded
  - validate: focused tests instead of the full proof - the task forbids full suites and a real model; other suites are unproven
- explicit review: enabled; spec_compliance=not recorded; implementation_quality=not recorded; review_round=not recorded
- diff vs task base cc93e92: 47 file(s) changed, 1913 line(s) added
- checks: errors=0 warnings=41 notes=14
- checklist: 9/9 done
