"""Select which failed job of one project is diagnosed next."""

from __future__ import annotations

from collections.abc import Callable, Collection
import logging
import math
from pathlib import Path

from adore.config import Config
from adore.diagnosis import (
    awaits_diagnosis,
    close_diagnosis,
    is_current,
    read_diagnosis,
    recorded_failure,
)
from adore.state import StateError, StateStore

LOG = logging.getLogger(__name__)
#: Seconds a stopped diagnosis has to remove its container or native scope.
STOP_SECONDS = 8
#: Seconds after which a job that could not be read is looked at again.
RETRY_SECONDS = 60


class DiagnosisQueue:
    """
    The waiting diagnoses of one project, read from the jobs' own files.
    Nothing is kept between two workers. A job is looked at again only after its state or
    its diagnosis changed, because the journals of a long history are not small.
    """

    def __init__(self, clock: Callable[[], float]) -> None:
        self.clock = clock
        self.not_before = 0.0
        #: Job -> its files as last seen, and until when they need no second look.
        self._settled: dict[str, tuple[tuple, float]] = {}

    def next(self, store: StateStore, config: Config, run_ids: Collection[str],
             owned: Collection[str]) -> str | None:
        """
        Name the next job; call it only while no diagnosis of the project runs.
        A record that still says `running` was left by an earlier worker. It is closed, and
        the next start waits until that worker's process must have ended.
        run_ids: Current jobs of the project.
        owned: Jobs that another process of the worker still conducts.
        Returns: Run ID, a user's request before the oldest failure; None when none waits.
        """
        waiting = []
        for run_id in run_ids:
            # Read before the state itself, so that a change in between is seen next time.
            seen = (config.diagnosis.enabled, _version(store.run_dir(run_id) / "state.json"),
                    _version(store.diagnosis_path(run_id)))
            before, until = self._settled.get(run_id, (None, 0.0))
            if before == seen and self.clock() < until:
                continue
            try:
                # Asked first: a job that nobody conducts now has saved everything it will.
                busy = run_id in owned or store.run_locked(run_id)
                order = self._order(store, config, run_id)
            except (OSError, StateError) as exc:
                if before != seen:
                    LOG.warning("no diagnosis of %s: %s", run_id, exc)
                self._settled[run_id] = seen, self.clock() + RETRY_SECONDS
                continue
            if busy:
                continue
            if order is None:
                self._settled[run_id] = seen, math.inf
            else:
                waiting.append((*order, run_id))
        self._settled = {run_id: self._settled[run_id]
                         for run_id in run_ids if run_id in self._settled}
        return min(waiting)[-1] if waiting and self.clock() >= self.not_before else None

    def _order(self, store: StateStore, config: Config, run_id: str) -> tuple[bool, str] | None:
        """
        Place of one job in the queue, or None when it needs no diagnosis now.
        Raises OSError/StateError: The job's files cannot be read or written now.
        """
        try:
            record = read_diagnosis(store, run_id)
            if record is not None and record["status"] == "running":
                close_diagnosis(store, run_id, record, "cancelled")
                self.not_before = self.clock() + STOP_SECONDS
                return None
            if record is not None and record["status"] == "requested":
                if config.diagnosis.enabled and is_current(
                        record, recorded_failure(store, run_id)):
                    return False, record["created_at"]
                close_diagnosis(store, run_id, record, "cancelled")
                return None
            if not config.diagnosis.enabled or store.load(run_id).lifecycle != "failed":
                return None
            failure = awaits_diagnosis(store, run_id)
        except FileNotFoundError:
            return None
        return None if failure is None else (True, failure.at)


def _version(path: Path) -> tuple[int, int, int] | None:
    """What changes whenever ADORE replaces the file; None while it cannot be seen."""
    try:
        info = path.stat()
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size, info.st_ino
