"""Let a second model review a published version: the question, its verdict and the record.

People know it as the AI review. The conductor owns the session, the budget and what a verdict
leads to. Everything that reaches this module from the ticket, the candidate or a model is
untrusted. Whatever is not exactly a verdict is "not completed", never a pass.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
import json
import re
import textwrap
from typing import Any
import unicodedata

from adore.executor.answer import AnswerError, final_json_object
from adore.executor.base import GateRun
from adore.prompts import PromptCatalog
from adore.redaction import redact_text
from adore.state import RunState
from adore.util import utc_now_iso

RECORD_SCHEMA = 1
#: Stage name of a review in launch, usage and artifact events of the journal.
CONTEXT = "verify"
#: Name of the diff in the run's exchange folder while a reviewer runs, and its size limit.
DIFF_FILE = "verify.diff"
DIFF_BYTES = 1024 * 1024
#: Longest questions and answers of a job in the question of its review, together, in characters.
ANSWERS_CHARS = 32_000
PASS, CHANGES, NOT_COMPLETED = "pass", "changes_requested", "not_completed"
#: Why a review is not completed, as people read it. The last seven are the failure classes of
#: `GateRun.failure`.
REASONS = {
    "timeout": "time limit reached",
    "launch-budget": "launch budget reached",
    "budget": "active time or cost budget reached",
    "changed": "the job's files are no longer the published version",
    "answers": "the saved answers to the agent's questions are missing or damaged",
    "environment": "the environment of the job could not start",
    "interrupted": "ADORE was stopped during the review",
    "invalid-answer": "the model gave no valid verdict",
    "session-failed": "the session failed",
    "subscription": "the provider refused the subscription",
    "sign-in": "the provider sign-in was refused",
    "model": "the model is not available",
    "credential": "the provider refused the key",
    "rate-limit": "the usage limit of the provider was reached",
    "network": "the provider could not be reached",
    "provider": "the provider reported an error",
}
#: Provider errors that can be over a moment later.
TRANSIENT = frozenset({"network", "rate-limit"})
#: What requested changes lead to: a correction, or why there is none.
CORRECTION, ROUND_LIMIT, BUDGET = "correction", "round-limit", "budget"
MAX_FINDINGS = 20
#: Longest accepted texts, in characters; the question states them.
TEXT_CHARS, FILE_CHARS = 2000, 500

#: Key in `RunState.validation_evidence` for the findings that a revision has yet to deal with.
FINDINGS = "verification_findings"
#: What a review is about: the published commit, and the candidate and target it was made from.
_IDENTITY = ("commit", "fingerprint", "target")
#: Kind of the comment that answers a revision label without a revision.
LABEL_ANSWER = "revision-limit"
#: Kind of the comment about a revision round that published the version it started from, and
#: the journal event that this comment is posted.
UNCHANGED = "revision-unchanged"
#: Kind of the notice that a failed pipeline starts no repair of an unchanged version.
UNREPAIRED = "pipeline-unrepaired"
#: Longest report of the agent in that comment, and the entries of a task's log that it shows.
REPORT_CHARS, REPORT_ENTRIES = 2000, 5
_LINE_LIMIT = 2**31 - 1
_NOT_TEXT = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")
#: Unicode categories of controls, format characters, surrogates and separators of lines.
_INVISIBLE = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
_TEXT_CUT = "\n[ADORE cut the text here]"
_CUT_MARK = b"\n[ADORE cut the diff here; the list of changed files is complete]\n"
_SHORTENED = "    [shortened; the complete verdict is saved with the job]"
_REPORT_SHORTENED = "    [shortened; the rest is in the agent session of the job]"
_WRAP = 100


# The question


def question(prompts: PromptCatalog, *, iid: int, title: str, description: str,
             files: list[dict[str, str]], report: str, diff: str, cut: bool,
             deviations: list[str] | None = None,
             clarifications: list[dict[str, Any]] | None = None,
             redact: Callable[[str], str] = str) -> str:
    """
    Ask for a verdict about one published version.
    prompts: Loaded prompt catalog.
    iid, title, description: The ticket.
    files: Complete list of changed files, as `candidate_changes` returns it.
    report: The implementer's own summary and checks.
    diff: Path of the diff file as the session sees it.
    cut: Whether that file lacks the end of the diff.
    deviations: What the implementer recorded in its AEGIS task as a departure from the plan;
                None for a job without a task.
    clarifications: Rounds of `answered_questions`; without any the ticket alone is the order.
    redact: Masks the credential values that this session could know, in these rounds.
    Returns: The prompt; all input is one line of JSON inside it.
    """
    data: dict[str, Any] = {
        "ticket": {"number": iid, "title": title, "description": description}}
    order = prompts.render("verification/order-ticket.md")
    if clarifications:
        data["clarifications"] = _bounded_rounds(
            clarifications, lambda text: redact_text(redact(text)))
        order = prompts.render("verification/order-with-answers.md")
    data |= {"changed_files": files, "diff": {"file": diff, "complete": not cut},
             "implementer_report": report}
    records = ""
    if deviations is not None:
        data["recorded_deviations"] = deviations
        records = prompts.render("verification/task-records.md")
    return prompts.render("verification/question.md", input=_json_line(data), order=order,
                          records=records)


def answered_questions(events: Iterable[dict[str, Any]], rounds: list[dict[str, Any]],
                       ticket: str) -> list[dict[str, Any]]:
    """
    Join the agent's questions with the answers that ADORE accepted for them.
    events: Journal of the job. `parked` holds a question, `resumed` names an accepted round.
    rounds: `StateStore.clarifications` of the job.
    ticket: `content_hash` of the ticket as it is now.
    Returns: `question`, `answers` and `ticket_edited_since` of each round, oldest first. A
                question that nobody answered is not part of the order.
    Raises ValueError: A question or a whole round is missing.
    """
    questions, resumed = {}, set()
    for event in events:
        name, number = event.get("event"), event.get("round")
        if name == "parked" and type(number) is int:
            questions[number] = event.get("questions")
        elif name == "resumed" and type(number) is int:
            resumed.add(number)
    lost = resumed - {item["round"] for item in rounds}
    if lost:
        raise ValueError(f"the answers to question {min(lost)} are not saved")
    for item in rounds:
        if not isinstance(questions.get(item["round"]), str):
            raise ValueError(f"the journal lacks question {item['round']}")
    return [{"question": questions[item["round"]],
             "answers": [answer["text"] for answer in item["answers"]],
             "ticket_edited_since": item["ticket"] != ticket} for item in rounds]


def _bounded_rounds(rounds: list[dict[str, Any]], mask: Callable[[str], str]) -> dict[str, Any]:
    """Keep the newest text within ANSWERS_CHARS; it is masked before anything is cut."""
    kept, left, complete = [], ANSWERS_CHARS, True
    for item in reversed(rounds):
        asked, answers = mask(item["question"]), []
        left -= len(asked)
        for text in map(mask, reversed(item["answers"])):
            if len(text) > left:
                complete = False
                if left > len(_TEXT_CUT):
                    answers.append(text[:left - len(_TEXT_CUT)] + _TEXT_CUT)
                break
            answers.append(text)
            left -= len(text)
        if answers:
            kept.append({**item, "question": asked, "answers": answers[::-1]})
        if not complete:
            break
    return {"complete": complete, "rounds": kept[::-1]}


def bounded_patch(patch: bytes) -> tuple[bytes, bool]:
    """
    Limit a diff to DIFF_BYTES.
    Returns: The diff, or its complete first lines with a mark, and whether it was cut.
    """
    if len(patch) <= DIFF_BYTES:
        return patch, False
    kept = patch[:DIFF_BYTES - len(_CUT_MARK)]
    return kept[:kept.rfind(b"\n") + 1].removesuffix(b"\n") + _CUT_MARK, True


def _json_line(value: object) -> str:
    """JSON without a character that any reader takes for the end of the line."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    for separator in "\x85\u2028\u2029":
        text = text.replace(separator, f"\\u{ord(separator):04x}")
    return text


