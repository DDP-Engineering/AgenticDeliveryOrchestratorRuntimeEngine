"""Ask a model why a failed job failed and save its checked answer with the job.

A diagnosis only reads the job. It takes no lock, so the job can be retried or deleted
at any moment, and it writes one file of its own: `diagnosis.json`.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import asdict, dataclass
import json
import math
import os
from pathlib import Path
import re
import subprocess
from typing import Any
from urllib.parse import quote

from adore import chatgpt
from adore.config import (
    FORGE_CREDENTIAL_ENV,
    Config,
    diagnosis_level_issue,
    diagnosis_model,
)
from adore.executor.answer import (
    AnswerError,
    final_json_object,
    message_text,
    session_records,
)
from adore.executor.base import NO_TOOLS, SessionOptions
from adore.executor.one_shot import run_one_shot
from adore.executor.pi_rpc import PERSIST_TOTAL_BYTES
from adore.isolation import IsolationError, changed_names
from adore.pi_providers import CHATGPT, secret_names
from adore.prompts import PromptCatalog
from adore.redaction import redact_text
from adore.state import RunState, StateError, StateStore
from adore.util import (
    ANSI_ESCAPE,
    CommandRunner,
    is_linked,
    load_env_file,
    read_agent_file,
    utc_now_iso,
)

RECORD_SCHEMA = 1
#: Largest evidence packet, as UTF-8 bytes of its JSON text.
PACKET_BYTES = 64 * 1024
CATEGORIES = ("project_code", "ticket_unclear", "environment", "credentials", "budget",
              "integration_conflict", "provider", "adore_defect", "unknown")
CONFIDENCES = ("low", "medium", "high")
#: Shown to the user; ADORE never performs one.
ACTIONS = ("retry", "raise_budget", "edit_ticket", "fix_environment", "resolve_conflict",
           "sign_in", "contact_admin")
#: Why a diagnosis is unavailable: the reasons of `run_one_shot`, then two of its own.
REASONS = (
    "cancelled", "timeout", "image-missing", "cli-missing", "credential-missing",
    "credential-invalid", "sign-in-required", "subscription-refused", "usage-limit",
    "model-unavailable", "connection-failed", "rate-limited", "provider-error",
    "invalid-response", "runtime-error", "invalid-answer", "cleanup-unconfirmed",
)
#: Longest accepted answer texts, in characters, and lists, in items.
CAUSE_CHARS, EVIDENCE_CHARS, STEP_CHARS, LIST_ITEMS = 2000, 500, 1000, 10
#: Shortest known value that is masked; shorter ones would remove ordinary words.
SECRET_CHARS = 4
#: Largest session recording that is read; its writer stops a little above its own limit.
RECORDING_BYTES = PERSIST_TOTAL_BYTES + 4096

_FAILURE_EVENTS = frozenset({"stage-failed", "immediate-failure", "failed",
                             "notification-blocked"})
_JOURNAL_EVENTS = 40
_EVENT_BYTES = 4096
_SETUP_SECONDS = 60
_GIT_SECONDS = 30
_NATIVE_LEFT = ("the native session or its temporary folder adore-local-probe-* "
                "could not be confirmed as removed")
_MARK = " [shortened] "
_REDACTED = "[REDACTED]"
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
_NOT_TEXT = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")
_USAGE = ("input", "output", "cache_read", "cache_write", "turns")


class DiagnosisError(RuntimeError):
    """The job cannot be diagnosed now; no model was asked and nothing was saved."""


@dataclass(frozen=True)
class Failure:
    """
    One recorded failure of a job.
    at: Time of the journal event that recorded it.
    code: Stable error code, such as `BUDGET_EXHAUSTED`.
    """

    at: str
    code: str


@dataclass(frozen=True)
class DiagnosisResult:
    """
    What one diagnosis ended with.
    record: The closed record, as `diagnosis.json` holds it.
    saved: `saved`; `deleted` when the job no longer exists; `superseded` when the
             job failed again and already has a diagnosis of that newer failure.
    current: Whether the diagnosed failure is still the job's current one.
    detail: Safe explanation of an unavailable diagnosis; never saved.
    """

    record: dict[str, Any]
    saved: str
    current: bool
    detail: str = ""


def recorded_failure(store: StateStore, run_id: str) -> Failure | None:
    """
    The failure a job is stopped at.
    store: State of the project.
    run_id: Untrusted run identifier.
    Returns: Time and code of the failure behind the job's outcome. None when the job is
                not failed, or was reset or abandoned by an operator without a code.
    Raises FileNotFoundError: The job does not exist.
    Raises StateError: Unsafe run ID or unreadable job state.
    """
    return _snapshot(store, run_id)[2]


def _snapshot(store: StateStore, run_id: str) -> tuple[RunState, list[dict], Failure | None]:
    """Read the job, its journal events and the failure they record."""
    store.diagnosis_path(run_id)  # Refuses a name that leaves the job folders.
    run = store.load(run_id)
    if not all(isinstance(value, str) for value in (run.outcome, run.worktree, run.base_ref)):
        raise StateError(f"corrupt state.json for run {run_id!r}: outcome, worktree and base_ref "
                         "must be text")
    events = [event for event in store.read_journal(run_id) if isinstance(event, dict)]
    code = run.outcome.partition(":")[0]
    if run.lifecycle != "failed" or not code:
        return run, events, None
    for event in reversed(events):
        if event.get("event") == "operator-retry":
            break
        # A later event with another code, such as a failed status comment, is not it.
        if (event.get("event") in _FAILURE_EVENTS and event.get("code") == code
                and isinstance(event.get("ts"), str) and event["ts"]):
            return run, events, Failure(event["ts"], code)
    return run, events, None


def is_current(record: dict[str, Any], failure: Failure | None) -> bool:
    """
    Whether a saved diagnosis explains the job's current failure.
    record: Record from `read_diagnosis`.
    failure: Result of `recorded_failure`.
    Returns: False for a diagnosis of an earlier failure.
    """
    return failure is not None and record["failure"] == asdict(failure)


def read_diagnosis(store: StateStore, run_id: str) -> dict[str, Any] | None:
    """
    Read a job's saved diagnosis; `is_current` tells whether it is old.
    store: State of the project.
    run_id: Untrusted run identifier.
    Returns: The closed record, or None when the job has none.
    Raises StateError: Unsafe run ID, or a record of another shape.
    """
    record = store.load_diagnosis(run_id)
    if record is not None:
        try:
            _check_record(record)
        except ValueError as exc:
            raise StateError("invalid diagnosis record; inspect or delete "
                             f"{store.diagnosis_path(run_id)}") from exc
    return record


def diagnose(
    config: Config,
    store: StateStore,
    run_id: str,
    runner: CommandRunner,
    env_file: str | Path,
    *,
    popen=subprocess.Popen,
    cancelled: Callable[[], bool] | None = None,
    chatgpt_dir: Path | None = None,
    cleanup: Callable[[], AbstractContextManager] = nullcontext,
) -> DiagnosisResult:
    """
    Explain a failed job with one model question and save the result.
    `[diagnosis] enabled` is not read here: it is for the automatic start.
    config: Validated project configuration.
    store: State of the project; no lock is taken and only the diagnosis is written.
    run_id: Untrusted run identifier.
    runner: External command boundary, also for the read-only Git calls.
    env_file: The project's executor secret file.
    popen: Process factory of the container's streaming `exec -i`.
    cancelled: Asked while the session is prepared and runs.
    chatgpt_dir: The server's ChatGPT credential directory (default: ADORE home).
    cleanup: Context the container cleanup commands run in.
    Returns: The record and what happened to it. An unavailable diagnosis is a result.
    Raises DiagnosisError: Unknown job, no recorded failure, a job that changed while its
                evidence was read, or a thinking level its model does not support.
    Raises StateError: Unsafe run ID, unreadable job state or unavailable storage.
    """
    try:
        run, events, failure = _snapshot(store, run_id)
    except FileNotFoundError as exc:
        raise DiagnosisError(f"job {run_id} does not exist") from exc
    if failure is None:
        raise DiagnosisError(
            f"job {run_id} has no recorded failure to explain (lifecycle {run.lifecycle})")
    if issue := diagnosis_level_issue(config):
        raise DiagnosisError(issue)
    clean = _Cleaner(_known_secrets(config, env_file, chatgpt_dir))
    packet = evidence_packet(config, run, events, failure, store.run_dir(run_id), clean, runner)
    if _state_now(store, run_id) != (run.created_at, failure):
        raise DiagnosisError(f"job {run_id} changed while its evidence was read")

    model, thinking = diagnosis_model(config)
    timeout = config.diagnosis.timeout_seconds
    usage = answer = None
    detail = ""
    try:
        result = run_one_shot(
            config, runner, Path(env_file),
            PromptCatalog().render("diagnosis/question.md", evidence=packet),
            name="adore-diagnosis", timeout=timeout, total_seconds=timeout + _SETUP_SECONDS,
            options=SessionOptions(tools=NO_TOOLS, model=model, thinking=thinking),
            cancelled=cancelled, popen=popen, chatgpt_dir=chatgpt_dir, cleanup=cleanup)
    except IsolationError as exc:
        reason, detail = "cleanup-unconfirmed", clean.text(str(exc), 2000)
    else:
        reason = result.reason
        if result.session is not None:
            usage = asdict(result.session.usage)
        if not result.released:
            reason, detail = "cleanup-unconfirmed", _NATIVE_LEFT
        elif not reason:
            try:
                answer = clean.answer(check_answer(final_json_object(result.session.output)))
            except AnswerError as exc:
                reason, detail = "invalid-answer", str(exc)
    record = {
        "schema": RECORD_SCHEMA, "failure": asdict(failure), "created_at": utc_now_iso(),
        "model": model, "status": "unavailable" if reason else "completed", "reason": reason,
        "usage": usage, "answer": answer,
    }
    created_at, current = _state_now(store, run_id)
    if created_at != run.created_at:
        # Deleted, or deleted and started again under the same name.
        return DiagnosisResult(record, "deleted", False, detail)
    if current != failure and _has_diagnosis_of(store, run_id, current):
        return DiagnosisResult(record, "superseded", False, detail)
    saved = store.save_diagnosis(run_id, record)
    return DiagnosisResult(record, "saved" if saved else "deleted",
                           saved and current == failure, detail)


def _state_now(store: StateStore, run_id: str) -> tuple[str | None, Failure | None]:
    """Creation time and recorded failure of the job now; the time is None when it is gone."""
    try:
        run, _, failure = _snapshot(store, run_id)
    except FileNotFoundError:
        return None, None
    return run.created_at, failure


def _has_diagnosis_of(store: StateStore, run_id: str, failure: Failure | None) -> bool:
    """Whether the job already has a readable diagnosis of this failure."""
    try:
        record = read_diagnosis(store, run_id)
    except StateError:
        return False
    return record is not None and is_current(record, failure)


# The answer and the record


def check_answer(answer: dict[str, Any]) -> dict[str, Any]:
    """
    Accept only the exact shape of a diagnosis answer.
    answer: Decoded, untrusted JSON object.
    Returns: The same object.
    Raises AnswerError: Another field, value, type or length, or control characters.
    """
    if set(answer) != {"category", "confidence", "cause", "evidence", "next_steps"}:
        raise AnswerError("the answer does not have exactly the expected fields")
    if answer["category"] not in CATEGORIES:
        raise AnswerError("the answer names an unknown category")
    if answer["confidence"] not in CONFIDENCES:
        raise AnswerError("the answer names an unknown confidence")
    _check_text(answer["cause"], CAUSE_CHARS, "cause")
    for name in ("evidence", "next_steps"):
        if not isinstance(answer[name], list) or len(answer[name]) > LIST_ITEMS:
            raise AnswerError(f"{name} is not a list of at most {LIST_ITEMS} items")
    for item in answer["evidence"]:
        _check_text(item, EVIDENCE_CHARS, "evidence")
    for step in answer["next_steps"]:
        if not isinstance(step, dict) or set(step) != {"action", "text"}:
            raise AnswerError("a next step does not have exactly the expected fields")
        if step["action"] not in ACTIONS:
            raise AnswerError("the answer names an unknown action")
        _check_text(step["text"], STEP_CHARS, "a next step")
    return answer


def _check_text(value: object, limit: int, name: str) -> None:
    """Require readable text within its limit, without control characters."""
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise AnswerError(f"{name} is not a text of 1 to {limit} characters")
    if _NOT_TEXT.search(value):
        raise AnswerError(f"{name} contains control characters")


def _check_record(record: dict[str, Any]) -> None:
    """Require the closed record schema; a violation raises ValueError."""
    if (set(record) != {"schema", "failure", "created_at", "model", "status", "reason",
                        "usage", "answer"}
            or type(record["schema"]) is not int or record["schema"] != RECORD_SCHEMA):
        raise ValueError("record fields")
    failure, usage = record["failure"], record["usage"]
    if not isinstance(failure, dict) or set(failure) != {"at", "code"}:
        raise ValueError("failure")
    if not all(isinstance(value, str) and value
               for value in (*failure.values(), record["created_at"], record["model"])):
        raise ValueError("record texts")
    if usage is not None and (
            not isinstance(usage, dict) or set(usage) != {*_USAGE, "complete"}
            or type(usage["complete"]) is not bool
            or not all(type(usage[name]) is int and usage[name] >= 0 for name in _USAGE)):
        raise ValueError("usage")
    if record["status"] == "completed" and record["reason"] == "":
        if not isinstance(record["answer"], dict):
            raise ValueError("answer")
        check_answer(record["answer"])
    elif (record["status"] != "unavailable" or record["reason"] not in REASONS
            or record["answer"] is not None):
        raise ValueError("status")


# The evidence


def _known_secrets(config: Config, env_file: str | Path, chatgpt_dir: Path | None) -> set[str]:
    """
    Every credential value ADORE knows for this project, from SECRET_CHARS characters on.
    env_file: The project's secret file; all its values count as secret.
    chatgpt_dir: The server's ChatGPT credential directory (default: ADORE home).
    Returns: Literal values, also as they appear inside JSON text and in a URL.
    """
    saved = load_env_file(env_file)
    found = set(saved.values())
    if config.executor.provider == CHATGPT:
        found |= chatgpt.stored_tokens(chatgpt_dir or chatgpt.credential_dir())
    for name in (*secret_names(config.executor, config.execution.backend), *FORGE_CREDENTIAL_ENV):
        found.add(os.environ.get(name, ""))
    # This variable holds the name of another one, which holds the token.
    for source in (saved, os.environ):
        found.add(os.environ.get(source.get("AZURE_DEVOPS_EXT_PAT_VAR", ""), ""))
    values = {value for value in found if len(value) >= SECRET_CHARS}
    return values | {form for value in values
                     for form in (json.dumps(value)[1:-1], quote(value, safe=""))}


class _Cleaner:
    """Turns untrusted text into bounded text without known or recognizable credentials."""

    def __init__(self, secrets: set[str]) -> None:
        """
        Prepare the literal replacements.
        secrets: Known credential values; a longer one is replaced first.
        """
        self._secrets = sorted(secrets, key=len, reverse=True)

    def _redact(self, value: str) -> str:
        """Mask known values, then recognizable ones."""
        for secret in self._secrets:
            value = value.replace(secret, _REDACTED)
        return redact_text(value)

    def text(self, value: str, limit: int) -> str:
        """
        Clean one text: control characters first, credentials next, the cut last.
        So neither a colour code nor the cut can hide a credential from its pattern.
        limit: Largest result in UTF-8 bytes; the middle of a longer text is left out.
        """
        value = ANSI_ESCAPE.sub("", value).replace("\u2028", "\n").replace("\u2029", "\n")
        raw = self._redact(_CONTROL.sub("", value).encode("utf-8", "replace").decode("utf-8"))
        data = raw.encode("utf-8")
        if len(data) <= limit:
            return raw
        half = (limit - len(_MARK)) // 2
        return (data[:half].decode("utf-8", "ignore") + _MARK
                + data[-half:].decode("utf-8", "ignore"))

    def value(self, item: Any, limit: int, *, depth: int = 0, secret: bool = False) -> Any:
        """
        Clean a JSON value from the job's records, including its keys.
        limit: Largest single text in UTF-8 bytes.
        secret: The value belongs to a key that names a credential.
        """
        if isinstance(item, str):
            return _REDACTED if secret and item else self.text(item, limit)
        if isinstance(item, float) and not math.isfinite(item):
            return str(item)
        if not isinstance(item, (dict, list)):
            return item
        if depth == 4:
            return _MARK.strip()
        if isinstance(item, list):
            return [self.value(child, limit, depth=depth + 1, secret=secret)
                    for child in item[:20]]
        return {self.text(str(key), 100): self.value(
            child, limit, depth=depth + 1, secret=secret or _names_credential(str(key)))
            for key, child in list(item.items())[:40]}

    def answer(self, answer: dict[str, Any]) -> dict[str, Any]:
        """Mask a credential that a checked answer repeats, within the same limits."""
        def mask(value: str, limit: int) -> str:
            return self._redact(value)[:limit]

        return {**answer, "cause": mask(answer["cause"], CAUSE_CHARS),
                "evidence": [mask(item, EVIDENCE_CHARS) for item in answer["evidence"]],
                "next_steps": [{**step, "text": mask(step["text"], STEP_CHARS)}
                               for step in answer["next_steps"]]}


def _names_credential(key: str) -> bool:
    """Whether the redaction patterns treat values of this key as credentials."""
    pair = key + "=value"
    return redact_text(pair) != pair


def evidence_packet(config: Config, run: RunState, events: Sequence[dict], failure: Failure,
                    folder: Path, clean: _Cleaner, runner: CommandRunner) -> str:
    """
    Collect the closed list of evidence about a failed job.
    config: Project configuration with the limits in force.
    run: The failed job.
    events: Its journal events in order.
    failure: The failure to explain.
    folder: The job's state folder with the recording of its latest agent session.
    clean: Removes credentials and bounds each text.
    runner: Command boundary for the read-only Git calls.
    Returns: One line of JSON of at most PACKET_BYTES.
    """
    plan = run.execution["plan"]
    names = _worktree_names(run, runner)
    files: dict[str, Any] = {"available": names is not None}
    if names is not None:
        for kind, found in zip(("changed", "conflicts"), names, strict=True):
            files[kind] = [clean.text(name, 300) for name in sorted(found)[:100]]
            files[kind + "_total"] = len(found)
    budgets = config.budgets
    packet = {
        "job": {"stage": run.stage, "backend": plan["backend"],
                "image": clean.text(plan["image"], 500),
                "model": clean.text(str(config.executor.model), 200)},
        "failure": {"at": clean.text(failure.at, 100), "code": clean.text(failure.code, 200),
                    "outcome": clean.text(run.outcome, 4000),
                    "history": [clean.value(item, 1000) for item in run.failure_history[-10:]]},
        "limits": {
            "launches": {"used": run.iterations, "limit": budgets.max_iterations},
            "work_seconds": {"used": int(run.active_work_seconds(utc_now_iso())),
                             "limit": budgets.max_wall_clock_seconds},
            "launch_seconds": {"limit": config.workflow.stage_timeout_overrides.get(
                run.stage, budgets.per_gate_timeout_seconds)},
            "files": {"used": files.get("changed_total"), "limit": budgets.max_files_touched}},
        "journal": [_event(event, clean) for event in events[-_JOURNAL_EVENTS:]],
        "session": _session_end(folder, clean),
        "files": files,
    }
    return _fit(packet)


def _fit(packet: dict[str, Any]) -> str:
    """
    Encode the packet, leaving out list items until it fits.
    The oldest journal events go first; the newest one stays. Every other part is
                bounded so that it fits without the lists.
    """
    files = packet["files"]
    for items, oldest_first, keep in (
            (packet["journal"], True, 1), (files.get("changed", []), False, 0),
            (files.get("conflicts", []), False, 0), (packet["failure"]["history"], True, 0)):
        while len(items) > keep:
            text = _encoded(packet)
            if len(text.encode("utf-8")) <= PACKET_BYTES:
                return text
            items.pop(0 if oldest_first else -1)
    return _encoded(packet)


def _encoded(value: object) -> str:
    """One line of compact JSON; line breaks inside texts are escaped."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _event(event: dict, clean: _Cleaner) -> dict:
    """One journal event within its share of the packet."""
    for limit in (1000, 200):
        value = clean.value(event, limit)
        if len(_encoded(value).encode("utf-8")) <= _EVENT_BYTES:
            return value
    return {**{key: clean.text(str(event.get(key, "")), 200) for key in ("ts", "event")},
            "shortened": True}


