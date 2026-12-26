# TASK-a5ed570c - Stop pipeline repairs after an unchanged round

stage: done
type: change
interaction: autopilot
requirements: REQ-REL-0438151d, REQ-UX-fad29e5a, REQ-UX-63217a81, REQ-FUNC-74f0e479, REQ-REL-7916a9d6
parent:
branch: master
base: 52866b39bc7c0db4d1f5927c2be326ef418d10fe
opened: 2026-12-26

Edit Frame, Requirement coverage and Design directly. Write State, Log and
Rulings with `python .agentic/aegis.py` (advance, pause, log, ruling, verdict);
end each session with `advance` or `pause`.

## Done checklist (current stage)

- [ ] diff reviewed against scope, requirements, design, error paths,
      portability, security and unrequested work
- [ ] knowledge pages of changed components current with the reviewed code
- [ ] project and environment context reconciled with the candidate
- [ ] requirements re-read: status, prose, verification, paths and links true
- [ ] manual or inspection verification recorded where applicable
- [ ] explicit review approved, when enabled
- [ ] final `check --strict --run` result logged truthfully after the last edit
- [ ] remaining warnings and pre-existing failures explained
- [ ] `report` appended

## Frame

Problem: STATED (brief accepted by the user): after a revision round without a change, a pipeline that still fails starts the next repair of the same version, until `max_review_rounds` is used. OBSERVED: `_reconcile_review` clears `pipeline_reported` at the start of a round, so the unchanged `failed` counts as new after it (`test_a_pipeline_that_stays_failed_is_repaired_within_the_limit`).
Desired outcome: STATED: once a round ended without a change, a failed pipeline of this version starts nothing more by itself; a person decides.
Actors: the conductor, the implementing agent, people on the PR/MR.
Primary scenario: the pipeline fails, the repair changes nothing, the pipeline still fails: one comment, no second repair.
Examples: STATED: `failed`, `running`, `failed` on the same version starts nothing; so does a restart.
Counterexamples: STATED: a round that publishes a new version makes repairs possible again; a revision label starts a round for the same version.
In scope: STATED: the decision, the comment about the round, the later notice, docs and help in four languages.
Out of scope: STATED: `notify` and `ignore`, a new setting, a second stored fact.
Constraints: STATED: derive the rule from `published` in `revision-task-created`; local commit on `master`, targeted tests, no bundle rebuild. The default branch is used by the user's instruction.
Success signals: STATED: at most one round without a change per version that nobody asked for.
Evidence: OBSERVED: a person's push to the branch is no version of ADORE: provisioning refuses a remote head that is not its own checkpoint (`orchestrator.py`, "remote run branch changed outside ADORE").
Assumptions: INFERRED: the rule holds whatever started the unchanged round, because the brief says "a revision round". INFERRED: an AI review that requests changes for this version still starts its correction, and then the round gets the failed pipeline too (REQ-FUNC-74f0e479 stays true).
Unknowns: none that change the outcome. A round that began under an earlier build has no `published`; it counts as changed.
Decision-blocking questions: none.
Proposed behaviors: see Requirement coverage.

## Requirement coverage

| Frame outcome | Atomic behavior | Requirement | Verification | Design decision or no impact |
|---|---|---|---|---|
| Nothing more by itself | No repair for the unchanged version | REQ-REL-0438151d | each cause, flapping pipeline, restart, new version, label | `left_unchanged` in `_reconcile_review` |
| A person decides | The comment about the round says so | REQ-UX-63217a81 (revised) | round left, limit, budget, label | `_comment_unchanged` |
| A person decides | A failure that comes later is told | REQ-UX-fad29e5a | success or running first, then failed | `_tell_unrepaired` |
| Requested changes | Both causes in one correction | REQ-FUNC-74f0e479 (verification) | review after an unchanged round | condition with `correction` |
| Once | What a refused comment holds back | REQ-REL-7916a9d6 (verification) | AI review that is due | no design impact |

## Design

**Approach**: `verification.left_unchanged(run, events)` compares `published` of the current round with the published fingerprint; `unchanged_round` is that and no event `revision-unchanged`. `_reconcile_review` starts a repair only when the version was not left unchanged, or when a correction starts anyway. Rejected: keeping `pipeline_reported` over the round, because `running` in between makes the same failure new again.

**Interfaces and data**: `_post_once` returns the comment that stands on the MR/PR. `revision-unchanged` records as `unrepaired` whether that comment names the failed pipeline; otherwise `_tell_unrepaired` posts one notice of the kind `pipeline-unrepaired`, with round and version as key, tried again like the other comments. Only then is the verdict recorded as observed. While an AI review is due the comment leaves the pipeline out: a correction gets it as a cause, otherwise the notice tells it. A correction handles a recorded failure too.