# The verdict


def read_result(gate: GateRun,
                redact: Callable[[str], str] = str) -> tuple[str, dict[str, Any] | None]:
    """
    Read what a review session ended with.
    redact: Masks the credential values that this session could know.
    Returns: "" and the verdict of `check_verdict`, or one of REASONS and None.
    """
    if gate.timed_out:
        return "timeout", None
    if gate.failure:
        return gate.failure if gate.failure in REASONS else "provider", None
    if not gate.ok:
        return "session-failed", None
    try:
        return "", check_verdict(final_json_object(gate.final_message), redact)
    except AnswerError:
        return "invalid-answer", None


def check_verdict(answer: dict[str, Any],
                  redact: Callable[[str], str] = str) -> dict[str, Any]:
    """
    Require the closed answer shape; nothing is repaired.
    answer: Untrusted JSON object of the model.
    redact: Masks known credential values in one text.
    Returns: `result`, `summary` and `findings`, the blocking ones first, with known and
                recognizable credentials masked.
    Raises AnswerError: Another shape, or a verdict that its findings contradict.
    """
    if set(answer) != {"verdict", "summary", "findings"}:
        raise AnswerError("the verdict has other fields than expected")
    _check_content(answer["verdict"], answer["summary"], answer["findings"])
    def masked(text: str, limit: int = TEXT_CHARS) -> str:
        """A mask can be longer than what it hides; the limit still holds."""
        return redact_text(redact(text))[:limit]

    findings = [{**item, "file": masked(item["file"], FILE_CHARS),
                 "problem": masked(item["problem"]), "expected": masked(item["expected"])}
                for item in answer["findings"]]
    return {"result": answer["verdict"], "summary": masked(answer["summary"]),
            "findings": sorted(findings, key=lambda item: item["severity"] != "blocking")}