def _session_end(folder: Path, clean: _Cleaner) -> dict[str, Any]:
    """
    The last assistant message and last tool error of the latest agent session.
    The agent can write this folder, so links and oversized files are not read.
    """
    path = folder / "io" / "output.jsonl"
    try:
        raw = None if is_linked(path.parent.lstat()) else read_agent_file(path, RECORDING_BYTES)
    except OSError:
        raw = None
    if raw is None:
        return {"available": False}
    message, error = "", None
    for record in session_records(raw.decode("utf-8", "replace")):
        kind = record.get("type")
        if kind == "message_end" and isinstance(record.get("message"), dict):
            last = record["message"]
            if last.get("role") == "assistant":
                message = message_text(last).strip() or str(
                    last.get("errorMessage") or "") or message
        elif kind == "tool_execution_end" and record.get("isError") is True:
            result = record.get("result")
            error = (str(record.get("toolName", "")),
                     message_text(result) if isinstance(result, dict) else "")
    return {"available": True, "last_message": clean.text(message, 6000),
            "last_tool_error": None if error is None else {
                "tool": clean.text(error[0], 200), "text": clean.text(error[1], 6000)}}


def _worktree_names(run: RunState, runner: CommandRunner) -> tuple[set[str], set[str]] | None:
    """
    Names of the job's changed files and of its files in conflict.
    Git writes nothing here, not even its index, so a retry can work meanwhile.
    Returns: Both sets, or None when the worktree or its history cannot be read.
    """
    if not run.worktree or not run.base_ref or not Path(run.worktree).is_dir():
        return None
    worktree = os.path.abspath(run.worktree)
    # The explicit work tree wins over a container path left in the clone's configuration.
    command = ["git", "--no-optional-locks", "-C", worktree, "--work-tree", worktree,
               "-c", "core.fsmonitor=false"]
    outputs = []
    for args in (("diff", "--name-only", "-z", f"{run.base_ref}...HEAD"),
                 ("status", "--porcelain", "-z"),
                 ("diff", "--name-only", "--diff-filter=U", "-z")):
        result = runner([*command, *args], timeout=_GIT_SECONDS)
        if not result.ok:
            return None
        outputs.append(result.stdout)
    return changed_names(outputs[0], outputs[1]), {name for name in outputs[2].split("\0") if name}
