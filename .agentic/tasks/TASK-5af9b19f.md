# TASK-5af9b19f - Answer revision labels without budget and show refused comments

stage: done
type: change
interaction: autopilot
requirements: REQ-REL-8c8ed806, REQ-REL-081ed8e1, REQ-UX-4b2e6913
parent:
branch: master
base: e66d666112f2a31d8773450fbae23a233b1a74e5
opened: 2026-12-25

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

Problem: OBSERVED - a revision label on a job without budget starts a revision that fails the published job with BUDGET_EXHAUSTED. OBSERVED - while the forge refuses a comment, corrections and repairs wait and only the log says so.
Desired outcome: STATED - the label gets a comment instead ("sa primeasca comentarii"); the wait is shown on the job page ("arata pe pagina lucrarii").
Actors: a person at the PR/MR, the conductor, a person at the job page
Primary scenario: the label is added after the AI review used the last launch; one comment names the budget, the label goes, the job stays in review
Examples: 40 of 40 launches used; the forge answers 403 to each comment
Counterexamples: a comment that fails without holding anything back, such as the announcement of a correction, is not shown
In scope: the revision label, pipeline repairs without budget, refused comments that hold the job, the job page
Out of scope: notifications outside the forge
Constraints: one comment for one label, also after a crash; nothing is posted twice; on master, as the user asked for this series
Success signals: the three requirements hold offline and in the browser
Evidence: orchestrator.py `_reconcile_review`, `_refuse_revision`, `_post_once`
Assumptions: INFERRED - a pipeline repair without budget must not fail the job either; otherwise the answer to the label, that the job stays in review, would be untrue
Unknowns: none
Decision-blocking questions: none
Proposed behaviors: accepted by the user's request

## Requirement coverage

| Behavior | Requirement |
|---|---|
| Label without budget | REQ-REL-8c8ed806 |
| Failed pipeline without budget | REQ-REL-081ed8e1 |
| Refused comment on the job page | REQ-UX-4b2e6913 |

The label at the round limit keeps REQ-FUNC-04d968f4, and AI review corrections keep REQ-REL-ec2f05e7.

## Design

One reason text (`_revision_refusal`) feeds the path that already answers the label at the round limit, so its crash rules hold for both. The journal gets `comment-refused` once and `comment-settled`; `refused_comments` is the only reader, for the conductor and the job page. No new state field: a journal without these events has nothing open.

## Log

- 2026-12-25 frame: journal opened
- 2026-12-25 frame: completed; next specify (7 Done checklist item(s) left unticked)
- 2026-12-25 specify: completed; next design (7 Done checklist item(s) left unticked)
- 2026-12-25 design: completed; next build (6 Done checklist item(s) left unticked)
- 2026-12-25 build: completed; next validate (6 Done checklist item(s) left unticked)
- 2026-12-25 validate: review: round 1 found stale budgets in a long-running conductor, a wrong timeline text and a correction without budget check; fixed. Round 2 approved both; its optional note, a comment that announced a correction without budget, was fixed afterwards with a test
- 2026-12-25 validate: DEVIATION validate: no 'check --strict --run' - standing instruction for targeted tests only; the focused proof covers the change, not the full suites or the rebuilt bundle
- 2026-12-25 validate: final: focused tests exit 0; test_verification 220, verification_aegis 12, drift+diagnosis+aegis 158, orchestrator 377 (1 skipped), web_jobs/release_notes/config/metrics 391, web unit 226, browser jobs+jobVerification 88, ruff, tsc, release notes; not run: full suites
- 2026-12-25 validate: completed; next done (9 Done checklist item(s) left unticked)

## Rulings


## State

status: done
reported: validate - completed
next: implementation guidance complete; commit, push and integration belong to the developer
must_read: .agentic/tasks/TASK-5af9b19f.md
changed: conductor, job page, docs, help
evidence: focused tests exit 0; full proof not run, see the deviation
issues:
spec_compliance: approved
implementation_quality: approved
review_round: 2

## Delivery report (2026-12-25)

- stage: validate; type: change; branch: master
- requirements:
  - REQ-REL-8c8ed806 - Answer a revision request that the budget cannot cover
  - REQ-REL-081ed8e1 - Repair a pipeline only with the budget for it
  - REQ-UX-4b2e6913 - Show a refused comment on the job page
- deviations: 1 recorded
  - validate: no 'check --strict --run' - standing instruction for targeted tests only; the focused proof covers the change, not the full suites or the rebuilt bundle
- explicit review: enabled; spec_compliance=approved; implementation_quality=approved; review_round=2
- diff vs task base e66d666: 40 file(s) changed, 1510 line(s) added
- checks: errors=0 warnings=45 notes=15
- checklist: 0/9 done; open: diff reviewed against scope, requirements, design, error paths, portability, security and unrequested work; knowledge pages of changed components current with the reviewed code; project and environment context reconciled with the candidate; requirements re-read: status, prose, verification, paths and links true; manual or inspection verification recorded where applicable; explicit review approved, when enabled; final `check --strict --run` result logged truthfully after the last edit; remaining warnings and pre-existing failures explained; `report` appended