def _check_content(result: object, summary: object, findings: object) -> None:
    """Require a result with its summary and findings, as answered and as saved."""
    if result not in (PASS, CHANGES):
        raise AnswerError("unknown verdict")
    _check_text(summary, TEXT_CHARS, "summary")
    if not isinstance(findings, list) or len(findings) > MAX_FINDINGS:
        raise AnswerError(f"findings is not a list of at most {MAX_FINDINGS} items")
    for item in findings:
        if not isinstance(item, dict) or set(item) != {
                "severity", "file", "line", "problem", "expected"}:
            raise AnswerError("a finding has other fields than expected")
        if item["severity"] not in ("blocking", "note"):
            raise AnswerError("unknown severity")
        _check_text(item["file"], FILE_CHARS, "file")
        if "\n" in item["file"]:
            raise AnswerError("file is not one line")
        if type(item["line"]) is not int or not 1 <= item["line"] <= _LINE_LIMIT:
            raise AnswerError("line is not a line number")
        _check_text(item["problem"], TEXT_CHARS, "problem")
        _check_text(item["expected"], TEXT_CHARS, "expected")
    if (result == CHANGES) != any(item["severity"] == "blocking" for item in findings):
        raise AnswerError("the verdict contradicts its findings")


def _check_text(value: object, limit: int, name: str) -> None:
    """Require readable text within its limit, without control characters."""
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise AnswerError(f"{name} is not a text of 1 to {limit} characters")
    if _NOT_TEXT.search(value):
        raise AnswerError(f"{name} contains control characters")


# The record in the run's journal


@dataclass(frozen=True)
class Review:
    """
    The last review of a job, as its journal tells it.
    commit, fingerprint, target: The published version it is about.
    record: Its result from `new_record`; None while it runs or after its conductor stopped.
    commented: Whether its comment is on the MR/PR.
    followed: Whether a revision started after its result.
    """

    commit: str
    fingerprint: str
    target: str
    record: dict[str, Any] | None = None
    commented: bool = False
    followed: bool = False

    def about(self, fingerprint: str, target: str) -> bool:
        """Whether this is the review of that version."""
        return (self.fingerprint, self.target) == (fingerprint, target)


def last_review(events: Iterable[dict[str, Any]], *, strict: bool = False) -> Review | None:
    """
    Find the last review in a journal.
    The conductor writes `verification-started` before it pays for anything, then
                `verification-result`, `verification-commented` and, for whatever reason a
                revision starts, `revision-started`.
    strict: Raise ValueError when its result is one that ADORE does not write, instead of
                taking the review for one without a result.
    """
    review, damaged = None, False
    for event in events:
        name = event.get("event")
        if name == "verification-started":
            identity = [event.get(key) for key in _IDENTITY]
            if all(isinstance(value, str) and value for value in identity):
                review, damaged = Review(*identity), False
        elif review is None:
            continue
        elif name == "verification-result":
            record = {key: value for key, value in event.items() if key not in ("ts", "event")}
            try:
                _check_record(record)
            except (AnswerError, TypeError, ValueError):
                damaged = True
                continue
            review = Review(*(record[key] for key in _IDENTITY), record=record)
            damaged = False
        elif name == "verification-commented":
            review = replace(review, commented=True)
        elif name == "revision-started":
            review = replace(review, followed=True)
    if strict and damaged:
        raise ValueError("unknown review record")
    return review


