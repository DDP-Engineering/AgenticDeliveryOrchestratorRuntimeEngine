"""The AI review of one job's published version, as its page shows it."""

from hashlib import sha256

from adore import verification
from adore.state import RunState, StateError, StateStore
from adore.web.jobs import JobReadError, _object, _stamp, _text

_CORRUPT = "verification_corrupt"


def read_job_verification(store: StateStore, run_id: str, state_revision: str, *,
                          enabled: bool | None) -> dict | None:
    """
    What is known about the last AI review of a job.
    store: Store of the authorized project.
    run_id: Checked run identity.
    state_revision: Exact state bytes that the authorization already read.
    enabled: Whether the project has its published versions reviewed now; None when unknown.
    Returns: None for a job without a review, otherwise its `status`, the `commit` it is about
                and the checked `record`, which is None while there is no result.
    Raises JobReadError: For a record that ADORE does not write, or a job that changes now.
    """
    try:
        events = store.read_journal(run_id)
        raw = (store.run_dir(run_id) / "state.json").read_bytes()
        if sha256(raw).hexdigest() != state_revision:
            raise JobReadError("job_snapshot_changed", 409)
        run = RunState.from_dict(_object(raw, "run_state_corrupt"))
        try:
            review = verification.last_review(events, strict=True)
        except ValueError as exc:
            raise JobReadError(_CORRUPT) from exc
        if enabled and run.lifecycle == "in-review" and verification.review_due(run, review):
            return {"status": "waiting", "commit": _text(run.checkpoint_remote_commit, _CORRUPT),
                    "record": None}
        if review is None:
            return None
        return {"status": _status(run, review, store, enabled),
                "commit": _text(review.commit, _CORRUPT),
                "record": review.record and _shown(review.record)}
    except FileNotFoundError as exc:
        raise JobReadError("job_snapshot_changed", 409) from exc
    except (OSError, StateError) as exc:
        raise JobReadError("run_state_corrupt") from exc


def _status(run: RunState, review: verification.Review, store: StateStore,
            enabled: bool | None) -> str:
    """Tell what became of a review that was started."""
    if review.record is None:
        # Only the lock of the job tells a conductor that works from one that was killed.
        owned = run.lifecycle == "in-review" and store.run_locked(run.run_id)
        return "running" if owned else "interrupted"
    if review.fingerprint != run.published_fingerprint:
        return "earlier"
    if review.record["result"] == verification.CHANGES:
        if run.lifecycle == "working" and review.followed:
            return "correcting"
        if run.lifecycle == "in-review" and run.review_rounds > review.record["round"]:
            return "unchanged"  # A revision had the findings and published the same version.
        if (run.lifecycle == "in-review" and enabled is False
                and review.record["follow_up"] == verification.CORRECTION):
            return "switched-off"  # The correction starts only while the option is on.
    return "current"


def _shown(record: dict) -> dict:
    """The fields of a checked record that people read; its texts stay plain text."""
    at = _stamp(record["at"], _CORRUPT)
    return {**{name: record[name] for name in (
        "result", "reason", "summary", "findings", "follow_up", "round")},
        "model": _text(record["model"], _CORRUPT), "at": at}
