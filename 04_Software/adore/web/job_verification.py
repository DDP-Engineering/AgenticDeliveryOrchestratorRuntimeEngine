"""The verification of one job's candidate, as its page shows it."""

from hashlib import sha256

from adore import verification
from adore.state import RunState, StateError, StateStore
from adore.web.jobs import JobReadError, _object, _stamp, _text

_CORRUPT = "verification_corrupt"


def read_job_verification(store: StateStore, run_id: str, state_revision: str) -> dict | None:
    """
    What is known about the last verification of a job.
    store: Store of the authorized project.
    run_id: Checked run identity.
    state_revision: Exact state bytes that the authorization already read.
    Returns: None for a job without a verification, otherwise its `status` and `record`.
                The record is the checked verdict, or None while there is no result.
    Raises JobReadError: For a record that ADORE does not write, or a job that changes now.
    """
    try:
        events = store.read_journal(run_id)
        raw = (store.run_dir(run_id) / "state.json").read_bytes()
        if sha256(raw).hexdigest() != state_revision:
            raise JobReadError("job_snapshot_changed", 409)
        run = RunState.from_dict(_object(raw, "run_state_corrupt"))
        if not verification.valid_evidence(run.validation_evidence):
            raise JobReadError(_CORRUPT)
        status, record = _status(run, events, store)
        return None if status is None else {"status": status, "record": record and _shown(record)}
    except FileNotFoundError as exc:
        raise JobReadError("job_snapshot_changed", 409) from exc
    except (OSError, StateError) as exc:
        raise JobReadError("run_state_corrupt") from exc


def _status(run: RunState, events: list[dict],
            store: StateStore) -> tuple[str | None, dict | None]:
    """
    Derive the status from what the conductor saves, in its order of writes.
    It removes the saved verdict before each launch and saves a new one before the journal names
    it, so a saved verdict is always the last one. During a correction only the journal holds it.
    """
    evidence, working = run.validation_evidence, run.lifecycle == "working"
    launched = retried = superseded = False
    verdict = None
    for event in events:
        name = event.get("event")
        if name == "stage-launch":
            launched, retried = event.get("stage") == verification.CONTEXT, False
        elif name == "operator-retry":
            retried = True
        elif name in {"verification-result", "verification-discarded"}:
            launched, verdict = False, event
            superseded = name == "verification-discarded"
        elif name == "verification-correction":
            superseded = True
    record = verification.saved_record(evidence)
    if record is None:
        if launched:
            # Only the lock of the job tells a conductor that works from one that was killed.
            owned = working and not retried and store.run_locked(run.run_id)
            return ("running" if owned else "interrupted"), None
        correcting = verification.has_open_findings(evidence)
        if verdict is None and not correcting:
            return None, None
        record = verification.saved_record({"verification": {
            name: value for name, value in (verdict or {}).items()
            if name not in {"ts", "event"}}})
        if record is None or correcting and record["result"] != verification.CHANGES:
            raise JobReadError(_CORRUPT)
        if correcting:
            return ("correcting" if working else "correction_stopped"), record
        if superseded:
            return "outdated", record
    current = (record["fingerprint"], record["target"]) == (
        run.candidate_fingerprint, run.candidate_base_ref)
    return ("current" if current else "outdated"), record


def _shown(record: dict) -> dict:
    """The fields of a checked record that people read; its texts stay plain text."""
    at = _stamp(record["at"], _CORRUPT)
    return {**{name: record[name] for name in (
        "result", "reason", "summary", "findings", "round")},
        "model": _text(record["model"], _CORRUPT), "at": at}
