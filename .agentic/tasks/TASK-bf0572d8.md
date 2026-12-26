# TASK-bf0572d8 - Say on the PR/MR when a revision round changed nothing

stage: done
type: change
interaction: autopilot
requirements: REQ-UX-04c30178, REQ-UX-63217a81, REQ-REL-7916a9d6, REQ-SEC-e2d1f4c2, REQ-UX-4072b301, REQ-UX-4b2e6913, REQ-SEC-80445dfa
parent:
branch: master
base: e8e64d736f4e009c79f212090278c93f0e07ed24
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
- [ ] explicit review approved, when enabled
- [ ] final `check --strict --run` result logged truthfully after the last edit
- [x] remaining warnings and pre-existing failures explained
- [x] `report` appended

## Frame

Problem: STATED (Gitea #124): when a revision round starts, the PR/MR promises new commits. A round can end without a change; then nothing is written and the job looks stuck. OBSERVED: `_announce_correction` and `_announce_pipeline_repair` promise commits without a condition; `_enter_review` saves the same `published_fingerprint` and writes nothing.
Desired outcome: STATED: who reads only the PR/MR knows that the round ended, why nothing changed and that the decision is theirs.
Actors: people on the PR/MR, the conductor, the implementing agent.
Primary scenario: an AI review requests changes, the agent finds that nothing needs a change, the same version is published, ADORE comments once.
Examples: STATED: round 2 of a real job ended without a change; the reason stood only in the agent's report.
Counterexamples: STATED: a round that changes something, a round that fails.
In scope: STATED: rounds after an AI review, a revision label and a failed pipeline; restarts, lost connections, refused comments; the wording of the start.
Out of scope: STATED: merging, a second mechanism for comments, migrations. INFERRED: when an automatic repair starts (the brief asks for a report about repeated repairs, not for a change).
Constraints: STATED: `master`, one local commit, targeted tests. Things stay simple.
Success signals: STATED: the "Done when" list of the ticket.
Evidence: OBSERVED: a fingerprint binds target, commit, tree and commit series, so equal means the same commit. `retry` returns a published version to review through `_enter_review` too. An AEGIS round commits its new task file, so its version is a new one unless the repository ignores that file.
Assumptions: INFERRED: a comment that a new round overtook is obsolete, because the next round has its own end.
Unknowns: whether an automatic repair should follow a round without a change while the pipeline of the same commit stays failed. Today it does, up to `max_review_rounds`.
Decision-blocking questions: none.
Proposed behaviors: see Requirement coverage.

## Requirement coverage

| Frame outcome | Atomic behavior | Requirement | Verification | Design decision or no impact |
|---|---|---|---|---|
| The round ended | One comment with round, findings, report | REQ-UX-04c30178 | three causes, two workflows, approval | `unchanged_round`, `_comment_unchanged` |
| The decision is theirs | How to go on, what ADORE does next | REQ-UX-63217a81 | limit, budget, failed pipeline | `_revision_refusal`, `_observe_pipeline` |
| Once, also after a stop | Post later, never twice | REQ-REL-7916a9d6 | stop at each step, refusal, new round | `_post_once` with round and version as key |
| Safe text | Mask, shorten | REQ-SEC-e2d1f4c2 | token, known value, long text | `agent_report`, `_consume_summary` |
| Safe text | Literal block | REQ-SEC-80445dfa (revised) | attack text | `literal_block` |
| No false promise | Conditional start | REQ-UX-4072b301 (revised) | both notices, approval on and off | `_new_commits_note` |
| Refusal on the page | Same notice for the new kind | REQ-UX-4b2e6913 (revised) | open, settled, overtaken | `refused_comments` |

## Design

**Approach**: `revision-task-created` is the first journal event of each round, written before the round is counted. It gets `published`, the fingerprint on the PR/MR at that moment. A job in review whose current round began with the fingerprint that is published now ended without a change. This needs no write at publication, so no stop can lose it, and all rounds, workflows and approval modes pass it. Rejected: comparing in `_enter_review`, because Retry passes there with an already published version, and a stop after the save would lose the result.

**Interfaces and data**: `verification.unchanged_round(run, events)` is true until the event `revision-unchanged` with `round` records the comment. `verification.findings_open(run, review)` is the rule for "a round left the findings open"; the comment and the page state `unchanged` both use it. `_comment_unchanged` runs in `_reconcile_review` after the review comment and before labels, reviews and pipelines; a refusal holds these back except for a person's label. Marker kind `revision-unchanged`, id = round and start of the published fingerprint, because a job that starts again has the same rounds and can adopt the MR/PR of the one before. A saved summary that lost its beginning starts at a whole word after masking, because the cut can stand inside a credential.

**Files and test seams**: `orchestrator.py`, `verification.py`, `web/job_verification.py`, `jobDetailsCopy.ts` (name of the event); `test_verification.py` for the life of a job, `test_web_verification.py` for page and comment together, `test_orchestrator.py` for the start of a repair.

**Risks and open decisions**: jobs whose round began under an earlier build get no comment, because the field is missing (no compatibility code). The report is masked with the values that the environment of the job knows; when it cannot be bound, the comment has no report.

**Requirement map**: see the last column above.

## Log

- 2026-12-26 frame: journal opened
- 2026-12-26 frame: LANE aegis: a new comment with untrusted model text, and who is told what about a round
- 2026-12-26 frame: completed; next specify - scope given by ticket #124 (7 Done checklist item(s) left unticked)
- 2026-12-26 specify: completed; next design - 4 created, 3 revised (7 Done checklist item(s) left unticked)
- 2026-12-26 design: completed; next build - design note written (6 Done checklist item(s) left unticked)
- 2026-12-26 build: red: pytest test_verification.py test_web_verification.py test_orchestrator.py exit 1 - no comment about a round without a change, no condition in the notices, no saved start version (all requirements); some direct cases also failed because the fake worktree had no published changes, corrected
- 2026-12-26 build: green after the review fixes: test_verification.py 327 passed (two halves: 146, 181); test_orchestrator.py 380 passed, 1 skipped; test_verification_aegis, test_web_verification, test_web_jobs, test_release_notes 251 passed; node 229 passed; tsc, Ruff and check_release_notes.py exit 0
- 2026-12-26 build: before the review fixes only: npm run build:e2e exit 0 and Playwright jobs.spec.ts, refused-comment case, 1 passed; no page code changed since
- 2026-12-26 build: help en/fr/de/ro, release notes and CHANGELOG changed; adore/web/static is not rebuilt, by instruction of the brief
- 2026-12-26 build: check errors=0 warnings=40 notes=14; none names this task or its requirements, all are older
- 2026-12-26 build: completed; next validate
- 2026-12-26 validate: one independent read-only review covered requirements and code together: seven findings, all accepted and fixed: untrue start notice, untrue time of commits, reason lost in long reports, credential cut at the size limit, invisible characters against masks, wrong next step with a label set or a review due, marker reused by a job that starts again
- 2026-12-26 validate: DEVIATION validate: one combined review instead of two recorded verdicts, and the fixes were not reviewed again - the brief asks for exactly one; the fixes have tests
- 2026-12-26 validate: DEVIATION validate: no strict full proof - the brief forbids full suites; not covered: the other Python tests, the other browser tests, a real model, a package
- 2026-12-26 validate: DEVIATION design: no diagrams - the states and stops stand as a table in Component_Verification.md
- 2026-12-26 validate: final: focused tests exit 0 (958 Python passed, 1 skipped; 229 node passed), check errors=0; no code changed since
- 2026-12-26 validate: completed; next done (2 Done checklist item(s) left unticked; review verdicts not both approved)

## Rulings


## State

status: done
reported: validate - completed
next: implementation guidance complete; commit, push and integration belong to the developer
must_read: .agentic/tasks/TASK-bf0572d8.md
changed: comment about a round without a change, conditional start notices, requirements, docs, help
evidence: focused tests exit 0; no full proof, by instruction
issues:
spec_compliance:
implementation_quality:
review_round:

## Delivery report (2026-12-26)

- stage: validate; type: change; branch: master
- requirements:
  - REQ-UX-04c30178 - Say on the MR/PR that a revision round changed nothing
  - REQ-UX-63217a81 - Say what people can do after a round without a change
  - REQ-REL-7916a9d6 - Post the comment of an unchanged round once
  - REQ-SEC-e2d1f4c2 - Mask and shorten the agent's report on the MR/PR
  - REQ-UX-4072b301 - Announce an automatic correction on the MR/PR
  - REQ-UX-4b2e6913 - Show a refused comment on the job page
  - REQ-SEC-80445dfa - Show texts of a model as plain text
- deviations: 3 recorded
  - validate: one combined review instead of two recorded verdicts, and the fixes were not reviewed again - the brief asks for exactly one; the fixes have tests
  - validate: no strict full proof - the brief forbids full suites; not covered: the other Python tests, the other browser tests, a real model, a package
  - design: no diagrams - the states and stops stand as a table in Component_Verification.md
- explicit review: enabled; spec_compliance=not recorded; implementation_quality=not recorded; review_round=not recorded
- diff vs task base e8e64d7: 41 file(s) changed, 1822 line(s) added
- checks: errors=0 warnings=41 notes=14
- checklist: 6/9 done; open: explicit review approved, when enabled; final `check --strict --run` result logged truthfully after the last edit; `report` appended
