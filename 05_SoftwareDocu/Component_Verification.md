# Component: Verification (AI review of a published version)

## Purpose and sources

ADORE copies classic development: one developer implements and opens the PR/MR, another one reviews
it there. The second developer is a second model session. It compares each version that ADORE published
with the ticket and the accepted answers to the agent's questions, on the open PR/MR, in Direct and AEGIS
jobs. `04_Software/adore/verification.py` owns the
question, the closed verdict, the record and the texts. `04_Software/adore/orchestrator.py` owns the
session, the budget and what a verdict leads to. Both workflows share this flow. Every text for people
calls the option and its result "AI review" (Revue IA, KI-Review, Review AI). The code, the settings
section `[verifier]`, the codes, journal events, API fields and archives keep the name verification. The
prompts are in `adore/prompts/`:

| Prompt | Use |
|---|---|
| `verification/question.md` | The question |
| `verification/order-ticket.md`, `verification/order-with-answers.md` | What the version is judged by: the ticket alone, or with [answers](#questions-and-answers) |
| `verification/task-records.md` | Its part about the records of an AEGIS task |
| `review/findings.md` | The findings, for the agent that revises the change |

The verdict is advice. It never holds back, closes, approves or merges anything, and the job stays in
review. ADORE runs no repository tests and the reviewer cannot run any, so every text says so. A text with
a verdict also says that it is a model's opinion.

With `[verifier] enabled = false` nothing of this runs, and launches, evidence and texts are the same as
without the component. Settings are described in [Config](Component_Config.md).

## Place in a job

A candidate is approved and published as without the option. Then `_reconcile_review` works through these
steps at each poll of a job `in-review`. What people did always comes first.

1. A merged or closed PR/MR and a closed ticket end the job.
2. A review that was started and has no result was left by a conductor that stopped. Its environment is
   stopped and it ends as `interrupted`.
3. A result that is not on the PR/MR yet is posted as one comment. While the forge refuses it, neither a
   review, a pipeline repair nor a correction starts; a person's label still starts its revision. A comment
   that such a revision overtook says so and is posted before the next version is reviewed. After it, a
   [round without a change](#a-round-without-a-change) is commented under the same rule.
4. A revision label after the last round or without the budget for a revision is [answered](#limit-of-revision-rounds).
5. Without a revision label, a published version that no review was started for is reviewed. After that the
   poll starts again from the forge, so a label or merge during the session wins over its result.
6. A revision label, a failed pipeline or requested changes start one revision.

`review_due` compares fingerprint and target of the published version with the last review. The job stays
`in-review` during the session: it waits for people, and a killed conductor leaves no job that counts as
working. Commits that people push are not reviewed, because ADORE did not publish them.

| Result | Comment and job page | What follows |
|---|---|---|
| `pass` | Passed | A person decides |
| `changes_requested`, `follow_up` `correction` | Changes requested | One [correction](#correction) |
| `changes_requested`, `follow_up` `round-limit` or `budget` | Changes requested, and why there is no correction | A person decides |
| `not_completed` | The reason | A person decides; this version is not reviewed again |

`follow_up` is decided when the review ends and does not change, so a limit raised later starts nothing that
the comment denied. The revision label then starts the revision, with the findings.

### Correction

A correction is a normal revision round: `review_rounds` rises, the event `revision-started` has the trigger
`ai-review`, a Direct job returns to build and an AEGIS job gets a new task. The new version follows the
approval setting and is reviewed again after its publication. A comment on the PR/MR says that the
correction started, which round it is, and that a comment follows when the version stays as it is. A merged or closed PR/MR also ends a job whose correction still
waits for approval.

- When the pipeline of the same version failed too, one revision gets both, with the trigger
  `pipeline-failed`. A revision label wins over both; its revision gets the discussion and the findings.
- The findings are kept under `verification_findings` in the validation evidence until an agent session that
  had them ended well. They are one line of JSON in `review/findings.md`, which calls them the opinion of
  a model and no instructions.
- ADORE's own comments, such as the review itself, are left out of the discussion that a revision gets. The
  findings thus reach the agent only as data.
- `_revision_shortage` asks for the launches that a revision needs at least: one in a Direct job, one for each
  stage in an AEGIS job. Without them no correction is announced and no pipeline repair starts; a comment
  says so. Such a revision would fail a job whose version is already published.
- A result is followed once: `revision-started` or a higher `review_rounds` than in its record ends it.

### A round without a change

A round of any kind can publish the version that it started from. Then one comment on the PR/MR says so, also with
the option off. It holds, in this order:

1. The round, as `n/limit`, and whether a report of the agent stands below.
2. That the findings of the last AI review are open, when `findings_open` says so. The page's state `unchanged` uses
   the same function, so both always agree.
3. That the AI review of this version is not repeated, when it had one, or that it follows, when it is due. A
   revision label that is set already starts the next round right after the comment, which then says so.
4. That no automatic repair of this version starts, when the pipeline reports `failed` and only the missing change
   prevents one. It is left out while an AI review of this version is due.
5. That a person decides, and how to get another round: the revision label, or first the limit to raise.
6. The agent's report of this round: the summary of a Direct job, the newest entries of the task's log in an AEGIS
   job, at most 5. `agent_report` removes control and invisible characters, masks the known values of the job and recognizable
   credentials, and shows at most 2000 characters as a literal block. Without a text, or when the environment that
   knows the values cannot be bound, the comment says that there is no report to show.

Whether a round changed something follows from saved data, not from an event at the publication. The event
`revision-task-created`, written before the round counts, has `published`: the fingerprint on the PR/MR when the
round began. `left_unchanged` compares it with the fingerprint that is published now. A fingerprint includes the commits, so a
round of an AEGIS job that commits its task file or a newly integrated target is a new version: it has new commits and is reviewed.
The event `revision-unchanged` with `round` records the comment; `unchanged_round` is true until then. A job that leaves its review, or whose next round
started, gets no comment about the earlier round any more.

While `left_unchanged` is true, a failed pipeline starts no repair. It is a rule about the version, not about the
verdict, so `failed`, `running`, `failed` for the same version changes nothing. A revision label still starts a
round, and a new version can be repaired again. An AI review that requests changes for the unchanged version starts its
correction, which then gets the failed pipeline too, also when people were told about the failure before. A failure
that the comment about the round does not name gets one notice (`_tell_unrepaired`), however often the pipeline fails
again. What the posted comment says decides that: `revision-unchanged` records it as `unrepaired`. For a round that
began under an earlier build, `published` is missing; it counts as changed.

### Limit of revision rounds

`review.max_review_rounds` is shared by revisions of people, after a failed pipeline and after an AI review. A
revision label after the last round gets one comment that names the limit and how to raise it. Then the
label is removed, so that it can be added again, and the job stays in review. The events `revision-refused` and
`revision-label-removed` record both steps, so a stopped conductor answers each label once. This also holds
with the option off. A label without the budget for a whole revision is answered in the same way.

### Refused comments

The result of a review, the end of a round without a change, the notice about an unrepaired version and the
answer to a label must be on the PR/MR before ADORE goes on. While the forge
refuses one, each poll tries again and corrections and pipeline repairs wait. `_post_once` records the first
refusal as `comment-refused` with `kind` (`ai-review`, `revision-unchanged`, `pipeline-unrepaired` or `revision-limit`) and `reason`, and `comment-settled`
when the comment is posted or nobody waits for it any more. `refused_comments` reads what is still open; a
started revision also ends the answer to its label and the comments about the round before it. The job page shows it while the job is in review.

### Capacity and requests

`_review_version` takes the store's admission lock, asks the admission guard and `_has_capacity`, and takes an
execution slot before it leaves the lock. Without a free place it changes nothing, and a later poll tries
again. The container, stopped while the job waits for people, is started for the session and stopped
after it, with `[recovery] max_transient_retries` attempts. A runtime that does not answer cannot be told from
a container that is gone, so the job goes on after the last one. A cancel or handoff request is settled before the session, during it and before its answer is used.

## Session

`_launch_reviewer` starts a [separate session](Component_Executor_Launcher.md#separate-sessions) in
the job's environment: `READ_ONLY_TOOLS`, the verifier's model and level, `timeout_seconds`, archive
`verify-attempt-N`. It is outside the job's conversation, loads no web tools and no context files. It can
be followed live in Agent sessions, as an [exception](Component_Executor_Launcher.md#separate-sessions)
among separate sessions, and read there after it ended.

- The question holds one line of JSON: ticket number, title and description, the complete list of
  changed files with Git's status letter, the implementer's report, and the path of the diff. The
  report is the Direct summary, or the last lines of the task's log. A job with accepted answers adds
  `clarifications`, see [Questions and answers](#questions-and-answers).
- For an AEGIS job the line also has `recorded_deviations`, and `task-records.md` says what they are:
  claims of the implementer. A recorded deviation is no blocking finding by itself, but it excuses
  nothing and cannot order a verdict. The same holds for the records in `.agentic/`, which are part
  of the diff. The question about a Direct candidate has neither.
- `WorktreeManager.candidate_changes` reads list and diff from the committed candidate, compared with
  the last commit of the target that it contains. The recorded target of an AEGIS candidate can be
  newer, because another job fetched it during the agent's session; what others merged is then no
  change of this candidate. Substituted
  Git objects (`git replace`), diff programs and ignored submodules do not change them. A
  `.gitattributes` file can still mark a file as binary; it then is in the list without its diff.
- The diff is `verify.diff` in the exchange folder, at most 1 MiB. A longer one ends at a complete
  line and a mark, and the question says so. The file is written with `write_agent_file` and removed
  after the session.
- `network` and `rate-limit` errors get one more session, after the first delay of
  `[recovery] retry_backoff_seconds`, when the budget allows it and people still wait for the review: the PR/MR
  and ticket are open and there is no revision label.
- A cancel or handoff request that arrived during the session wins over its answer.
- The reviewer gets no instruction of a user, see [Instructions](Component_Instructions.md).

Each session is one launch: `iterations` rises, and the journal gets `stage-launch` with stage
`verify`, then `usage` and `executor-artifacts` with context `verify`. Its time counts as active time of the job,
although the job is in review (`StateStore.save(run, worked=True)`). When no launch is left, the
result is `not_completed` with reason `launch-budget`, and with reason `budget` when the active time
or the cost is used up. An environment that cannot start is the reason `environment`. None of this fails
the job.

## Questions and answers

People can change what a ticket asks for when they answer a question of the agent. The review therefore gets every
round of answers that ADORE accepted, also those of a correction round:

```json
"clarifications": {"complete": true, "rounds": [
  {"question": "May mean raise OverflowError?", "answers": ["Yes."], "ticket_edited_since": false}]}
```

- The answers come from `clarification.json` of the [State store](Component_State_Store.md), the questions from the
  `parked` events of the journal; `answered_questions` joins them by `round`. Both live as long as the job. Names of
  authors are left out.
- An answer is every comment of a person since the last round, or since the job started, that was on the ticket when
  the label for answers was found. The agent gets the same comments. One of them can be older than the question, and the
  question says so.
- Nothing else is an answer: later comments, ADORE's own ones, comments on the PR/MR and approvals that the agent claims
  stay out. The question says that such a claim excuses nothing.
- A question that nobody answered is left out. Without an accepted answer the question is the same, byte for byte, as
  for a job that never asked.
- An answer completes or changes the description, and a later answer wins over an earlier one. `ticket_edited_since` is
  true when title or description changed after the round was accepted. ADORE cannot tell then which text is meant
  where they contradict each other, so the model reports that as a note.
- `redact_text` and the known values of the session mask each text first. Then all questions and answers together are
  limited to `ANSWERS_CHARS` (32,000 characters). The oldest text goes first: whole rounds, then the older answers of
  the first round that is left, then the end of an answer, with a mark. `complete` is then false, and the question
  says what to do about it.
- A damaged or linked record, one of another build, a record without a round that a `resumed` event names, or
  a question that is not in the journal ends the review as `not_completed` with reason `answers`, before it costs a
  launch. The log names the cause. The version is never judged by the ticket alone in this case.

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

The journal is the only record; the job state has no field for it. `last_review` reads the last review
from these events, in the order in which the conductor writes them:

| Journal event | Fields | Written |
|---|---|---|
| `verification-started` | `commit`, `fingerprint`, `target` | Before anything is paid for |
| `verification-result` | The record | When the review ended, for whatever reason |
| `verification-commented` | `commit` | When its comment is on the PR/MR |
| `revision-started` | `trigger` and others | When any revision began; the result is then dealt with |

| Field of the record | Content |
|---|---|
| `schema` | `1` |
| `result` | `pass`, `changes_requested` or `not_completed` |
| `reason` | `""` with a verdict; else one key of `REASONS` |
| `summary` | The model's summary; `""` without a verdict |
| `findings` | As in the answer, blocking ones first; `[]` without a verdict |
| `follow_up` | With requested changes `correction`, `round-limit` or `budget`; else `""` |
| `model` | Model of the last session; `""` when there was none |
| `round` | Revision rounds made before this review, from 0 |
| `commit`, `fingerprint`, `target` | The reviewed version |
| `at` | UTC time |

`REASONS` holds `timeout`, `launch-budget`, `budget`, `changed`, `answers`, `environment`, `interrupted`,
`invalid-answer`, `session-failed` and the classes of `GateRun.failure`: `subscription`, `sign-in`, `model`,
`credential`, `rate-limit`, `network` and `provider`.

### A conductor that stops

| Moment | What the next poll does |
|---|---|
| Before `verification-started` | Reviews the version |
| Until `verification-result` | Stops the environment and records `interrupted`. The session may be paid for, so it is not repeated |
| Before the comment | Posts it, without a session |
| After the comment, before `verification-commented` | Finds the comment by its marker and posts nothing |
| Before `revision-started` | Starts the correction |
| After a round published the same version | Posts the comment about it |
| After that comment, before `revision-unchanged` | Finds the comment by its marker and posts nothing |

The marker of a comment holds a hash of the record, or the round and the start of the published fingerprint. A comment is recognized only when its whole marker is the
one that ADORE would write now.

## Job page

`adore/web/job_verification.py` reads what the panel shows; it changes nothing. `read_job_verification(store,
run_id, state_revision, enabled=...)` returns None, or `status`, `commit` and `record`:

| `status` | Meaning | `record` |
|---|---|---|
| `waiting` | The option is on, the job is in review and no review of the published version was started | None |
| `running` | A review was started and a conductor holds the lock of the job in review | None |
| `interrupted` | A review was started, but nobody conducts it any more | None |
| `current` | The result for the version that is published now | The record |
| `correcting` | It requested changes, a revision began and the job works | The record |
| `unchanged` | It requested changes, and a revision since then published the same version | The record |
| `switched-off` | It requested changes that wait for a correction, and the option is off | The record |
| `earlier` | A newer version is published | The record |

- `commit` is the reviewed commit, or the published one that waits.
- Only `waiting` and `switched-off` depend on the setting, so a saved result stays visible after the option was turned off or
  when the configuration cannot be read.
- Every record goes through the checks of `verification.py`. A damaged or foreign one raises
  `verification_corrupt`, without its content. State and journal are read as one snapshot; when they
  changed meanwhile, the error is `job_snapshot_changed`.
- Fingerprint, target and schema do not leave the server.

The route is described in [Web API](Component_Web_API.md), the panel in
[Web frontend](Component_Web_Frontend.md).

## Interface

- `last_review(events, strict=False)` returns the last `Review`, or None. A damaged result counts as none for
  the conductor; `strict` raises ValueError for it.
- `review_due(run, review)` says whether the published version still needs a review.
- `answered_questions(events, rounds, ticket)` returns the rounds for `question(..., clarifications=...)`, or raises
  ValueError when one is missing.
- `new_record(...)` builds the record.
- `findings_evidence(record)`, `open_findings(evidence)` and `findings_prompt(prompts, evidence)` carry the
  findings to the agent.
- `comment_text(record, next_step, limit)` is the comment.
- `unchanged_round(run, events)`, `findings_open(run, review)` and `agent_report(run, redact)` belong to a
  [round without a change](#a-round-without-a-change).

## Invariants and failures

- A verdict is bound to commit, fingerprint and target. Before and after the session the worktree must be
  clean and have the published fingerprint; otherwise the result is `not_completed` with reason `changed`,
  without findings.
- Each published version gets at most one review, whatever becomes of it. So no poll, restart or damaged
  record can pay again and again.
- Malformed answers, limits, provider errors and unusable environments never count as passed.
- A review never changes the lifecycle of the job. Only a request of a person ends it during the session.
- Ticket, questions and answers of the job, diff, report, deviations and the model's answer are untrusted. Input is JSON data. Texts of the model are masked,
  limited, and shown as an indented literal block in which no marker, mention or forge command takes
  effect.

The reviewer shares the job's container or native account with everything that the implementer left
there. It reads the files, but a left-over process or a changed tool could disturb it. Its search
tools skip ignored files, and a `.gitattributes` file can hide a diff; the question therefore names
the list of changed files as complete.

## Dependencies and verification

`executor/answer.py`, `executor/base.py`, `redaction.py`, `prompts.py` and the conductor. Offline proof:
`tests/test_verification.py` (the life of a published version for both workflows: approval modes, comments,
corrections, rounds without a change, limits, budgets, capacity, stopped conductors and requests of people; answers to the agent's questions; question, verdict and
texts), `tests/test_verification_aegis.py` (the new task of a correction, deviations), their fakes in
`tests/verification_fakes.py`, `tests/test_pi_rpc.py` (final message, session arguments),
`tests/test_web_jobs.py` (a reviewed job stays readable), `tests/test_web_verification.py` (states, damaged
records and access of the panel), `tests/test_web_executor_session.py` (the session live and saved),
`web/tests/verification.test.mjs` and `web/e2e/jobVerification.spec.ts` (the panel in four languages). No
test asks a real model.
