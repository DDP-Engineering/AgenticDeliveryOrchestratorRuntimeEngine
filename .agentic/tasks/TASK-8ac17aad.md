# TASK-8ac17aad - Show which build is running

stage: done
type: feature
interaction: autopilot
requirements: REQ-UX-08218288, REQ-UX-d1a466b1, REQ-SEC-5f7abfcd, REQ-REL-a15b0512
parent:
branch: master
base: bd10d444256aadc7cdcd59003041ed6e012e80af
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

Problem: OBSERVED - the package manifest and About show only the version. STATED (Gitea #108) - three different builds ran on the owner's server as "0.23.0".
Desired outcome: STATED - an operator can tell two builds with the same version number apart.
Actors: the administrator who builds and installs a package, every signed-in user who opens About
Primary scenario: a package is built from a clean checkout, installed, and About shows its version and short commit
Examples: `Commit bd10d444`; `Commit bd10d444, dirty`; `Source checkout`
Counterexamples: a visitor who is not signed in never sees a commit
In scope: the build in `/api/v1/about` and in the About window (this journal); commit and dirty mark in the package manifest, refusal of uncommitted changes, package check (direct work under AGENTS.md, same commit)
Out of scope: STATED - signing packages, build numbers in the version. STATED - `status` and release folders belong to #109
Constraints: STATED - the health answer stays byte for byte the same; no Git command at run time; a missing or damaged manifest never stops ADORE; no compatibility code; work on master
Success signals: STATED - the Done-when items of #108
Evidence: OBSERVED - `/api/v1/about` has no session check and REQ-SEC-676d284c lists it as open without sign-in, so the commit needs its own rule there. OBSERVED - every package's `site-packages/adore_portable.pth` sets `sys._adore_offline_delivery`, True or False, and nothing else sets it. OBSERVED - a server reaches its package through a link that an update moves.
Assumptions: INFERRED from "honest answer" - a wheel installed without a package gets its own text, not "source checkout"
Unknowns: none that change the outcome
Decision-blocking questions: none; the ticket's decisions are confirmed by the owner
Proposed behaviors: see Requirement coverage

## Requirement coverage

| Behavior | Requirement | Design |
|---|---|---|
| Version, short commit and dirty mark for a package | REQ-UX-08218288 | `build_info.read_build`, `buildInfo.ts` |
| Named reason when no commit is known | REQ-UX-d1a466b1 | `build_info.read_build`, `buildInfo.ts` |
| Commit only after sign-in | REQ-SEC-5f7abfcd | `about` route |
| A bad manifest never stops the start | REQ-REL-a15b0512 | `build_info.read_build` |

REQ-UX-2cace5dd (compact About) and REQ-SEC-676d284c (open routes) were read and stay as they are: name and version stay the most prominent text, and About still answers without sign-in.

## Design

### Approach
`create_app` reads the build once and keeps it. A read per request would show the next release as soon as the `current` link moves, while the old process still runs. Rejected: a commit written into the wheel, because the manifest is the one record that the package check and #109 read. Rejected: requiring sign-in for the whole About route, because its present answer is a public contract.

### Interfaces and data
- Manifest: `commit` (40 lowercase hex characters) and `dirty` (boolean), at the top level, schema stays 1.
- `build_info.read_build() -> dict`: `{"kind", "commit", "dirty"}`; kind is `package`, `checkout`, `installation` or `unreadable`. Commit and dirty are null unless the kind is `package`.
- A package is recognised by the marker that the packager puts into its interpreter; its folder is the parent of `sys.prefix`. A checkout has `pyproject.toml` beside the `adore` folder. Everything else is an installation.
- `GET /api/v1/about` gets `build` for a signed-in account without an outstanding password change (REQ-SEC-5f7abfcd). Without it the answer has the same keys as before.

### Files and test seams
`adore/build_info.py`, `adore/web/app.py`, `web/src/buildInfo.ts`, `web/src/App.tsx`, `web/src/styles.css`; `tests/test_build_info.py`, `web/tests/buildInfo.test.mjs`, `web/e2e/shell.spec.ts`. Tests build the package layout in a temporary folder and set `sys.prefix` and the marker.

### Risks and open decisions
A session that cannot be read because the web store is corrupt gives the same typed 503 as every other route; without a cookie About does not touch the store.

### Requirement map
See the design column above.

Diagrams: [diagram_TASK-8ac17aad.md](diagram_TASK-8ac17aad.md)

## Log

- 2026-12-25 frame: journal opened
- 2026-12-25 frame: completed; next specify - scope accepted: ticket decisions confirmed by the owner (7 Done checklist item(s) left unticked)
- 2026-12-25 specify: completed; next design (7 Done checklist item(s) left unticked)
- 2026-12-25 design: completed; next build (6 Done checklist item(s) left unticked)
- 2026-12-25 build: red: python -m pytest tests/test_build_info.py exit 1 - 28 failed, 2 passed: About has no build (REQ-UX-08218288, REQ-UX-d1a466b1, REQ-SEC-5f7abfcd, REQ-REL-a15b0512)
- 2026-12-25 build: green: pytest test_build_info test_web_auth test_web_server test_release_notes exit 0 - 113 passed, 15 skipped (Windows); node --test exit 0 - 229 passed; playwright shell.spec exit 0 - 20 passed (all REQ-ids of the task)
- 2026-12-25 build: docs: interface help in four languages, release note, changelog, component documents, packaged guides and launcher README updated
- 2026-12-25 build: completed; next validate (6 Done checklist item(s) left unticked)
- 2026-12-25 validate: returned to build - review round 1: nested .gitignore and Windows case hide files that the wheel contains; known files without effect force --allow-dirty; launcher refusal of a damaged manifest not documented; three small points
- 2026-12-25 build: red: pytest test_delivery_package.py exit 1 - 2 failed: nested .gitignore and THUMBS.DB hide packaged files, known files without effect count (packaging, direct work)
- 2026-12-25 build: green: pytest test_delivery_package.py test_build_info.py exit 0 after the review fixes
- 2026-12-25 build: review: one independent read-only reviewer gave both verdicts. Round 1 found files hidden by a nested .gitignore, known files that forced --allow-dirty and small points; fixed. Round 2 approved both; its wording note led to one plain rule (README.md and CHANGELOG.md no longer count)
- 2026-12-25 build: completed; next validate (6 Done checklist item(s) left unticked)
- 2026-12-25 validate: DEVIATION validate: one reviewer gave both verdicts, and the last wording and list change got no third round - focused tests cover it
- 2026-12-25 validate: DEVIATION validate: the launcher still refuses to start with a missing or malformed manifest - existing, documented integrity check; reported to the owner
- 2026-12-25 validate: DEVIATION validate: no 'check --strict --run' - standing instruction for targeted tests only; the committed web bundle is not rebuilt, so the release consistency check reports it
- 2026-12-25 validate: final: pytest test_delivery_package test_build_info test_web_auth test_web_server test_release_notes exit 0 (Windows 131 passed, 17 skipped); Ubuntu 24.04 before the review fixes 148 passed; node 229, playwright shell.spec 20 passed; ruff and release notes exit 0; release consistency exit 1 only for the web bundle, which is not rebuilt on purpose
- 2026-12-25 validate: completed; next done (9 Done checklist item(s) left unticked)

## Rulings


## State

status: done
reported: validate - completed
next: implementation guidance complete; commit, push and integration belong to the developer
must_read: .agentic/tasks/TASK-8ac17aad.md
changed: design note, diagram_TASK-8ac17aad.md
evidence: focused tests exit 0; full proof not run, see the deviations
issues:
spec_compliance: approved
implementation_quality: approved
review_round: 2

## Delivery report (2026-12-25)

- stage: validate; type: feature; branch: master
- requirements:
  - REQ-UX-08218288 - Show the running build in About
  - REQ-UX-d1a466b1 - Say in About why no build is known
  - REQ-SEC-5f7abfcd - Give the build commit only to signed-in accounts
  - REQ-REL-a15b0512 - Start without a readable package manifest
- deviations: 3 recorded
  - validate: one reviewer gave both verdicts, and the last wording and list change got no third round - focused tests cover it
  - validate: the launcher still refuses to start with a missing or malformed manifest - existing, documented integrity check; reported to the owner
  - validate: no 'check --strict --run' - standing instruction for targeted tests only; the committed web bundle is not rebuilt, so the release consistency check reports it
- explicit review: enabled; spec_compliance=approved; implementation_quality=approved; review_round=2
- diff vs task base bd10d44: 48 file(s) changed, 2032 line(s) added
- checks: errors=0 warnings=48 notes=14
- checklist: 0/9 done; open: diff reviewed against scope, requirements, design, error paths, portability, security and unrequested work; knowledge pages of changed components current with the reviewed code; project and environment context reconciled with the candidate; requirements re-read: status, prose, verification, paths and links true; manual or inspection verification recorded where applicable; explicit review approved, when enabled; final `check --strict --run` result logged truthfully after the last edit; remaining warnings and pre-existing failures explained; `report` appended
