"""
Move the running installation from one release to another, or back.

unfinished.json exists from the first stop until the result is recorded. It says what a later
command must finish or undo after a kill or a power loss.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import signal
import time

from .data import copy_database, remove_scratch
from .guard import ignore_stops
from .layout import (
    RELEASE_NAME,
    Deployment,
    Interrupted,
    Layout,
    Release,
    ServerError,
    Settings,
    now,
    read_deployment,
    read_release,
    say,
    sync_folder,
    write_deployment,
    write_record,
)
from .services import (
    UNITS,
    WEB,
    WORKER,
    Sudo,
    check_served,
    read_service,
    read_unit,
    wait_until_running,
    write_unit,
)
from .work import read_active_work, wait_until_idle

_LEFTOVER_SECONDS = 10


@dataclass(frozen=True)
class Change:
    """
    Content of unfinished.json.
    source, target: Names of the release that ran before and of the new one.
    backup: Name of the folder in backups/ for the database and replaced unit files.
    units: The unit files are replaced too.
    active: Units that ran before; only these start again when the change is undone.
    healthy: ADORE was ready before, so it must be ready again when the change is undone.
    undoing: The new release failed; do not try it again.
    """

    source: str
    target: str
    backup: str
    units: bool
    active: tuple[str, ...]
    healthy: bool
    undoing: bool = False


def read_change(layout: Layout) -> Change | None:
    """
    Read unfinished.json.
    Returns: None when nothing is unfinished.
    Raises ServerError: The file is damaged or from an incompatible build.
    """
    try:
        with layout.unfinished.open("rb") as stream:
            data = json.loads(stream.read(65536))
        if data.pop("schema") != 1:
            raise ValueError("another format")
        change = Change(**{**data, "active": tuple(data["active"])})
        if (not all(isinstance(name, str) and RELEASE_NAME.fullmatch(name)
                    for name in (change.source, change.target))
                or not isinstance(change.backup, str) or Path(change.backup).name != change.backup
                or not set(change.active) <= set(UNITS)
                or not all(isinstance(flag, bool)
                           for flag in (change.units, change.healthy, change.undoing))):
            raise ValueError("unexpected content")
        return change
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
        raise ServerError(f"cannot read {layout.unfinished}: {error}. Move the file away and run "
                          f"{layout.current / 'adore-server.sh'} install") from error


def new_backup_name(layout: Layout) -> str:
    """Choose the name of a backup folder that does not exist."""
    stamp = name = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    count = 1
    while (layout.backups / name).exists():
        count += 1
        name = f"{stamp}-{count}"
    return name


def release_processes(folders: list[Path]) -> list[str]:
    """Name the processes whose program is in a release folder, except server commands."""
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            program = Path(os.readlink(entry / "exe"))
            words = (entry / "cmdline").read_bytes().decode("utf-8", "replace").split("\0")
        except OSError:
            continue
        if (any(program.is_relative_to(folder) for folder in folders)
                and not any(os.path.basename(word) == "adore_server" for word in words)):
            found.append(f"{entry.name} ({program.name})")
    return found


@dataclass
class Switch:
    """
    One change of the running release with everything that it needs.
    units: Text of the unit files that belong to the target.
    result: Word for deployment.json after success.
    """

    layout: Layout
    settings: Settings
    sudo: Sudo
    change: Change
    target: Release
    units: dict[str, str]
    result: str

    def run(self) -> None:
        """
        Stop ADORE, back up, switch and start; a failure returns to the release before.
        Raises ServerError: The change failed; the message says what runs now.
        """
        # Without its terminal sudo may be unable to ask again: finishing is safer.
        ignore_stops(signal.SIGHUP)
        write_record(self.layout.unfinished, {"schema": 1, **asdict(self.change)})
        self._attempt(self._stop_and_switch)

    def finish(self) -> None:
        """
        Continue an interrupted change whose link already names the target. ADORE must be idle.
        Raises ServerError: As `run`.
        """
        ignore_stops(signal.SIGHUP)
        if self._differing(self.units if self.change.units else {}):
            self._attempt(lambda: (self._stop(), self._start_target()))
        else:
            self._attempt(self._start_target)

    def undo_interrupted(self) -> None:
        """
        Undo an interrupted change. ADORE must be idle.
        Raises ServerError: The old release does not run.
        """
        ignore_stops(signal.SIGHUP)
        self._undo()

    def _attempt(self, steps: Callable[[], object]) -> None:
        try:
            steps()
            ignore_stops()  # From here on the target runs, so nothing is undone any more.
        except (Exception, Interrupted) as error:
            ignore_stops()
            cause = f"stopped by {error}" if isinstance(error, Interrupted) else str(error)
            say(f"The update failed; returning to {self.change.source}")
            try:
                self._undo()
            except (ServerError, OSError) as left:
                raise ServerError(
                    f"{cause}\nAlso, the return to {self.change.source} failed: {left}\n"
                    f"{self._saved_database()}Correct the cause, then run: "
                    f"{self.target.folder / 'adore-server.sh'} update") from error
            state = ("runs again" if self.change.healthy else
                     "was started again; it was not ready before either" if self.change.active
                     else "is the current release again; its services are stopped, as before")
            raise ServerError(f"{cause}\n{self.change.source} {state}") from error
        try:
            self._record(self.target.name, self.change.source, self.result)
        except OSError as error:
            raise ServerError(f"{self.target.title} runs, but this could not be recorded: {error}. "
                              "Correct the cause and run the same command again") from error

    def _saved_database(self) -> str:
        folder = self.layout.backups / self.change.backup
        return f"The database as it was before is in {folder}\n" if folder.exists() else ""

    def _record(self, current: str, previous: str | None, result: str) -> None:
        write_deployment(self.layout, Deployment(current, previous, now(), result, self.settings))
        self.layout.unfinished.unlink(missing_ok=True)
        sync_folder(self.layout.root)

    def _stop_and_switch(self) -> None:
        self._stop()
        self._back_up()
        self.layout.switch(self.target.name)
        self._start_target()

    def _stop(self) -> None:
        """
        Stop the web interface, then the worker as soon as it does nothing.
        Raises ServerError: A job started meanwhile or a process is left.
        """
        say("Stopping ADORE")
        self.sudo.systemctl("stop", WEB)
        # A new process of the worker needs longer to load than the stop needs to reach it.
        if worker := read_service(WORKER).active:
            wait_until_idle(self.settings.home)
        self.sudo.systemctl("stop", WORKER)
        for unit in UNITS:
            if read_service(unit).active:
                raise ServerError(f"{unit} does not stop")
        if left := self._leftovers():
            raise ServerError(f"processes of ADORE are left: {', '.join(left)}")
        if worker and read_active_work(self.settings.home).working:
            raise ServerError("a job started while ADORE was stopped")

    def _leftovers(self) -> list[str]:
        folders = [self.layout.releases / name for name in (self.change.source,
                                                            self.change.target)]
        deadline = time.monotonic() + _LEFTOVER_SECONDS
        while (left := release_processes(folders)) and time.monotonic() < deadline:
            time.sleep(0.2)
        return left

    def _back_up(self) -> None:
        """
        Save the database and the unit files that will be replaced.
        The folder in backups/ appears only when it is complete.
        """
        folder, draft = self.layout.backups / self.change.backup, self.layout.scratch
        say(f"Saving the database in {folder}")
        remove_scratch(self.layout)
        draft.mkdir(mode=0o700)
        try:
            copy_database(self.settings.home / "web.db", draft / "web.db")
            for unit in self._differing(self.units) if self.change.units else []:
                (draft / unit).write_bytes((read_unit(unit).text or "").encode(
                    "utf-8", "surrogateescape"))
            os.sync()
            self.layout.backups.mkdir(exist_ok=True)
            draft.rename(folder)
            sync_folder(self.layout.backups)
        finally:
            remove_scratch(self.layout)

    def _saved_units(self) -> dict[str, str]:
        """The unit files of the source, when this change got as far as saving them."""
        folder = self.layout.backups / self.change.backup
        return {unit: (folder / unit).read_bytes().decode("utf-8", "surrogateescape")
                for unit in UNITS if self.change.units and (folder / unit).exists()}

    def _differing(self, wanted: dict[str, str]) -> list[str]:
        return [unit for unit, text in wanted.items() if read_unit(unit).text != text]

    def _write_units(self, wanted: dict[str, str]) -> None:
        """Install unit files that differ; without any difference this needs no sudo."""
        for unit in self._differing(wanted):
            write_unit(self.sudo, unit, wanted[unit])
        if wanted and any(read_service(unit).values["NeedDaemonReload"] == "yes"
                          for unit in UNITS):
            self.sudo.systemctl("daemon-reload")

    def _start_target(self) -> None:
        self._write_units(self.units if self.change.units else {})
        say(f"Starting {self.target.title}")
        # The web interface first: until it is checked, no job can start in the new release.
        self.sudo.systemctl("start", WEB)
        wait_until_running(self.target, self.settings, self.sudo, (WEB,))
        check_served(self.target, self.settings)
        self.sudo.systemctl("start", WORKER)
        wait_until_running(self.target, self.settings, self.sudo)

    def _must_stop(self) -> bool:
        """Whether something other than the source is linked, configured or running."""
        source = self.layout.releases / self.change.source
        services = [read_service(unit) for unit in UNITS]
        return (self.layout.current_name() != self.change.source
                or bool(self._differing(self._saved_units()))
                or any(service.running and service.release_folder() != source
                       for service in services))

    def _undo(self) -> None:
        """
        Put the source back and start what ran before. Every step can be repeated.
        A step that fails does not keep the source from starting.
        Raises ServerError: The message has what failed; unfinished.json stays for the next command.
        """
        self.change = replace(self.change, undoing=True)
        with suppress(OSError):  # A full disk must not keep the source from starting.
            write_record(self.layout.unfinished, {"schema": 1, **asdict(self.change)})
        if self._must_stop():
            self.sudo.systemctl("stop", WEB)
            if read_service(WORKER).active:
                try:  # The failed release can have continued a job that waited.
                    wait_until_idle(self.settings.home)
                except ServerError as error:
                    say(f"Note: this is interrupted now, and {self.change.source} continues it. "
                        f"{error}")
            self.sudo.systemctl("stop", WORKER)
            if left := self._leftovers():
                say(f"Note: processes of ADORE are left: {', '.join(left)}")
        failed = []
        try:
            self._write_units(self._saved_units())
        except (ServerError, OSError) as error:
            failed.append(f"the old unit files could not be restored: {error}. Their copies are in "
                          f"{self.layout.backups / self.change.backup}")
        if self.layout.current_name() != self.change.source:
            self.layout.switch(self.change.source)
        for unit in UNITS:
            if unit in self.change.active:
                try:
                    self.sudo.systemctl("start", unit)
                except ServerError as error:
                    failed.append(str(error))
        if self.change.healthy:
            try:
                wait_until_running(read_release(self.layout.releases / self.change.source),
                                   self.settings, self.sudo)
            except ServerError as error:
                failed.append(str(error))
        if failed:
            raise ServerError("; ".join(failed))
        try:
            deployment = read_deployment(self.layout)
            self._record(self.change.source, deployment.previous if deployment else None,
                         "returned")
        except OSError as error:
            raise ServerError(f"{self.change.source} runs, but this could not be recorded: {error}"
                              ) from error
