"""One failed job and a fake Pi that answers a diagnosis with a chosen text."""

import json
from pathlib import Path

from adore.config import Config, load_config
from adore.state import RunState, StateStore

from tests.execution_records import execution_record
from tests.test_model_connection import SECRET, Runtime, project

RUN_ID = "gitlab-mygroup-myproject-7"
FAILED_AT = "2026-12-24T10:00:00Z"
CODE = "BUDGET_EXHAUSTED"
ANSWER = {
    "category": "budget", "confidence": "high",
    "cause": "The job reached its limit of 40 launches.",
    "evidence": ["iteration budget reached (40/40)"],
    "next_steps": [{"action": "raise_budget", "text": "Raise the launch limit, then retry."}],
}


def answer_fixture(tmp_path: Path, text: str, *, stop: str = "stop") -> Path:
    """
    Record one Pi turn whose only assistant message is `text`.
    stop: Pi's stop reason of that message.
    Returns: The fixture file for the fake Pi.
    """
    usage = {"input": 1200, "output": 80, "cacheRead": 34, "cacheWrite": 0, "totalTokens": 1314}
    message = {"role": "assistant", "content": [{"type": "text", "text": text}],
               "usage": usage, "stopReason": stop}
    records = [
        ("stdin", {"id": "probe-1", "type": "prompt", "message": "question"}),
        ("stdout", {"id": "probe-1", "type": "response", "command": "prompt", "success": True,
                    "data": {"disposition": "started"}}),
        ("stdout", {"type": "agent_start"}), ("stdout", {"type": "turn_start"}),
        ("stdout", {"type": "message_end", "message": message}),
        ("stdout", {"type": "turn_end", "message": message}),
        ("stdout", {"type": "agent_end"}), ("stdout", {"type": "agent_settled", "aborted": False}),
        ("exit", {"returncode": 0}),
    ]
    path = tmp_path / "answer.jsonl"
    path.write_text("".join(json.dumps({"t_ms": 0, "dir": kind, "record": record}) + "\n"
                            for kind, record in records), encoding="utf-8")
    return path


def fake_runtime(tmp_path: Path, answer: object = ANSWER, *options: str, fixture: str = "",
                 stop: str = "stop", **settings) -> Runtime:
    """
    A fake container runtime.
    answer: Text, or a value sent as JSON, that the model replies with.
    options: Options of the fake Pi process.
    fixture: Recorded session to replay instead of an answer.
    """
    runtime = Runtime(tmp_path, fixture or "run_connection_test_endpoint", *options, **settings)
    if not fixture:
        text = answer if isinstance(answer, str) else json.dumps(answer)
        runtime.fixture = answer_fixture(tmp_path, text, stop=stop)
    return runtime


def failed_job(store: StateStore, *, at: str = FAILED_AT, code: str = CODE,
               evidence: str = "iteration budget reached (40/40)", **fields) -> RunState:
    """Persist a failed job with the journal event of its failure."""
    run = RunState(**{
        "run_id": RUN_ID, "ticket_iid": 7, "stage": "build", "lifecycle": "failed",
        "iterations": 40, "outcome": f"{code}: {evidence}", "execution": execution_record(),
        **fields})
    store.save(run)
    add_event(store, "immediate-failure", ts=at, code=code, evidence=evidence)
    return run


def add_event(store: StateStore, event: str, **details) -> None:
    """Append one journal event with a chosen time."""
    store.journal(RUN_ID, event, **details)


def recording(store: StateStore, *records: dict) -> Path:
    """Write the recording of the job's latest agent session."""
    folder = store.run_dir(RUN_ID) / "io"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "output.jsonl"
    path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    return path


def diagnosis_project(tmp_path: Path, monkeypatch, model: str = "",
                      thinking: str = "") -> tuple[Config, Path]:
    """
    An offline container project with a provider key.
    model, thinking: The [diagnosis] values; empty as in the example configuration.
    Returns: The loaded configuration and the path of its secret file.
    """
    profiles = project(tmp_path)
    path = profiles.config_path("alpha")
    text, section = path.read_text(encoding="utf-8"), "[diagnosis]\nenabled = false\n"
    unset = f'{section}model = ""\nthinking = ""\n'
    assert text.count(unset) == 1
    path.write_text(text.replace(
        unset, f'{section}model = "{model}"\nthinking = "{thinking}"\n'), encoding="utf-8")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    env_file = profiles.profile_dir("alpha") / ".env"
    env_file.write_text(f"OPENAI_API_KEY={SECRET}\n", encoding="utf-8")
    return load_config(path), env_file
