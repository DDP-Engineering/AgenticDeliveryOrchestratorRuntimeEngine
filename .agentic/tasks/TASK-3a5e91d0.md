# TASK-3a5e91d0 - Show the verification of a candidate on the job page and in the agent sessions

stage: done
type: feature
interaction: autopilot
requirements: REQ-UX-98dadfd5, REQ-UX-1b0de242, REQ-UX-cace6f88, REQ-UX-7084fb4b, REQ-UX-4f74f98e, REQ-REL-0bfcab4b, REQ-SEC-f7638763, REQ-SEC-f5ddeaf0, REQ-SEC-afabae00, REQ-FUNC-8ddf1f18, REQ-FUNC-6c209290, REQ-UX-3fabf199, REQ-UX-7b0b4db6, REQ-UX-2cdbd4c2, REQ-FUNC-bd4e68d6, REQ-UX-a4d7fecf
parent:
branch: master
base: 0651880115e8400c69655a5e72d827f8528e220b
opened: 2026-12-24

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

Problem: A verdict of the verifier (#102, #103) stands only in the approval comment, the PR/MR and
  the failure text. The job page shows neither the verdict nor the verifier's session (STATED
  Gitea #104, Goal; OBSERVED `Component_Verification.md`).
Desired outcome: a user sees on the job page what the verifier decided and why, and can read its
  session like any other (STATED #104).
Actors: users with access to the project; operators who turn the option on.
Primary scenario: A candidate is verified. The page shows "running", and the session can be opened
  live. The verifier requests changes. The page shows the verdict and says that the implementer
  corrects the change. After the next verification it shows "passed".
Examples: an AEGIS correction runs at the stages done, validate and perhaps build; the last verdict
  is then only in the journal (STATED task brief; OBSERVED `verification.begin_correction`).
Counterexamples: a round smaller than `max_rounds` does not mean that a correction follows; a job at
  `done` and `working` is not necessarily publishing (STATED task brief).
In scope: panel, session list and live view, activity entries, instructions during a verification,
  help and documentation in four languages (STATED #104 and task brief).
Out of scope: statistics about verdicts; comments on single lines in the PR (STATED #104); older
  defects (STATED task brief).
Constraints: default branch `master`, no branch, no push, targeted tests only, no real model calls,
  no rebuilt web bundle (STATED, user). No migrations or compatibility code (STATED #104).
Success signals: the eight "Done when" items of #104, each with a test (STATED).
Evidence: the record is removed from the evidence before each launch and saved before its journal
  event (OBSERVED `orchestrator._verify_candidate`). The launcher publishes a live marker only for
  sessions of the job's conversation, and the reader knows no `verify` name (OBSERVED
  `executor/launcher.py`, `web/executor_session.py`). The session that returns a rejected AEGIS task
  gets the queued instructions, although it may do nothing else and is outside the job's
  conversation (OBSERVED `orchestrator._launch_stage`, `prompts/recovery/verification-route.md`).
Assumptions: none.
Unknowns: none that block.
Decision-blocking questions: none. #104 lets an instruction reach the next implementation session or
  be refused. REQ-FUNC-6bfce004 already accepts it for each working job, so it is queued. After the
  job stopped working the existing refusal `job_not_working` applies.
Proposed behaviors: when no implementation session follows, the page says at the message that it was
  not delivered. The activity names a verifier launch and links its session.

## Requirement coverage

| # | Behavior | Requirement | Design | Proof |
|---|---|---|---|---|
| 1 | All states and fields of a verification | REQ-UX-98dadfd5 | `JobVerification.tsx` | browser, unit, API |
| 2 | A running correction names its verdict | REQ-UX-1b0de242 | status `correcting` | API both workflows, browser |
| 3 | A verdict for an earlier candidate says so | REQ-UX-cace6f88 | status `outdated` | API, browser |
| 4 | Opinion of a model, no repository tests | REQ-UX-7084fb4b | constant text of the panel | browser, unit |
| 5 | Panel only with a verification, also after the option is off | REQ-UX-4f74f98e | no setting is read | API, browser |
| 6 | An abandoned launch is not running | REQ-REL-0bfcab4b | status `interrupted` | API, browser |
| 7 | A damaged or foreign record is an error on the panel only | REQ-SEC-f7638763 | own route, strict readers | API, unit, browser |
| 8 | No access: nothing | REQ-SEC-f5ddeaf0 | `selected_job` | API |
| 9 | Model text is plain text | REQ-SEC-afabae00 | text nodes only | browser |
| 10 | Verifier sessions in the list, live and archived | REQ-FUNC-8ddf1f18 | live marker, name patterns | launcher, API, unit, browser |
| 11 | Separate sessions stay outside the conversation; only a verifier is live | REQ-FUNC-bd4e68d6 (revised) | `followed` in the launcher | launcher |
| 12 | Activity names verifier launches; they are no stage attempt | REQ-UX-a4d7fecf (revised) | timeline stage `verify` | API, unit |
| 13 | An instruction waits for the next implementation session | REQ-FUNC-6c209290 | held in the return session | conductor, both workflows |
| 14 | The page says where an instruction goes | REQ-UX-3fabf199 | note at the message box | browser, unit |
| 15 | An undelivered instruction is named | REQ-UX-7b0b4db6 | text at the message | browser, unit |
| 16 | Help | REQ-UX-2cdbd4c2 | `jobs.md#verification`, setting help | unit |

## Design

**Approach.** The server decides the state of a verification; the page only shows it. A new module
`web/job_verification.py` reads state and journal of one job and returns one closed status. Order:
a saved record wins, because ADORE removes it before each launch; then an open launch; then the last
verdict in the journal. So each point between two writes of the conductor gives a true state.
Rejected: deriving the state in the page from stage and timeline, because the stages differ between
the workflows and the page would have to repeat the rules of the conductor.

**Interfaces and data.** `GET /api/v1/jobs/{project}/{run}/verification` returns `project_id`,
`run_id` and `verification`: null, or `status` and `record`.

| Status | Meaning | Record |
|---|---|---|
| `running` | The last launch is a verifier without a result, and a conductor owns the working job | null |
| `interrupted` | The same without an owner, after the job left `working`, or after a Retry (REQ-REL-0bfcab4b) | null |
| `correcting` | Findings are open and the job works (REQ-UX-1b0de242) | the verdict that led to it |
| `correction_stopped` | Findings are open and the job does not work | the same |
| `current` | The verdict is about the stored candidate | it |
| `outdated` | It is about another fingerprint or target, or it was voided (REQ-UX-cace6f88) | it |

A conductor that finds a saved verdict which its journal does not name journals it first
(`_journal_saved_verdict`), because the state loses the verdict with a correction. `correcting` follows the
lifecycle, like the rest of the page. Ownership is the kernel lock of the job, asked only for an open launch. A record has `result`,
`reason`, `summary`, `findings`, `model`, `round` and `at`. It passes `verification.saved_record`,
wherever it comes from; otherwise 503 `verification_corrupt` (REQ-SEC-f7638763). The settings are not
read (REQ-UX-4f74f98e). Access is that of the job detail (REQ-SEC-f5ddeaf0).

**Sessions.** The launcher publishes the live marker for `verify-attempt-N` too; conversation and
arguments stay as they are (REQ-FUNC-bd4e68d6). Both readers accept `verify` as a session type
(REQ-FUNC-8ddf1f18). The timeline gives a verifier launch the stage `verify` and its own number, so
the activity can link it; `history.direct.attempt` stays that of the implementation
(REQ-UX-a4d7fecf). The page shows the texts of a verifier session as plain text (REQ-SEC-afabae00).

**Instructions.** `_launch_stage` gives the inbox to every session that implements. The session that
returns an AEGIS task after a verification gets neither text nor inbox, so the message waits for the
next one (REQ-FUNC-6c209290). Without the verifier that session is unchanged. While a verifier is
live, the message box explains the way of a message and offers only Queue message (REQ-UX-3fabf199).
A message that is still queued when the job no longer works says so (REQ-UX-7b0b4db6).

**Files and test seams.** `web/job_verification.py` (new), `web/{app,jobs,executor_session}.py`,
`executor/launcher.py`, `orchestrator.py`; `web/src/{JobVerification.tsx,verificationModel.ts,
verificationCopy.ts}` (new), `JobDetails.tsx`, `JobWorkspace.tsx`, `SessionView.tsx`,
`sessionModel.ts`, `jobModel.ts`, `InstructionComposer.tsx`, `instructionCopy.ts`, `errors.ts`, help.
Tests: `test_web_verification.py` (new), conductor tests of both workflows, `test_pi_rpc.py`,
`test_web_executor_session.py`, `test_web_jobs.py`; `verification.test.mjs` and
`jobVerification.spec.ts` (new).

**Risks and open decisions.** Asking for the job's lock takes it for a moment when nobody owns it.
It is asked only for a working job with an open launch, which has an owner in the normal case.

**Requirement map.** See the table; every row names its decision.

## Log

- 2026-12-24 frame: journal opened
- 2026-12-24 frame: completed; next specify (7 Done checklist item(s) left unticked)
- 2026-12-24 specify: completed; next design (7 Done checklist item(s) left unticked)
- 2026-12-24 design: completed; next build (6 Done checklist item(s) left unticked)
- 2026-12-24 build: Revised REQ-FUNC-bd4e68d6 (a verifier session is live) and REQ-UX-a4d7fecf (the activity names a verification) on purpose for #104.
- 2026-12-24 build: red: pytest test_pi_rpc -k verifier_is_live, test_web_executor_session -k followed_live exit 1 - no live marker for a verifier (REQ-FUNC-8ddf1f18, REQ-FUNC-bd4e68d6)
- 2026-12-24 build: green: pytest test_pi_rpc.py test_web_executor_session.py exit 0 (REQ-FUNC-8ddf1f18, REQ-FUNC-bd4e68d6)
- 2026-12-24 build: red: pytest test_web_verification.py exit 1 - no route (REQ-UX-1b0de242, REQ-UX-cace6f88, REQ-UX-4f74f98e, REQ-REL-0bfcab4b, REQ-SEC-f7638763, REQ-SEC-f5ddeaf0)
- 2026-12-24 build: green: pytest test_web_verification.py exit 0 (same requirements)
- 2026-12-24 build: red then green: pytest test_web_jobs.py -k verified_job - the activity names a verification (REQ-UX-a4d7fecf)
- 2026-12-24 build: red then green: pytest test_verification.py test_verification_aegis.py -k message - the session that returns the task took the message (REQ-FUNC-6c209290)
- 2026-12-24 build: green: node --test verification diagnosis errors jobs sessions; playwright jobVerification.spec.ts 13 passed; screenshots of all states, widths, themes and languages looked at (REQ-UX-98dadfd5, REQ-UX-1b0de242, REQ-UX-cace6f88, REQ-UX-7084fb4b, REQ-UX-4f74f98e, REQ-SEC-f7638763, REQ-SEC-afabae00, REQ-FUNC-8ddf1f18, REQ-UX-3fabf199, REQ-UX-7b0b4db6)
- 2026-12-24 build: red: node --test verification sessions jobs on a scratch copy with the help, setting help and models of HEAD exit 1 - help, session type and launch stage missing (REQ-UX-2cdbd4c2, REQ-FUNC-8ddf1f18, REQ-UX-a4d7fecf). DEVIATION build: this red run came after the change - the tests still tell both states apart
- 2026-12-24 build: green: node --test tests/*.test.mjs 223 passed; pytest test_web_verification test_web_executor_session test_web_jobs test_verification test_verification_aegis test_instructions test_pi_rpc exit 0 (all requirements); evolution reviewed: 51 paths, all named by the design or documentation
- 2026-12-24 build: correction of the last red line: the first scratch run failed for the help test on a missing JSON file; with a complete copy the three new tests fail for the expected reasons (help sections, verify session name, verify launch stage), 26 others pass
- 2026-12-24 build: red: playwright jobVerification.spec.ts (en) in a scratch copy with seven deliberate breaks (hint, markup, hidden error, no polling, empty panel, Markdown in the session, note at a delivered message): 7 of 7 fail; without them 7 of 7 pass (REQ-UX-98dadfd5, REQ-UX-7084fb4b, REQ-UX-4f74f98e, REQ-REL-0bfcab4b, REQ-SEC-f7638763, REQ-SEC-afabae00, REQ-FUNC-8ddf1f18, REQ-UX-3fabf199, REQ-UX-7b0b4db6)
- 2026-12-24 build: review: one independent round on the uncommitted change: a verdict reused after a kill was never journaled, so the panel called its correction damaged; the undelivered message vanished with another session selected; two texts not true in every case; three wrong sentences in the documentation
- 2026-12-24 build: red: pytest test_web_verification.py -k survives exit 1 - verification_corrupt after Retry in both workflows (REQ-UX-1b0de242, REQ-SEC-f7638763)
- 2026-12-24 build: green: pytest test_web_verification 71, test_verification 138, test_verification_aegis 78 passed; a scratch script that kills the conductor after every write (2 workflows, approval on and off) finds no false error any more (REQ-UX-1b0de242, REQ-SEC-f7638763)
- 2026-12-24 build: review fixes: verdict journaled by the next conductor; undelivered message shown at every session of a finished job (REQ-UX-7b0b4db6, browser test extended and the handover live to archive added); texts for a stopped correction and an interrupted verification; documentation. Accepted: correcting follows the lifecycle after a killed conductor, like the rest of the page, because asking for the lock could disturb a conductor that starts
- 2026-12-24 build: completed; next validate (6 Done checklist item(s) left unticked)
- 2026-12-24 validate: DEVIATION validate: affected tests, ruff, web unit and browser tests instead of check --strict --run - the user allows the full suite only at the end of the series
- 2026-12-24 validate: DEVIATION validate: the committed web bundle does not contain the panel and the new help - it is rebuilt once at the end of the series
- 2026-12-24 validate: DEVIATION validate: no recorded review verdicts - one independent review round, as the user asked; its fixes have tests that failed before them, but were not reviewed again
- 2026-12-24 validate: final: pytest of 11 affected modules exit 0 (1092 passed, 5 skipped); ruff exit 0 (two older E501 in web/e2e/server.py); node --test 223 passed; typecheck exit 0; playwright jobVerification, jobDetails, jobs, help 97 passed and jobDiagnosis 11 passed. Older defect: after jobDiagnosis.spec.ts two tests of jobs.spec.ts fail, also with the committed code (its events stay in the statistics projection)
- 2026-12-24 validate: correction of the final line: pytest covered 9 affected modules, not 11 - test_orchestrator, test_verification, test_web_verification, test_instructions, test_verification_aegis, test_pi_rpc, test_web_executor_session, test_web_jobs, test_prompts (1092 passed, 5 skipped)
- 2026-12-24 validate: correction of the kill script line: 238 of 240 cases pass and no case shows a false error on the panel; the two others (Direct, stopped at the first write) end in the script itself, because ADORE refuses to launch without dispatch.json. This is before any verification and not part of this change
- 2026-12-24 validate: older defects, not changed: jobDiagnosis.spec.ts disturbs jobs.spec.ts; the AEGIS return session runs without its conversation and its done-attempt archive is not in the session list; without the verifier a queued message still goes to that session
- 2026-12-24 validate: warnings accepted: review-state (see the review deviation), page size and repeated headings of web-interface.md and size of orchestrator.md existed before; no warning names another file of this change
- 2026-12-24 validate: completed; next done (2 Done checklist item(s) left unticked; review verdicts not both approved)
- 2026-12-24 done: correction of the warnings line: check --task also names 12 files of this change as uncovered-source (release note, copy, style, model of the shared panel, fixture and tests); accepted, because the requirements name the files that carry the rules

## Rulings


## State

status: done
reported: validate - completed
next: implementation guidance complete; commit, push and integration belong to the developer
must_read: .agentic/tasks/TASK-3a5e91d0.md
changed:
evidence: affected pytest modules, node --test, typecheck and playwright exit 0; no full suite (deviation)
issues:
spec_compliance:
implementation_quality:
review_round:

## Delivery report (2026-12-24)

- stage: validate; type: feature; branch: master
- requirements:
  - REQ-UX-98dadfd5 - Show the verification on the job page
  - REQ-UX-1b0de242 - Name the verdict that a running correction answers
  - REQ-UX-cace6f88 - Name a verdict for an earlier candidate
  - REQ-UX-7084fb4b - State what a verdict is worth
  - REQ-UX-4f74f98e - Show no verification panel without a verification
  - REQ-REL-0bfcab4b - Never show an abandoned verification as running
  - REQ-SEC-f7638763 - Refuse an unchecked verification record on its panel only
  - REQ-SEC-f5ddeaf0 - Limit a verification to users of its project
  - REQ-SEC-afabae00 - Show verifier text as inactive text
  - REQ-FUNC-8ddf1f18 - List verifier sessions as their own type
  - REQ-FUNC-6c209290 - Hold instructions during a verification for the next implementation session
  - REQ-UX-3fabf199 - Say where an instruction goes while a verifier runs
  - REQ-UX-7b0b4db6 - Name an instruction that reached no session
  - REQ-UX-2cdbd4c2 - Explain the verification panel and its cost in the help
  - REQ-FUNC-bd4e68d6 - Keep a session with its own options out of the job conversation
  - REQ-UX-a4d7fecf - Keep the job page readable with verification sessions
- deviations: 4 recorded
  - build: this red run came after the change - the tests still tell both states apart
  - validate: affected tests, ruff, web unit and browser tests instead of check --strict --run - the user allows the full suite only at the end of the series
  - validate: the committed web bundle does not contain the panel and the new help - it is rebuilt once at the end of the series
  - validate: no recorded review verdicts - one independent review round, as the user asked; its fixes have tests that failed before them, but were not reviewed again
- explicit review: enabled; spec_compliance=not recorded; implementation_quality=not recorded; review_round=not recorded
- diff vs task base 0651880: 86 file(s) changed, 3130 line(s) added
- checks: errors=0 warnings=46 notes=14
- checklist: 6/9 done; open: explicit review approved, when enabled; final `check --strict --run` result logged truthfully after the last edit; `report` appended
