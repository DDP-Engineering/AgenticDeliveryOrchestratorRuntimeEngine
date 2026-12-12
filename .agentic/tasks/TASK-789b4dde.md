# TASK-789b4dde - Limit Jobs consumption reads to displayed runs

stage: validate
type: change
interaction: autopilot
requirements: REQ-DATA-5a620f4e REQ-REL-3c89dba2 REQ-UX-c65b3022 REQ-NFR-dbbac0b8 REQ-REL-6bc83b64 REQ-FUNC-a5862277 REQ-REL-83b9fc8c REQ-FUNC-84f30174 REQ-PLAT-967d0c80
parent:
branch: master
base: 92f06376f85dff870e2f29d8b040e7b196a0d501
opened: 2026-12-12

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

Problem: OBSERVED Jobs requests lifetime usage for entire projects every 30 seconds.
Desired outcome: STATED Optimize consumption requests, update the version and run all tests.
Actors: OBSERVED Authorized administrators and developers viewing Jobs.
Primary scenario: OBSERVED One page or one detail may show a small subset of all runs.
Examples: INFERRED A ten-row page should read at most ten distinct jobs across projects.
Counterexamples: OBSERVED Overview needs no usage and Statistics needs whole projects.
In scope: STATED Scope R11 reads, release metadata and verification.
Out of scope: STATED No UX edits, push or deployment.
Constraints: OBSERVED Per-project access, financial restrictions and journal cursor validation.
Success signals: INFERRED Identical amounts, no unselected reads, same project-wide reports.
Evidence: OBSERVED JobWorkspace, _analytics_sources and load_analytical_summaries.
Assumptions: INFERRED An optional bounded selection reuses existing authorization and totals.
Unknowns: UNKNOWN Distribution of runs on production systems.
Decision-blocking questions: INFERRED None.
Proposed behaviors: INFERRED Group displayed IDs by project, validate both ways and filter at source.

## Requirement coverage

| Behavior | Requirement | Design |
|---|---|---|
| Read selected sources | REQ-NFR-dbbac0b8 | Exact source reads, SQL selection |
| Reject invalid selection | REQ-REL-6bc83b64 | Validate list before reads |
| Load displayed jobs | REQ-FUNC-a5862277 | Group by project and check returned IDs |
| Preserve amounts and roles | REQ-DATA-5a620f4e | Reuse existing usage computation |
| Preserve projection | REQ-REL-3c89dba2 | Retain guarded reconciliation |
| Keep visible semantics | REQ-UX-c65b3022 | Existing amounts component |
| Revalidate admission on storage contention | REQ-REL-83b9fc8c | Explicit earlier successful inventory in test |
| Keep preview bounded | REQ-FUNC-84f30174 | Avoid site initialization at isolated startup |
| Background launch | REQ-PLAT-967d0c80 | Preserve process options |


## Design

### Approach
Constrain data at the source, with existing reporting semantics. A browser-only filter would still scan the project.

### Interfaces and data
Optional repeated run_id on project usage GET, one to 32 distinct current job IDs per request. Omission retains full reports. Membership and admin cost filters stay in the existing path. No persistent format change.

### Files and test seams
Project route and metrics SQL in app.py and metrics.py tested through test_web_scoped_metrics. JobWorkspace.tsx and statistics.ts exercised by Jobs browser and statistics reader tests.

### Risks and open decisions
Exact-run reads fail closed for missing evidence. Independent project failures retain other projects. Bound URLs, avoid one request per row, invalidate on actual identity changes and preserve Overview. No open decisions.

### Requirement map
REQ-NFR-dbbac0b8 and REQ-REL-6bc83b64 select validated runs before reads.
REQ-FUNC-a5862277 and REQ-UX-c65b3022 group visible identities without changing presentation.
REQ-REL-3c89dba2 and REQ-DATA-5a620f4e retain reconciliation and amount rules.


## Log

- 2026-12-12 frame: journal opened
- 2026-12-12 frame: completed; next specify
- 2026-12-12 specify: completed; next design
- 2026-12-12 design: completed; next build
- 2026-12-12 build: red: pytest -k selected_job_usage/usage_selection_boundary exit 1. Off-page corruption caused 503 and malformed selections returned 200. REQ-NFR-dbbac0b8 REQ-REL-6bc83b64
- 2026-12-12 build: green: pytest selected_job_usage and usage_selection_boundary 2 passed. REQ-NFR-dbbac0b8 REQ-REL-6bc83b64.
- 2026-12-12 build: red: node --test statistics selected consumption exit 1. Unexpected jobs were accepted (REQ-FUNC-a5862277).
- 2026-12-12 build: green: REQ-FUNC-a5862277 node statistics.test.mjs 6 passed, build:e2e and Playwright Jobs requests, mixed usage and reload 3 passed. Four release note locales updated. No help change because selection, amounts and interactions are unchanged.
- 2026-12-12 build: Evolution of the 11 implementation and documentation files reviewed. Advisory check found 155 historical journal references. Warnings cover prior context, headings, test links, layout and unrelated media, plus release notes and generated assets outside product requirements.
- 2026-12-12 build: completed; next validate
- 2026-12-12 validate: Both reviews found a discrepancy between 160-character Jobs identities and the 128-character usage boundary. Exercise a mixed batch and reject 161.
- 2026-12-12 validate: returned to build - Align selected usage evidence, route and reconciler with the Jobs identity limit
- 2026-12-12 build: red: pytest usage_selection_boundary failed 422 for mixed 32-job batch including a 160-character ID (REQ-REL-6bc83b64).
- 2026-12-12 build: green: pytest usage_selection_boundary and selected_job_usage pass with measured usage on a 160-character ID plus 31 short IDs, 161 refused. Ruff exit 0. No other review changes.
- 2026-12-12 build: completed; next validate
- 2026-12-12 validate: final: strict --run exit 1. 3979 Python passed, 22 skipped. Two timing-sensitive branch previews passed on immediate rerun. Admission test assumed two reads despite a single inventory. Ruff passed. Node identified untranslated invalid_run_id, blocking Chromium. 155 older journal references.
- 2026-12-12 validate: returned to build - Use existing localized invalid request, verify admission revalidation across separate scans, reduce isolated preview startup overhead
- 2026-12-12 build: red: admission regression did not reach unavailable storage, scoped invalid selection returned an unlocalized code, isolated previews included site startup. Two targeted branch reruns passed without changes, timeout attribution uncertain.
- 2026-12-12 build: green: 26 affected Python tests, full Ruff and 196 Node tests passed after validation corrections. One-second isolated preview retained, admission storage denial after first inventory observed, invalid selection uses translated invalid_request.
- 2026-12-12 build: completed; next validate
- 2026-12-12 validate: final: strict --run exit 1. Python 3961 passed, 22 skipped, 21 rejected -S in one wizard fake. Ruff and Node 196 passed. Chromium 362 passed, 2 failed. Trace showed second fast-forward before first request finished. Statistics fixture emitted only one job for a complete selection. 155 historical journal errors.
- 2026-12-12 validate: returned to build - Align offline wizard and browser fixtures without changing runtime behavior
- 2026-12-12 build: green: wizard test module 30 passed, corrected test-only regex command. Type check passed. All three targeted Playwright tests passed via local CLI after gracefully closing interrupted fixture. No implementation or help changes.
- 2026-12-12 build: completed; next validate

## Rulings


## State

status: working
reported: validate - in_progress
next: continue validate
must_read: .agentic/tasks/TASK-789b4dde.md, .agentic/steps/5_validate.md
changed:
evidence:
issues:
spec_compliance: approved
implementation_quality: approved
review_round: 4