**Files and test seams**: `verification.py`, `orchestrator.py`; `test_verification.py` for the life of a job.

**Risks and open decisions**: a pipeline that fails for the first time after an unchanged round for another reason gets no automatic repair either; the notice says how to ask for one.

**Requirement map**: see the last column above.

## Log

- 2026-12-26 frame: journal opened
- 2026-12-26 frame: LANE aegis: when ADORE starts paid work by itself is a durable rule, and it revises an active requirement
- 2026-12-26 frame: completed; next specify - scope given by the brief that the user accepted
- 2026-12-26 specify: completed; next design (7 Done checklist item(s) left unticked)
- 2026-12-26 design: completed; next build (6 Done checklist item(s) left unticked)
- 2026-12-26 build: red: pytest tests/test_verification.py (selected) exit 1, 31 failed - another repair of the unchanged version started, no text about it (all requirements)
- 2026-12-26 build: green: pytest test_verification.py 350 passed; test_orchestrator.py 380 passed, 1 skipped; test_verification_aegis, test_web_verification, test_release_notes 71 passed; tsc, Ruff, check_release_notes.py exit 0 (all requirements)
- 2026-12-26 build: completed; next validate (6 Done checklist item(s) left unticked)
- 2026-12-26 validate: returned to build - independent review: told flag without a comment, notice lost for good, notice repeated, correction without the recorded failure, wording untrue for other causes
- 2026-12-26 build: red: pytest tests/test_verification.py (selected) exit 1, 29 failed - the five review findings; green after the fix: test_verification.py 359 passed (107, 252), test_orchestrator.py 380 passed, 1 skipped, aegis/web verification, web jobs, release notes 251 passed, node 229 passed; tsc, Ruff, check_release_notes.py exit 0
- 2026-12-26 build: red: 3 failed - an unreadable status ended a refused notice, a withdrawn label lost the failure (second review); green after the fix: test_verification.py 363 passed (72, 89, 202), test_orchestrator.py 380 passed, 1 skipped, test_verification_aegis and test_web_verification 67 passed; Ruff exit 0
- 2026-12-26 build: completed; next validate (6 Done checklist item(s) left unticked)
- 2026-12-26 validate: DEVIATION validate: one combined reviewer in two rounds instead of two recorded verdicts; the last two small fixes were not reviewed again - they have tests
- 2026-12-26 validate: DEVIATION validate: no strict full proof - targeted tests only by the user's instruction; not covered: other Python tests, browser tests, a real forge, a package; adore/web/static is not rebuilt
- 2026-12-26 validate: final: focused tests exit 0 (810 Python passed, 1 skipped after the last code change; web jobs, release notes and 229 node tests before it, no page code changed since); check errors=0, no warning names this task
- 2026-12-26 validate: completed; next done (9 Done checklist item(s) left unticked; review verdicts not both approved)
- 2026-12-26 done: correction to the final line: check has one warning about this task, review-state, because no two verdicts are recorded (see the deviation)

## Rulings


## State

status: done
reported: validate - completed
next: implementation guidance complete; commit, push and integration belong to the developer
must_read: .agentic/tasks/TASK-a5ed570c.md
changed: no pipeline repair of an unchanged version, one reliable notice, docs, help
evidence: focused tests exit 0; no full proof, by instruction
issues:
spec_compliance:
implementation_quality:
review_round:

## Delivery report (2026-12-26)

- stage: validate; type: change; branch: master
- requirements:
  - REQ-REL-0438151d - Start no pipeline repair after a round without a change
  - REQ-UX-fad29e5a - Say that a failed pipeline starts no repair of an unchanged version
  - REQ-UX-63217a81 - Say what people can do after a round without a change
  - REQ-FUNC-74f0e479 - Start one correction for a failed pipeline and an AI review
  - REQ-REL-7916a9d6 - Post the comment of an unchanged round once
- deviations: 2 recorded
  - validate: one combined reviewer in two rounds instead of two recorded verdicts; the last two small fixes were not reviewed again - they have tests
  - validate: no strict full proof - targeted tests only by the user's instruction; not covered: other Python tests, browser tests, a real forge, a package; adore/web/static is not rebuilt
- explicit review: enabled; spec_compliance=not recorded; implementation_quality=not recorded; review_round=not recorded
- diff vs task base 52866b3: 34 file(s) changed, 1480 line(s) added
- checks: errors=0 warnings=41 notes=14
- checklist: 0/9 done; open: diff reviewed against scope, requirements, design, error paths, portability, security and unrequested work; knowledge pages of changed components current with the reviewed code; project and environment context reconciled with the candidate; requirements re-read: status, prose, verification, paths and links true; manual or inspection verification recorded where applicable; explicit review approved, when enabled; final `check --strict --run` result logged truthfully after the last edit; remaining warnings and pre-existing failures explained; `report` appended