def refused_comments(events: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """
    Find the comments on the MR/PR that the forge refused and ADORE still wants to post.
    A started revision answers its label and has an end of its own, so a refused answer to that
                label and the refused comments about the round before it are over.
    Returns: The `comment-refused` event by kind of comment, oldest first.
    """
    refused: dict[str, dict[str, Any]] = {}
    for event in events:
        name, kind = event.get("event"), event.get("kind")
        if name == "comment-refused" and isinstance(kind, str):
            refused.setdefault(kind, event)
        elif name == "comment-settled":
            refused.pop(kind, None)
        elif name == "revision-started":
            refused.pop(LABEL_ANSWER, None)
            refused.pop(UNCHANGED, None)
            refused.pop(UNREPAIRED, None)
    return refused


def review_due(run: RunState, review: Review | None) -> bool:
    """
    Whether the version that a job published still needs a review.
    run: A job in review.
    review: Its last review; one that was started counts, whatever became of it.
    """
    return (bool(run.published_fingerprint and run.candidate_base_ref
                 and run.checkpoint_remote_commit)
            and not (review and review.about(run.published_fingerprint, run.candidate_base_ref)))


def left_unchanged(run: RunState, events: Iterable[dict[str, Any]]) -> bool:
    """
    Whether the last revision round published the version that it started from.
    `revision-task-created` names the version that was `published` when a round began. It is
                written before the round counts, so a stopped conductor cannot lose it.
    run: A job in review, so its last round is published.
    """
    began = ""
    for event in events:
        if (event.get("event") == "revision-task-created"
                and event.get("round") == run.review_rounds):
            began = event.get("published")
    return bool(began) and began == run.published_fingerprint


def unchanged_round(run: RunState, events: list[dict[str, Any]]) -> bool:
    """Whether people have yet to read that the last revision round changed nothing."""
    told = any(event.get("event") == UNCHANGED and event.get("round") == run.review_rounds
               for event in events)
    return not told and left_unchanged(run, events)


def findings_open(run: RunState, review: Review | None) -> bool:
    """Whether a revision round left the version as it is for which a review asked for changes."""
    return (review is not None and review.record is not None
            and review.record["result"] == CHANGES and run.lifecycle == "in-review"
            and review.fingerprint == run.published_fingerprint
            and run.review_rounds > review.record["round"])


def new_record(reason: str, verdict: dict[str, Any] | None, *, model: str, revisions: int,
               commit: str, fingerprint: str, target: str,
               follow_up: str = "") -> dict[str, Any]:
    """
    Describe one ended review.
    reason, verdict: Result of `read_result`, or a reason without a session.
    model: Model that ran; "" when no session was started.
    revisions: Revision rounds that the job had made.
    commit, fingerprint, target: The reviewed version.
    follow_up: What requested changes lead to; ignored for every other result.
    Returns: The closed record.
    """
    verdict = verdict or {"result": NOT_COMPLETED, "summary": "", "findings": []}
    return {"schema": RECORD_SCHEMA, "result": verdict["result"], "reason": reason,
            "summary": verdict["summary"], "findings": verdict["findings"],
            "follow_up": follow_up if verdict["result"] == CHANGES else "", "model": model,
            "round": revisions, "commit": commit, "fingerprint": fingerprint,
            "target": target, "at": utc_now_iso()}


def _check_record(record: dict[str, Any]) -> None:
    """Require the closed record; a violation raises AnswerError, TypeError or ValueError."""
    if (set(record) != {"schema", "result", "reason", "summary", "findings", "follow_up", "model",
                        "round", "commit", "fingerprint", "target", "at"}
            or type(record["schema"]) is not int or record["schema"] != RECORD_SCHEMA
            or type(record["round"]) is not int or record["round"] < 0
            or not all(isinstance(record[name], str)
                       for name in ("reason", "model", *_IDENTITY, "at"))
            or not all(record[name] for name in (*_IDENTITY, "at"))):
        raise ValueError("record fields")
    if record["follow_up"] not in (
            (CORRECTION, ROUND_LIMIT, BUDGET) if record["result"] == CHANGES else ("",)):
        raise ValueError("record with another next step")
    if record["result"] == NOT_COMPLETED:
        if record["reason"] not in REASONS or record["summary"] or record["findings"] != []:
            raise ValueError("record without a verdict")
    elif record["reason"]:
        raise ValueError("record with a verdict and a reason")
    else:
        _check_content(record["result"], record["summary"], record["findings"])


# The findings that a revision works on


def findings_evidence(record: dict[str, Any]) -> dict[str, Any]:
    """What a revision keeps in its validation evidence until the agent has the findings."""
    return {FINDINGS: {"summary": record["summary"], "findings": record["findings"]}}


def open_findings(evidence: dict[str, Any]) -> dict[str, Any]:
    """The part of validation evidence that a new implementation attempt still needs."""
    return {FINDINGS: evidence[FINDINGS]} if FINDINGS in evidence else {}


def findings_prompt(prompts: PromptCatalog, evidence: dict[str, Any]) -> str:
    """The open findings as literal data for the implementer, or "" without any."""
    if FINDINGS not in evidence:
        return ""
    return prompts.render("review/findings.md", findings=_json_line(evidence[FINDINGS]))


# Texts for people


def comment_text(record: dict[str, Any], next_step: str, limit: int) -> str:
    """
    Describe a review for the MR/PR.
    record: Record of `new_record`.
    next_step: What happens now, in ADORE's words.
    limit: Largest length of the result, at least 1500 characters.
    Returns: ADORE's own sentences. A verdict adds its summary and findings below them as an
                indented literal block, the blocking ones first.
    """
    model = f" (`{record['model']}`)" if record["model"] else ""
    state = {PASS: "passed", CHANGES: "changes requested"}.get(
        record["result"], f"not completed: {REASONS.get(record['reason'], '')}")
    opinion = "" if record["result"] == NOT_COMPLETED else " This is a model's opinion."
    head = (f"AI review of commit `{record['commit']}`: {state}{model}.{opinion} "
            f"ADORE ran no repository tests.\n\n{next_step}")
    if record["result"] == NOT_COMPLETED:
        return head
    parts = [record["summary"]]
    for severity, title in (("blocking", "Blocking findings"), ("note", "Notes")):
        found = [item for item in record["findings"] if item["severity"] == severity]
        if found:
            parts.append(f"{title}: {len(found)}")
        parts.extend(f"{number}. {item['file']}:{item['line']}\n{item['problem']}\n"
                     f"Expected: {item['expected']}" for number, item in enumerate(found, 1))
    return f"{head}\n\n{literal_block(chr(10).join(parts), limit - len(head) - 2)}"


def agent_report(run: RunState, redact: Callable[[str], str]) -> str:
    """
    What the agent reported about the last round, as a literal block, or "" without a text.
    A Direct job has a summary, an AEGIS job the newest entries of its task's log. Both are new
                in each round.
    redact: Masks the credential values that the job knows.
    """
    direct = run.workflow == "direct"
    report = run.validation_evidence.get("summary" if direct else "reported_checks")
    # Before anything is masked: what nobody sees could split a credential.
    text = "".join(char for char in (report if isinstance(report, str) else "")
                   if char in "\n\t" or unicodedata.category(char) not in _INVISIBLE).strip()
    if not direct:
        entries = text.split("\n")[-REPORT_ENTRIES:]
        while len(entries) > 1 and sum(map(len, entries)) > REPORT_CHARS * 3 // 4:
            del entries[0]
        text = "\n".join(entries)
    return literal_block(redact_text(redact(text)), REPORT_CHARS, _REPORT_SHORTENED)


def literal_block(text: str, limit: int, shortened: str = _SHORTENED) -> str:
    """
    Show untrusted text as an indented Markdown code block.
    Four spaces keep Markdown, mentions and forge commands from taking effect, and a
                broken comment opening keeps the text from posing as an ADORE marker.
    limit: Largest length of the result.
    shortened: Last line of a text that was cut.
    """
    lines = []
    for line in text.replace("<!--", "<! --").splitlines():
        lines += textwrap.wrap(line.expandtabs(4), _WRAP, initial_indent="    ",
                               subsequent_indent="    ") or [""]
    block = "\n".join(lines)
    if len(block) <= limit:
        return block
    kept = block[:limit - len(shortened) - 1]
    return f"{kept[:kept.rfind(chr(10))]}\n{shortened}"
