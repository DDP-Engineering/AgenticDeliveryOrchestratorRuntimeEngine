"""
Move the running installation from one release to another, or back.

unfinished.json exists from the first stop until the result is recorded. It says what a later
command must finish or undo after a kill or a power loss. With a restored database, `current`
on the target means that the restored one is in place, and on the source that the present one
is; while `restoring` exists, neither is certain and ADORE cannot start.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict, dataclass, replace
import json
import os
from pathlib import Path
import signal
import time

from .data import (
    copy_database,
    draft_database,
    keep_database,
    remove_draft,
    remove_scratch,
    replace_database,
)
from .guard import ignore_stops, orderly_stop
from .layout import (
    BUNDLE,
    RELEASE_NAME,
    Account,
    Deployment,
    Interrupted,
    Layout,
    Release,
    ServerError,
    Settings,
    now,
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
    render_units,
    wait_until_running,
    write_unit,
)
from .work import (
    pause_pickups,
    read_active_work,
    require_idle,
    restore_pickups,
    wait_until_idle,
)

_LEFTOVER_SECONDS = 10


@dataclass(frozen=True)
class Change:
    """
    Content of unfinished.json.
    kind: "update" or "rollback".
    source, target: Names of the release that ran before and of the one that replaces it.
    previous: `previous` in deployment.json before this change; an undo restores it.
    backup: Name of the folder in backups/ for the database and replaced unit files.
    restore: Name of the folder in backups/ whose database replaces the present one.
    units: The unit files are replaced too.
    active: Units that ran before; only these start again when the change is undone.
    healthy: ADORE was ready before, so it must be ready again when the change is undone.
    undoing: The target failed; do not try it again.
    """

    kind: str
    source: str
    target: str
    previous: str | None
    backup: str
    restore: str | None
    units: bool
    active: tuple[str, ...]
    healthy: bool
    undoing: bool = False

    @property
    def title(self) -> str:
        return f"{self.kind} from {self.source} to {self.target}"

    @property
    def dry_run_text(self) -> str:
        return (f"The {self.title} was interrupted. Without --dry-run this command finishes or "
                "undoes it first.\nNothing was changed")


def read_change(layout: Layout) -> Change | None:
    """
    Read unfinished.json.
    Returns: None when nothing is unfinished.
    Raises ServerError: The file is damaged or from an incompatible build.
    """
    target = None
    try:
        with layout.unfinished.open("rb") as stream:
            data = json.loads(stream.read(65536))
        target = data.get("target")
        if data.pop("schema") != 1:
            raise ValueError("another format")
        change = Change(**{**data, "active": tuple(data["active"])})
        if (not all(isinstance(name, str) and RELEASE_NAME.fullmatch(name)
                    for name in (change.source, change.target))
                or change.kind not in ("update", "rollback")
                or not (change.previous is None or isinstance(change.previous, str))
                or not all(isinstance(name, str) and name and Path(name).name == name
                           for name in (change.backup, change.restore or change.backup))
                or not set(change.active) <= set(UNITS)
                or not all(isinstance(flag, bool)
                           for flag in (change.units, change.healthy, change.undoing))):
            raise ValueError("unexpected content")
        return change
    except FileNotFoundError:
        if layout.restoring.exists():
            raise ServerError(
                f"{layout.restoring} exists without {layout.unfinished.name}: a database was being "
                "replaced and nobody knows which one is in place. Put the web.db that belongs to "
                f"{layout.current} from {layout.backups} into the data folder, delete "
                f"{layout.restoring}, then run the command again") from None
        return None
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
        advice = f"Move the file away and run {layout.current / 'adore-server.sh'} install"
        command = None
        if isinstance(target, str) and RELEASE_NAME.fullmatch(target):
            command = layout.releases / target / "adore-server.sh"
        # Another build can have another format; the target knows it.
        if command and command.is_file() and command.parent != BUNDLE:
            advice = f"Finish or undo it with: {command} update"
        elif layout.restoring.exists():
            advice = ("Do not move the file away: a database was being replaced. Its copies are "
                      f"in {layout.backups}")
        raise ServerError(f"cannot read {layout.unfinished}: {error}. {advice}") from error


def processes_using(paths: list[Path]) -> list[str]:
    """
    Name the processes that use one of these files or folders: as program, open file, mapped
    library, or working folder. Those of other accounts are found only by their command line.
    """
    names = [os.fsencode(path) for path in paths]

    def inside(used: bytes) -> bool:
        return any(used == name or used.startswith(name + b"/") for name in names)

    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        used: list[bytes] = []
        with suppress(OSError):
            used += (entry / "cmdline").read_bytes().split(b"\0")
        for name in ("exe", "cwd", "root"):
            with suppress(OSError):
                used.append(os.readlink(os.fsencode(entry / name)))
        with suppress(OSError):
            for item in os.scandir(os.fsencode(entry / "fd")):
                with suppress(OSError):
                    used.append(os.readlink(item.path))
        with suppress(OSError):
            used += [line.split(None, 5)[5] for line in (entry / "maps").read_bytes().splitlines()
                     if b"/" in line]
        if any(map(inside, used)):
            program = "?"
            with suppress(OSError):
                program = (entry / "comm").read_text(encoding="utf-8", errors="replace").strip()
            found.append(f"{entry.name} ({program})")
    return found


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
    target: None when the change can only be undone.
    units: Text of the unit files that belong to the target.
    late: Continues an interrupted change; the target may have run for long.
    """

    layout: Layout
    settings: Settings
    sudo: Sudo
    change: Change
    target: Release | None
    units: dict[str, str]
    late: bool = False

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
        ignore_stops()  # A half-undone change would leave ADORE stopped.
        self._undo()

    def _attempt(self, steps: Callable[[], object]) -> None:
        try:
            steps()
            ignore_stops()  # From here on the target runs, so nothing is undone any more.
        except (Exception, Interrupted) as error:
            ignore_stops()
            cause = f"stopped by {error}" if isinstance(error, Interrupted) else str(error)
            say(f"The {self.change.kind} failed; returning to {self.change.source}")
            try:
                self._undo()
            except (ServerError, OSError) as left:
                raise ServerError(
                    f"{cause}\nAlso, the return to {self.change.source} failed: {left}\n"
                    f"{self._saved_database()}Correct the cause, then run: "
                    f"{self.layout.releases / self.change.target / 'adore-server.sh'} "
                    f"{self.change.kind}") from error
            state = ("runs again" if self.change.healthy else
                     "was started again; it was not ready before either" if self.change.active
                     else "is the current release again; its services are stopped, as before")
            raise ServerError(f"{cause}\n{self.change.source} {state}") from error
        try:
            self._record(self.target.name, self.change.source,
                         "updated" if self.change.kind == "update" else "rolled back")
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
        if self.change.restore:
            say(f"Restoring the database of {self.change.restore}")
            self._exchange(self.change.restore, self.change.target)
        else:
            self.layout.switch(self.change.target)
        self._start_target()

    def _exchange(self, backup: str, release: str) -> None:
        """
        Replace the database by a saved one and point `current` to the release that uses it.
        These steps cannot be one. Between them ADORE cannot start, also not with the server, and
        the next command undoes the change; nothing can have written to either database then.
        """
        home = self.settings.home
        draft = draft_database(self.layout.backups / backup / "web.db", home)
        repeated = self.layout.restoring.exists()
        self.layout.restoring.touch()
        sync_folder(self.layout.root)
        try:  # From here on nothing can start; somebody may have started it before.
            self._require_stopped(home / "web.db")
        except BaseException:  # Nothing was replaced yet.
            if not repeated:
                self.layout.restoring.unlink()
            raise
        replace_database(draft, home)
        self.layout.switch(release)
        self.layout.restoring.unlink()
        sync_folder(self.layout.root)

    def _require_stopped(self, database: Path) -> None:
        """Raises ServerError: A service runs, or a process of ADORE or the database is left."""
        for unit in UNITS:
            if read_service(unit).active:
                raise ServerError(f"{unit} was started by somebody else meanwhile")
        if left := self._leftovers():
            raise ServerError(f"processes of ADORE are left: {', '.join(left)}")
        if users := self._wait_for_end(lambda: processes_using([database])):
            raise ServerError(f"the database is still open in: {', '.join(users)}")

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
        return self._wait_for_end(lambda: release_processes(folders))

    @staticmethod
    def _wait_for_end(find: Callable[[], list[str]]) -> list[str]:
        """Give ending processes a moment. Returns: Those that are left."""
        deadline = time.monotonic() + _LEFTOVER_SECONDS
        while (left := find()) and time.monotonic() < deadline:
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
                or self.layout.restoring.exists()
                or bool(self._differing(self._saved_units()))
                or any(service.running and service.release_folder() != source
                       for service in services))

    def _undo(self) -> None:
        """
        Put the source back and start what ran before. Every step can be repeated.
        A step that fails does not keep the source from starting, with one exception: it never
        starts with the restored database.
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
        exchanged = self.change.restore and (
            self.layout.restoring.exists() or self.layout.current_name() == self.change.target)
        try:
            self._write_units(self._saved_units())
        except (ServerError, OSError) as error:
            failed.append(f"the old unit files could not be restored: {error}. Their copies are in "
                          f"{self.layout.backups / self.change.backup}")
        if exchanged:
            try:
                self._return_database()
            except (ServerError, OSError) as error:
                raise ServerError("; ".join([*failed, "the database as it was before could not be "
                                             f"put back: {error}. ADORE is stopped"])
                                  ) from error
        elif self.layout.current_name() != self.change.source:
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
            self._record(self.change.source, self.change.previous, "returned")
        except OSError as error:
            raise ServerError(f"{self.change.source} runs, but this could not be recorded: {error}"
                              ) from error

    def _return_database(self) -> None:
        """
        Put the replaced database and the source back.
        Raises ServerError or OSError: The copy of the replaced database cannot be used.
        """
        if not self.layout.restoring.exists():
            kept = self.layout.backups / self.change.backup / "web.db.restored"
            try:
                keep_database(self.settings.home, kept)
                say(f"The restored database as it was at the end is in {kept}")
            except OSError as error:
                # After a restart of the server people may have worked with it for days.
                if self.late:
                    raise ServerError(f"the restored database could not be saved: {error}"
                                      ) from error
                say(f"Note: the restored database could not be saved: {error}")
        say("Putting back the database as it was before")
        self._exchange(self.change.backup, self.change.source)


def clean_up(layout: Layout, home: Path) -> list[str]:
    """Leave no private copy and no pause of this command. Returns: What failed."""
    problems = []
    try:
        remove_scratch(layout)
        remove_draft(home)
    except OSError as error:
        problems.append(f"a private copy of the database could not be deleted: {error}. Delete "
                        "it")
    try:
        restore_pickups(home)
    except (ServerError, OSError) as error:
        problems.append(str(error))
    return problems


def settle(layout: Layout, settings: Settings, account: Account, change: Change,
           minutes: int | None = 0) -> bool:
    """
    Finish an interrupted change whose target is in place, otherwise undo it.
    Every command does this first. It runs from the release behind `current`, which is the one
    that will stay.
    minutes: How long to wait for active jobs, if ADORE runs; see require_idle.
    Returns: Whether the target is the current release now.
    Raises ServerError: ADORE is at work, or the change failed; the message says what runs.
    """
    say(f"The {change.title} was interrupted")
    target, units = None, {}
    if (layout.current_name() == change.target and not change.undoing
            and not layout.restoring.exists()):
        try:
            target = read_release(layout.releases / change.target)
            units = render_units(layout, settings, account,
                                 target.folder / "adore_server/units")
        except (ServerError, OSError, KeyError, ValueError) as error:
            target = None
            say(f"It cannot be finished: {error}")
    switch = Switch(layout, settings, Sudo(), change, target, units, late=True)
    with orderly_stop():
        try:
            if read_service(WORKER).active:
                pause_pickups(settings.home)
                require_idle(settings.home, minutes)
            if target:
                say("Finishing it")
                switch.finish()
            else:
                say(f"Returning to {change.source}")
                switch.undo_interrupted()
        finally:
            ignore_stops()
            for problem in clean_up(layout, settings.home):
                say(f"Note: {problem}")
    return target is not None
