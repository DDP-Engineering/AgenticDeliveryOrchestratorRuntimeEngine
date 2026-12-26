"""Find out whether ADORE works on something, and pause its pickups while the release changes."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass, field
import os
from pathlib import Path
import sqlite3
import time

from .layout import ServerError, now, say, sync_folder
from .services import WORKER, read_service, run

#: Job states in which ADORE itself works on the job. In the others it waits for a person:
#: the container is stopped and no process is left, so such a job may stay during an update or
#: a rollback.
ACTIVE_LIFECYCLES = ("working", "publishing", "handoff-pending")
#: Checks of tickets and waiting jobs start every minute or so and take a few seconds.
_SHORT_WORK_SECONDS = 60
#: The content of a pause that belongs to this command. ADORE writes only the time.
_PAUSE_MARK = " adore-server update\n"


@dataclass
class ActiveWork:
    """
    Jobs and operations in progress, and what could not be read.
    jobs: Also a waiting job whose forge state a process checks at this moment.
    working: How many of the jobs are in an active state.
    busy: Workers with a running process, which may be about to start a job.
    """

    jobs: list[str] = field(default_factory=list)
    working: int = 0
    running: int = 0
    waiting: int = 0
    busy: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    def lines(self, *, worker: bool) -> list[str]:
        """
        Everything that stops an update or a rollback, one line each.
        worker: The worker service runs. Without it nothing works on a job or an operation; the
        next worker continues them from their saved state, as after a restart of the server.
        """
        found = [f"job {job}" for job in self.jobs] if worker else []
        if worker and (self.running or self.waiting):
            found.append(f"operations: {self.running} running, {self.waiting} waiting")
        return (found + [f"{name} is busy" for name in self.busy]
                + [f"cannot read {problem}" for problem in self.problems])


def read_active_work(home: Path) -> ActiveWork:
    """
    Find active jobs and operations; reads only and takes no lock of a job.
    home: ADORE data folder.
    Returns: The findings; every unreadable part is a problem, never "no work".
    """
    from adore.profiles import ProfileStore
    from adore.state import StateError, StateStore
    from adore.web.ownership import WebStoreError, process_birth

    work = ActiveWork()
    profiles = ProfileStore(home)
    projects = {item.project_id: item for item in profiles.list_profiles()}
    work.problems += [f"project {name}" for name in profiles.invalid_profiles()]
    conducted: set[tuple[str, str]] = set()
    database = home / "web.db"
    if not database.exists():
        work.problems.append(f"the database {database} (it is missing)")
    else:
        try:
            connection = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=5)
            try:
                owners = connection.execute(
                    "SELECT o.role, o.project_id, o.run_id, o.activity, p.pid, p.birth "
                    "FROM worker_owners o JOIN worker_processes p ON p.owner_id = o.id "
                    "WHERE o.status = 'active' AND o.role <> 'supervisor'").fetchall()
                counts = dict(connection.execute(
                    "SELECT status, COUNT(*) FROM operations "
                    "WHERE status IN ('pending', 'running') GROUP BY status").fetchall())
            finally:
                connection.close()
            work.running, work.waiting = counts.get("running", 0), counts.get("pending", 0)
            alive = [(role, project, run_id, activity)
                     for role, project, run_id, activity, pid, birth in owners
                     if process_birth(pid) == birth]
            conducted = {(project, run_id) for role, project, run_id, _ in alive if role == "run"}
            work.busy = sorted({
                f"the worker of {projects[project].name}" if project in projects
                else "the settings worker"
                for role, project, _, activity in alive
                if activity == "busy" or role in ("run", "command")})
        except (sqlite3.Error, WebStoreError) as error:
            work.problems.append(f"the database {database} ({error})")
    for project_id, profile in projects.items():
        root = profile.store_root or profiles.default_store_root(profile.name)
        try:
            runs, invalid = StateStore(root).run_inventory()
        except (StateError, OSError) as error:
            work.problems.append(f"the jobs of {profile.name} ({error})")
            continue
        work.problems += [f"job {run_id} of {profile.name}" for run_id in invalid]
        for item in runs:
            work.working += item.lifecycle in ACTIVE_LIFECYCLES
            if item.lifecycle in ACTIVE_LIFECYCLES or (project_id, item.run_id) in conducted:
                work.jobs.append(f"{profile.name}: {item.run_id} ({item.lifecycle})")
    return work


def job_containers(home: Path) -> list[str]:
    """
    Find running job containers of the projects, also those that no job state names.
    Returns: One line for each, or for a container program that does not answer.
    """
    from adore.config import load_config
    from adore.doctor import inventory_runtime_argv
    from adore.profiles import ProfileStore

    profiles = ProfileStore(home)
    asked: set[tuple[tuple[str, ...], str]] = set()
    for profile in profiles.list_profiles():
        path = profiles.config_path(profile.name)
        if profile.archived or not path.exists():
            continue
        try:
            config = load_config(path)
        except (OSError, ValueError, TypeError) as error:
            return [f"cannot read the configuration of {profile.name} ({error})"]
        runtime = inventory_runtime_argv(config.container.runtime.strip())
        if config.execution.backend != "local" and runtime:
            asked.add((tuple(runtime), config.agent.slug))
    lines = []
    for runtime, slug in sorted(asked):
        try:
            result = run([*runtime, "ps", "--format", "{{.Names}}"], timeout=20)
        except ServerError as error:
            result, problem = None, str(error)
        else:
            problem = (result.stderr.strip().splitlines() or ["no message"])[-1]
        if result is None or result.returncode:
            lines.append(f"cannot ask {runtime[0]} for job containers ({problem})")
        else:
            lines += [f"container {name}" for name in result.stdout.split()
                      if name.startswith(f"{slug}-run-")]
    return lines


def wait_until_idle(home: Path, minutes: int = 0) -> None:
    """
    Return as soon as ADORE works on nothing.
    minutes: How long jobs may still run; short checks always get a moment.
    Raises ServerError: The time is over; the message names what is active.
    """
    start, shown = time.monotonic(), None
    while True:
        work = read_active_work(home)
        service = read_service(WORKER)
        lines = work.lines(worker=service.active) or job_containers(home)
        if not lines:
            return
        waited = time.monotonic() - start
        limit = (minutes * 60 if work.working and service.active
                 else max(minutes * 60, _SHORT_WORK_SECONDS))
        if waited >= limit:
            raise ServerError("ADORE is at work:\n  " + "\n  ".join(lines) + (
                "" if service.running or not service.active else
                f"\n{WORKER} does not run properly. If it cannot finish this, stop it first: "
                f"sudo systemctl stop {WORKER}"))
        if minutes and lines != shown:
            say("Waiting for:\n  " + "\n  ".join(lines))
            shown = lines
        time.sleep(1)


def require_idle(home: Path, minutes: int | None = 0) -> None:
    """
    As wait_until_idle, for a command that has not stopped anything yet.
    minutes: None when the command has no option to wait.
    Raises ServerError: Also says that nothing was changed.
    """
    try:
        wait_until_idle(home, minutes or 0)
    except ServerError as error:
        advice = "Nothing was changed. Run the command again later"
        raise ServerError(f"{error}\n{advice}" + (
            "" if minutes != 0 else ", or let it wait with --wait <minutes>")) from error


def _projects(home: Path) -> Iterator[tuple[str, bool, Path]]:
    """Name every project, whether it is archived, and its pause file."""
    from adore.profiles import ProfileStore
    from adore.state import PAUSE_FILE

    profiles = ProfileStore(home)
    for profile in profiles.list_profiles():
        root = Path(profile.store_root or profiles.default_store_root(profile.name))
        yield profile.name, profile.archived, root / PAUSE_FILE


def _is_own(path: Path) -> bool:
    try:
        with path.open("rb") as stream:
            return stream.read(200).endswith(_PAUSE_MARK.encode())
    except FileNotFoundError:
        return False


def own_pauses(home: Path) -> list[str]:
    """Name the projects that an update or a rollback has paused and not yet given back."""
    return [name for name, _, path in _projects(home) if _is_own(path)]


def pause_pickups(home: Path) -> None:
    """
    Pause every project that is not paused, with a content that tells the pause from others.
    A pause of the operator is never replaced: the complete file appears in one step or not.
    """
    for _, archived, path in _projects(home):
        if archived:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        draft = path.with_name(f".{path.name}.adore-server.new")
        draft.unlink(missing_ok=True)  # After a kill it can be the same file as the pause.
        with draft.open("w", encoding="utf-8") as stream:
            stream.write(now() + _PAUSE_MARK)
            stream.flush()
            os.fsync(stream.fileno())  # An empty file after a power loss would not be ours.
        with suppress(FileExistsError):
            os.link(draft, path)
        draft.unlink()
        sync_folder(path.parent)


def restore_pickups(home: Path) -> list[str]:
    """
    Take back exactly the pauses of this command, also those of an interrupted one.
    A pause that somebody set meanwhile has other content and stays.
    Returns: The projects that pick up tickets again.
    Raises ServerError: Some could not be given back; the others were.
    """
    restored, failed = [], []
    for name, _, path in _projects(home):
        # The web interface can write the file at any moment. After the rename it writes a new
        # one; a write that came just before is seen in the renamed file and is put back.
        taken = path.with_name(f".{path.name}.adore-server")
        try:
            if _is_own(path):
                os.replace(path, taken)
                restored.append(name)
            if taken.exists():
                if not _is_own(taken):
                    with suppress(FileExistsError):
                        os.link(taken, path)
                    restored = [item for item in restored if item != name]
                taken.unlink()
            path.with_name(f".{path.name}.adore-server.new").unlink(missing_ok=True)
        except OSError as error:
            failed.append(f"{name} ({error})")
    if failed:
        raise ServerError(f"ticket pickup is still paused for {', '.join(failed)}. Correct the "
                          "cause, then run: adore-server update")
    return restored
