"""Let a second model check a finished candidate: the question, its verdict and the record.

The conductor owns the session, the budget and what a verdict leads to. Everything that
reaches this module from the ticket, the candidate or a model is untrusted. Whatever is not
exactly a verdict is "not completed", never a pass.
"""

from __future__ import annotations

from collections.abc import Callable
import json
import re
import textwrap
from typing import Any

from adore.executor.answer import AnswerError, final_json_object
from adore.executor.base import GateRun
from adore.prompts import PromptCatalog
from adore.redaction import redact_text
from adore.util import utc_now_iso

RECORD_SCHEMA = 1
#: Stage name of a verification in launch, usage and artifact events of the journal.
CONTEXT = "verify"
#: Name of the diff in the run's exchange folder while a verifier runs, and its size limit.
DIFF_FILE = "verify.diff"
DIFF_BYTES = 1024 * 1024
PASS, CHANGES, NOT_COMPLETED = "pass", "changes_requested", "not_completed"
#: Why a verification is not completed, as people read it; for them it is the AI review. The last
#: seven are the failure classes of `GateRun.failure`.
REASONS = {
    "timeout": "time limit reached",
    "launch-budget": "launch budget reached",
    "budget": "active time or cost budget reached",
    "changed": "the candidate changed during the AI review",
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
MAX_FINDINGS = 20
#: Longest accepted texts, in characters; the question states them.
TEXT_CHARS, FILE_CHARS = 2000, 500

_ROUND, _FINDINGS, _RECORD = "verification_round", "verification_findings", "verification"
#: What this module keeps in `RunState.validation_evidence`; it completes no candidate.
EVIDENCE_KEYS = frozenset({_ROUND, _FINDINGS, _RECORD})
_LINE_LIMIT = 2**31 - 1
_NOT_TEXT = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")
_CUT_MARK = b"\n[ADORE cut the diff here; the list of changed files is complete]\n"
_SHORTENED = "    [shortened; the complete verdict is saved with the job]"
_WRAP = 100


# The question


def question(prompts: PromptCatalog, *, iid: int, title: str, description: str,
             files: list[dict[str, str]], report: str, diff: str, cut: bool,
             deviations: list[str] | None = None) -> str:
    """
    Ask for a verdict about one candidate.
    prompts: Loaded prompt catalog.
    iid, title, description: The ticket.
    files: Complete list of changed files, as `candidate_changes` returns it.
    report: The implementer's own summary and checks.
    diff: Path of the diff file as the session sees it.
    cut: Whether that file lacks the end of the diff.
    deviations: What the implementer recorded in its AEGIS task as a departure from the plan;
                None for a job without a task.
    Returns: The prompt; all input is one line of JSON inside it.
    """
    data = {"ticket": {"number": iid, "title": title, "description": description},
            "changed_files": files, "diff": {"file": diff, "complete": not cut},
            "implementer_report": report}
    records = ""
    if deviations is not None:
        data["recorded_deviations"] = deviations
        records = prompts.render("verification/task-records.md")
    return prompts.render("verification/question.md", input=_json_line(data), records=records)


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
    Read what a verifier session ended with.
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


# The record in the run's validation evidence


def new_record(reason: str, verdict: dict[str, Any] | None, *, model: str, corrections: int,
               fingerprint: str, target: str) -> dict[str, Any]:
    """
    Describe one ended verification.
    reason, verdict: Result of `read_result`, or a reason without a session.
    model: Model that ran; "" when no session was started.
    corrections: Corrections made before this verification.
    fingerprint, target: The verified candidate and the target commit it contains.
    Returns: The closed record.
    """
    verdict = verdict or {"result": NOT_COMPLETED, "summary": "", "findings": []}
    return {"schema": RECORD_SCHEMA, "result": verdict["result"], "reason": reason,
            "summary": verdict["summary"], "findings": verdict["findings"], "model": model,
            "round": corrections, "fingerprint": fingerprint, "target": target,
            "at": utc_now_iso()}


def saved_record(evidence: dict[str, Any]) -> dict[str, Any] | None:
    """
    The verification saved with a candidate.
    evidence: `RunState.validation_evidence`.
    Returns: The record, whichever candidate it is about; None when there is none or when it
                is not one that ADORE writes.
    """
    record = evidence.get(_RECORD)
    try:
        _check_record(record)
    except (AnswerError, TypeError, ValueError):
        return None
    return record


def current_record(evidence: dict[str, Any], fingerprint: str,
                   target: str) -> dict[str, Any] | None:
    """The saved verification, only if it is about exactly this candidate and target commit."""
    record = saved_record(evidence)
    if record is None or (record["fingerprint"], record["target"]) != (fingerprint, target):
        return None
    return record


def _check_record(record: Any) -> None:
    """Require the closed record; a violation raises AnswerError, TypeError or ValueError."""
    if (not isinstance(record, dict) or set(record) != {
            "schema", "result", "reason", "summary", "findings", "model", "round",
            "fingerprint", "target", "at"}
            or type(record["schema"]) is not int or record["schema"] != RECORD_SCHEMA
            or type(record["round"]) is not int or record["round"] < 0
            or not all(isinstance(record[name], str)
                       for name in ("reason", "model", "fingerprint", "target", "at"))
            or not all(record[name] for name in ("fingerprint", "target", "at"))):
        raise ValueError("record fields")
    if record["result"] == NOT_COMPLETED:
        if record["reason"] not in REASONS or record["summary"] or record["findings"] != []:
            raise ValueError("record without a verdict")
    elif record["reason"]:
        raise ValueError("record with a verdict and a reason")
    else:
        _check_content(record["result"], record["summary"], record["findings"])


def valid_evidence(evidence: dict[str, Any]) -> bool:
    """Whether the verification part of saved evidence, if any, is as ADORE writes it."""
    corrections = evidence.get(_ROUND, 1)
    return (type(corrections) is int and corrections >= 1
            and (_RECORD not in evidence or saved_record(evidence) is not None))


# Correction rounds


def corrections_made(evidence: dict[str, Any]) -> int:
    """How often a verdict returned this candidate to build."""
    return evidence.get(_ROUND, 0)


def begin_correction(evidence: dict[str, Any], record: dict[str, Any]) -> None:
    """
    Replace a rejected candidate's evidence by the next round and its open findings.
    The report of a Direct job stays until the implementer writes a new one.
    """
    report = {name: evidence[name] for name in ("summary",) if name in evidence}
    corrections = corrections_made(evidence) + 1
    evidence.clear()
    evidence.update({**report, _ROUND: corrections, _FINDINGS: {
        "summary": record["summary"], "findings": record["findings"]}})


def lasting_evidence(evidence: dict[str, Any], *, findings: bool = True) -> dict[str, Any]:
    """
    What must survive when a candidate's evidence is dropped.
    findings: Whether the implementer has yet to deal with the open findings.
    Returns: Nothing for a job without a correction.
    """
    names = (_ROUND, _FINDINGS) if findings else (_ROUND,)
    return {name: evidence[name] for name in names if name in evidence}


def close_findings(evidence: dict[str, Any]) -> None:
    """Forget the open findings after an implementation attempt that ended well."""
    evidence.pop(_FINDINGS, None)


def has_open_findings(evidence: dict[str, Any]) -> bool:
    """Whether the implementer has yet to deal with the findings of a verdict."""
    return _FINDINGS in evidence


def correction_prompt(prompts: PromptCatalog, evidence: dict[str, Any],
                      task_id: str = "") -> str:
    """
    The open findings as literal data for the implementer.
    task_id: AEGIS task that the implementer corrects; "" in a Direct job.
    Returns: The request to deal with them, or "" without any.
    """
    if not has_open_findings(evidence):
        return ""
    return prompts.render(
        "recovery/verification-task.md" if task_id else "recovery/verification-findings.md",
        findings=_json_line(evidence[_FINDINGS]), task_id=task_id)


# Texts for people


def verdict_text(record: dict[str, Any], limit: int) -> str:
    """
    Describe a verification for a comment, a MR/PR or a failure message.
    record: Record from `saved_record` or `new_record`.
    limit: Largest length of the result, at least 500 characters.
    Returns: A few sentences in ADORE's words. A verdict adds its summary and findings as an
                indented literal block, the blocking ones first.
    """
    model = f" (`{record['model']}`)" if record["model"] else ""
    state = {PASS: "passed", CHANGES: "changes requested"}.get(
        record["result"], f"not completed: {REASONS.get(record['reason'], '')}")
    tests = "ADORE ran no repository tests."
    if record["result"] == NOT_COMPLETED:
        return f"AI review: {state}{model}. {tests}"
    head = f"AI review: {state}{model}. This is a model's opinion. {tests}"
    parts = [record["summary"]]
    for severity, title in (("blocking", "Blocking findings"), ("note", "Notes")):
        found = [item for item in record["findings"] if item["severity"] == severity]
        if found:
            parts.append(f"{title}: {len(found)}")
        parts.extend(f"{number}. {item['file']}:{item['line']}\n{item['problem']}\n"
                     f"Expected: {item['expected']}" for number, item in enumerate(found, 1))
    return f"{head}\n\n{literal_block(chr(10).join(parts), limit - len(head) - 2)}"


def literal_block(text: str, limit: int) -> str:
    """
    Show untrusted text as an indented Markdown code block.
    Four spaces keep Markdown, mentions and forge commands from taking effect, and a
                broken comment opening keeps the text from posing as an ADORE marker.
    limit: Largest length of the result.
    """
    lines = []
    for line in text.replace("<!--", "<! --").splitlines():
        lines += textwrap.wrap(line.expandtabs(4), _WRAP, initial_indent="    ",
                               subsequent_indent="    ") or [""]
    block = "\n".join(lines)
    if len(block) <= limit:
        return block
    kept = block[:limit - len(_SHORTENED) - 1]
    return f"{kept[:kept.rfind(chr(10))]}\n{_SHORTENED}"
