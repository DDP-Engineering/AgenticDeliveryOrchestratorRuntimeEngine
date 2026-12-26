"""
Replace the running release with the one in an archive.

`update` is the part of the installed command: it checks and extracts the archive. `take_over`
is the part of the command inside the release that will run, also after a rollback: it tests the
data with its own loaders and switches. Between them is only the command line of `take-over`.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
import os
from pathlib import Path
import shutil
import sys

from .archive import INTERFACE_FILE, Package, extract, inspect, open_archive
from .checks import (
    check_folders,
    check_other_instance,
    check_space,
    default_root,
    package_release,
    service_account,
    verify_package,
)
from .data import (
    backup_time,
    check_data,
    copy_database,
    find_backup,
    list_backups,
    new_backup_name,
    remove_draft,
    remove_scratch,
    waiting_requests,
)
from .guard import ignore_stops, only_one, orderly_stop
from .install import check_unchanged
from .layout import (
    BUNDLE,
    Account,
    Deployment,
    Layout,
    Release,
    ServerError,
    parse_release,
    read_deployment,
    read_release,
    say,
)
from .services import (
    UNIT_FOLDER,
    UNITS,
    InstalledUnit,
    Sudo,
    override_files,
    read_unit,
    readiness,
    render_units,
    unit_difference,
)
from .status import read_images
from .switch import Change, Switch, clean_up, read_change, settle
from .work import own_pauses, pause_pickups, require_idle, restore_pickups

INTERFACE = (BUNDLE / INTERFACE_FILE).read_text(encoding="ascii").strip()


def installation(root: Path) -> tuple[Layout, Deployment]:
    """
    Find the finished installation that will be changed.
    Raises ServerError: There is none, or its records contradict each other.
    """
    layout = Layout(root)
    deployment = read_deployment(layout)
    if deployment is None:
        raise ServerError(f"ADORE is not installed in {root}; use install")
    return layout, deployment


def update(args: argparse.Namespace) -> int:
    """
    Check and extract the archive, then start the command inside it.
    Raises ServerError: A check failed; the running installation was not touched.
    """
    account = service_account()
    layout, deployment = installation(
        args.root.expanduser().resolve() if args.root else default_root(account))
    with only_one() as lock, orderly_stop():
        if change := read_change(layout):
            if args.dry_run:
                say(change.dry_run_text)
                return 0
            settle(layout, deployment.settings, account, change, args.wait)
            layout, deployment = installation(layout.root)
            if args.archive is None:
                return report_settled(layout, deployment, change)
        elif not args.dry_run:
            resumed = resume_leftovers(layout, deployment)
            if args.archive is None and resumed:
                return 0
        if args.archive is None:
            raise ServerError("name the archive of the new release")
        path = Path(os.path.abspath(args.archive.expanduser()))
        say(f"Checking {path}")
        with open_archive(path) as stream:
            package = inspect(path, stream, layout.releases)
            release = package.release
            if release.name == layout.current_name():
                _check_same_build(release)
                say(f"{release.title} is already installed. Nothing was changed")
                return 0
            if package.interface != INTERFACE:
                raise ServerError(
                    f"{release.title} cannot take over from this command, because it "
                    + ("has no update command" if not package.interface else
                       "expects another one. Extract the archive to another folder and run there: "
                       f"./adore-server.sh update --root {layout.root} {path}"))
            say(release.title)
            if not args.wait:  # The new release checks this again.
                require_idle(deployment.settings.home)
            folder = _provide(layout, deployment, package, lambda target: extract(
                package, stream, target), keep=not args.dry_run)
        hand_over(layout, folder, lock, args)


def resume_leftovers(layout: Layout, deployment: Deployment) -> list[str]:
    """Remove what a command left that was killed before the switch. Returns: Resumed projects."""
    remove_scratch(layout)
    remove_draft(deployment.settings.home)
    if resumed := restore_pickups(deployment.settings.home):
        say("Resumed ticket pickup that an interrupted command had paused: " + ", ".join(resumed))
    return resumed


def report_settled(layout: Layout, deployment: Deployment, change: Change) -> int:
    """Say how an interrupted change ended."""
    if deployment.current == change.target:
        return _report(layout, deployment, read_release(layout.releases / change.target), change)
    say(f"The interrupted {change.kind} was undone; {change.source} is the current release")
    return 0


def _check_same_build(release: Release) -> None:
    if read_release(release.folder).manifest != release.manifest:
        raise ServerError(f"{release.folder} holds another build of the same commit. If it is not "
                          "the running release, move that folder away")


def _provide(layout: Layout, deployment: Deployment, package: Package,
             unpack: Callable[[Path], None], *, keep: bool) -> Path:
    """
    Make the release folder of a package, complete and verified or not at all.
    keep: Otherwise the folder keeps its temporary name, and the next command deletes it.
    Returns: The folder. An existing release folder is verified and never written.
    """
    release = package.release
    for leftover in layout.releases.glob(".incoming-*"):
        shutil.rmtree(leftover)
    if release.folder.exists():
        _check_same_build(release)
        say(f"Checking {release.folder}, which is already there")
        try:
            verify_package(release.folder)
        except ServerError as error:
            raise ServerError(f"{error}\nMove {release.folder} away, then run the command again"
                              ) from error
        return release.folder
    database = deployment.settings.home / "web.db"
    check_space(layout.root, package.size + 2 * (database.stat().st_size
                                                 if database.exists() else 0))
    incoming = layout.releases / f".incoming-{release.name}"
    try:
        say(f"Extracting to {release.folder if keep else incoming}")
        unpack(incoming)
        verify_package(incoming)
        if parse_release(incoming, (incoming / "manifest.json").read_bytes()).manifest != (
                release.manifest):
            raise ServerError(f"{package.path} was replaced while it was read")
        if not keep:
            return incoming
        os.sync()
        incoming.rename(release.folder)
        return release.folder
    except BaseException:
        shutil.rmtree(incoming, ignore_errors=True)
        raise


def hand_over(layout: Layout, folder: Path, lock: int, args: argparse.Namespace,
               *more: str) -> None:
    """
    Replace this process by the command of another release; the lock stays held.
    Raises ServerError: That command cannot be started.
    """
    command = folder / "adore-server.sh"
    argv = [str(command), "take-over", "--root", str(layout.root), "--lock", str(lock),
            "--wait", str(args.wait), *more]
    argv += ["--replace-units"] if args.replace_units else []
    argv += ["--dry-run"] if args.dry_run else []
    os.set_inheritable(lock, True)
    try:
        os.execv(command, argv)
    except OSError as error:
        raise ServerError(f"cannot start {command}: {error.strerror}") from error


def take_over(args: argparse.Namespace) -> int:
    """
    Switch the installation to the release that contains this command.
    Raises ServerError: A check failed and nothing was changed, or the old release runs again.
    """
    with only_one(args.lock), orderly_stop():
        layout, deployment = installation(args.root)
        try:
            code = _take_over(args, layout, deployment)
        except BaseException:
            for problem in _clean_up(args, layout, deployment):
                say(f"Note: {problem}")
            raise
        if problems := _clean_up(args, layout, deployment):
            raise ServerError("; ".join(problems))
        return code


def _clean_up(args: argparse.Namespace, layout: Layout, deployment: Deployment) -> list[str]:
    """Leave no private copy, no pause and no release of a dry run. Returns: What failed."""
    ignore_stops()
    if BUNDLE.name.startswith(".incoming-"):
        shutil.rmtree(BUNDLE, ignore_errors=True)
    if not args.dry_run:
        return clean_up(layout, deployment.settings.home)
    try:
        remove_scratch(layout)
    except OSError as error:
        return [f"{layout.scratch} could not be deleted: {error}. It can hold a copy of the "
                "database; delete it"]
    return []


def _take_over(args: argparse.Namespace, layout: Layout, deployment: Deployment) -> int:
    account, release, home = service_account(), package_release(), deployment.settings.home
    kind = "rollback" if args.rollback else "update"
    restore = find_backup(layout, args.restore_data) if args.restore_data else None
    units = render_units(layout, deployment.settings, account)
    sudo = Sudo()
    if read_change(layout):
        raise ServerError("something was interrupted; run the command again")

    def test_data() -> None:
        check_data(layout, home, release, restore, _other_databases(layout, kind))

    before, source = _check(layout, deployment, account, release)
    if restore:
        _check_restore(layout, home, restore, before, units)
    say(f"Testing the {'saved database' if restore else 'present data'} with {release.title}")
    test_data()
    differing = [unit for unit in UNITS if before[unit].text != units[unit]]
    _describe(layout, source, release, before, units, account, deployment, kind)
    if restore:
        _describe_restore(layout, restore)
    if args.dry_run:
        if paused := own_pauses(home):
            say(f"An interrupted command left ticket pickup paused for {', '.join(paused)}; "
                "without --dry-run this command resumes it")
        if not args.wait:
            require_idle(home)
        say("\nDry run: nothing was changed")
        return 0
    if differing and not args.replace_units:
        _confirm("Replace the unit files? The old ones are saved.", "the unit files change",
                 "Add --replace-units to accept the new unit files")
    if restore and not args.discard_new_data:
        _confirm("Restore this database and lose everything newer?",
                 "restoring a database loses newer changes",
                 "Add --discard-new-data to accept that")
    check_unchanged(before)
    _probe_sudo(sudo, before, replace=bool(differing))
    if not args.wait:
        require_idle(home)
    # The pause stays until the new release is accepted: a return would end a job that it started.
    pause_pickups(home)
    require_idle(home, args.wait)
    if args.wait:  # Waiting can take long; people work meanwhile.
        test_data()
        check_unchanged(before)
        _probe_sudo(sudo, before, replace=bool(differing), ask=False)
    else:
        check_unchanged(before)
    change = Change(
        kind, source.name, release.name, deployment.previous, new_backup_name(layout), restore,
        bool(differing),
        tuple(unit for unit in UNITS if before[unit].service.active),
        all(before[unit].service.running for unit in UNITS)
        and readiness(deployment.settings) == "ready")
    Switch(layout, deployment.settings, sudo, change, release, units).run()
    with suppress(ServerError, OSError):  # Now, because the report can take a minute.
        restore_pickups(home)
    return _report(layout, deployment, release, change)


def _other_databases(layout: Layout, kind: str) -> str:
    """What to do when a rollback is refused because of the database."""
    names = list_backups(layout)
    if kind != "rollback" or not names:
        return ""
    return ("\nTo go back with a saved database and lose what is newer: adore-server rollback "
            f"--restore-data <backup>. Newest: {', '.join(names[:5])}")


def _check(layout: Layout, deployment: Deployment, account: Account,
           release: Release) -> tuple[dict[str, InstalledUnit], Release]:
    """
    Check what can refuse the new release while the old one keeps running, except the data.
    Returns: The installed units and the release behind `current`.
    Raises ServerError: The first condition that is not met.
    """
    from adore.build_info import read_build
    from adore.web.server import StartError, check_listener

    name = layout.current_name()
    if name is None:
        raise ServerError(f"{layout.current} is missing; run install of the installed release")
    source = read_release(layout.releases / name)
    if read_build() != {"kind": "package", "commit": release.commit, "dirty": release.dirty}:
        raise ServerError("the program in this package does not name the commit of its manifest")
    check_folders(layout, deployment.settings, account)
    before = {unit: read_unit(unit) for unit in UNITS}
    for unit, installed in before.items():
        if installed.text is None:
            raise ServerError(f"{UNIT_FOLDER / unit} is missing; run: adore-server install")
        if installed.service.values["NeedDaemonReload"] == "yes":
            raise ServerError(f"systemd still uses an earlier content of {UNIT_FOLDER / unit}; "
                              "run: adore-server install")
        if overrides := override_files(unit):
            raise ServerError(f"{unit} has override files that would change the service: "
                              f"{', '.join(overrides)}. Remove them first")
    check_other_instance(deployment.settings, list(UNITS))
    try:  # Port 0 is any free one: the real one is in use by the running release.
        check_listener(deployment.settings.host, 0, deployment.settings.cert,
                       deployment.settings.key)
    except StartError as error:
        raise ServerError(f"{error}. Neither release could start again") from error
    return before, source


def _check_restore(layout: Layout, home: Path, restore: str, before: dict[str, InstalledUnit],
                   units: dict[str, str]) -> None:
    """
    Check what only a restored database needs.
    Raises ServerError: The database is a link, the disk is too full, or the units would start
    ADORE in the middle of the replacement when the server restarts.
    """
    database = home / "web.db"
    if database.is_symlink():
        raise ServerError(f"{database} is a link; it cannot be replaced safely")
    remove_scratch(layout)
    layout.scratch.mkdir(mode=0o700)
    try:
        copy_database(database, layout.scratch / "web.db")
    except ServerError as error:
        raise ServerError(
            f"the present database cannot be saved first: {error}. Nothing was changed. To "
            f"restore by hand, stop both services, move {database} and the files {database.name}-* "
            f"away, copy {layout.backups / restore / 'web.db'} to {database}, then run the "
            "rollback without --restore-data") from error
    finally:
        remove_scratch(layout)
    size = sum(path.stat().st_size for path in (
        database, layout.backups / restore / "web.db") if path.exists())
    for folder in (layout.root, home):
        check_space(folder, 2 * size)
    guard = f"AssertPathExists=!{layout.restoring}"
    for unit in UNITS:
        if any(guard not in (text or "").splitlines() for text in (before[unit].text,
                                                                   units[unit])):
            raise ServerError(f"{unit} does not have the line {guard}, which keeps ADORE from "
                              "starting while the database is replaced. Without --restore-data "
                              "the rollback works")


def _describe(layout: Layout, source: Release, release: Release,
              before: dict[str, InstalledUnit], units: dict[str, str], account: Account,
              deployment: Deployment, kind: str) -> None:
    """Show what will change, with the difference of the unit files."""
    older = [int(part) for part in release.version.split(".")] < [
        int(part) for part in source.version.split(".")]
    say(f"\nFrom  {source.title}\nTo    {release.title}"
        f"{' (an older version)' if older else ''}")
    try:
        own = render_units(layout, deployment.settings, account,
                           source.folder / "adore_server/units")
    except (OSError, KeyError, ValueError):
        own = {}
    for unit in UNITS:
        installed = before[unit]
        if not installed.service.active:
            say(f"Note: {unit} does not run; the {kind} starts it")
        if installed.text == units[unit]:
            say(f"{UNIT_FOLDER / unit} is unchanged")
        else:
            say(f"{UNIT_FOLDER / unit} changes:\n" + unit_difference(
                installed, units[unit], own=installed.text == own.get(unit)))


def _describe_restore(layout: Layout, restore: str) -> None:
    """Name the time of the saved database and what is lost."""
    time = backup_time(restore)
    minutes = max(0, int((datetime.now(UTC) - time).total_seconds())) // 60
    age = (f"{minutes} minutes" if minutes < 120 else f"{minutes // 60} hours"
           if minutes < 2880 else f"{minutes // 1440} days")
    say(f"\nThe database of {time:%Y-%m-%d %H:%M:%S} UTC ({age} ago) replaces the present one.\n"
        "Everything saved in the web interface since then is lost: accounts, passwords, project "
        "access, prices, requests and the audit log.\nAn account that was disabled and a password "
        "that was changed since then work as before again.\n"
        "Projects, their settings and jobs are files; they stay as they are now.\n"
        "The present database is saved first.")
    if count := waiting_requests(layout.backups / restore / "web.db"):
        say(f"Note: requests that waited when it was saved and will run now: {count}")


def _confirm(question: str, reason: str, option: str) -> None:
    """
    Ask before something that the operator must accept.
    Raises ServerError: The answer is not yes, or nobody can answer.
    """
    refused = f"Nothing was changed. {option}"
    if not sys.stdin.isatty():
        raise ServerError(f"{reason} and there is no terminal to ask. {refused}")
    try:
        answer = input(f"\n{question} [y/N] ")
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        raise ServerError(f"{reason}, and that was not accepted. {refused}")


def _probe_sudo(sudo: Sudo, before: dict[str, InstalledUnit], *, replace: bool,
                ask: bool = True) -> None:
    """
    Let sudo ask for the password while ADORE still runs.
    Starting a running service and stopping a stopped one change nothing, and they are what the
    optional sudo rule allows. Only new unit files need more.
    ask: Otherwise nobody may be there to answer; only a remembered password counts.
    Raises ServerError: sudo refuses.
    """
    if replace:
        sudo.check(ask=ask)
    for unit in UNITS:
        action = "start" if before[unit].service.active else "stop"
        try:
            sudo.systemctl(action, unit, ask=ask)
            if ask and sudo.needs_password(action, unit):
                ask = False
                say("Note: sudo needs a password here. Keep this terminal open until the end. A "
                    "wait that outlasts sudo's memory of the password ends the command")
        except ServerError as error:
            raise ServerError(f"{error}\nThis account must be allowed to start and stop the two "
                              "services. Nothing was changed") from error


def _report(layout: Layout, deployment: Deployment, release: Release, change: Change) -> int:
    """Say what runs now, and which project images do not fit to it."""
    say(f"\n{release.title} runs at {deployment.settings.url}\n"
        f"Previous release: {change.source}. Return to it with: adore-server rollback")
    if change.restore:
        say(f"Restored database: {layout.backups / change.restore / 'web.db'}")
    say(f"Database before the {change.kind}: {layout.backups / change.backup / 'web.db'}")
    try:
        other = [line for line in read_images(deployment.settings.home, release.pi_version)
                 if "OUTDATED" in line or "NEWER" in line]
    except (OSError, ValueError, RuntimeError) as error:
        other = [f"cannot be read ({error})"]
    if other:
        say("Project images with another Pi. Nothing was rebuilt; see \"Project images after an "
            "update\" in the Administrator Guide:\n  "
            + "\n  ".join(other))
    return 0
