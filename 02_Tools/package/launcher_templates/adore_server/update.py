"""
Replace the running release with the one in an archive.

`update` is the part of the installed command: it checks and extracts the archive. `take_over`
is the part of the command inside the new package: it tests the data and switches. Between them
is only the command line of `take-over`, so that the new version controls its own installation.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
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
from .data import check_data, remove_scratch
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
    read_service,
    read_unit,
    readiness,
    render_units,
    unit_difference,
)
from .status import read_images
from .switch import Change, Switch, new_backup_name, read_change
from .work import own_pauses, pause_pickups, restore_pickups, wait_until_idle

_INTERFACE = (BUNDLE / INTERFACE_FILE).read_text(encoding="ascii").strip()


def _installation(root: Path) -> tuple[Layout, Deployment]:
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
    layout, deployment = _installation(
        args.root.expanduser().resolve() if args.root else default_root(account))
    with only_one() as lock, orderly_stop():
        change, resumed = read_change(layout), []
        if change is None and not args.dry_run:  # Leftovers of a command that was killed.
            remove_scratch(layout)
            if resumed := restore_pickups(deployment.settings.home):
                say("Resumed ticket pickup that an interrupted update had paused: "
                    + ", ".join(resumed))
        if args.archive is None:
            if change is None:
                if resumed:
                    return 0
                raise ServerError("name the archive of the new release")
            _hand_over(layout, layout.releases / change.target, lock, args, "--finish")
        path = Path(os.path.abspath(args.archive.expanduser()))
        say(f"Checking {path}")
        with open_archive(path) as stream:
            package = inspect(path, stream, layout.releases)
            release = package.release
            if (change and change.target != release.name
                    and (layout.releases / change.target).is_dir()):
                raise ServerError(f"the update to {change.target} was interrupted. Finish it "
                                  "first: adore-server update")
            if change is None and release.name == layout.current_name():
                _check_same_build(release)
                say(f"{release.title} is already installed. Nothing was changed")
                return 0
            if package.interface != _INTERFACE:
                raise ServerError(
                    f"{release.title} cannot take over from this command, because it "
                    + ("has no update command" if not package.interface else
                       "expects another one. Extract the archive to another folder and run there: "
                       f"./adore-server.sh update --root {layout.root} {path}"))
            say(release.title)
            if change is None and not args.wait:  # The new release checks this again.
                _idle(deployment.settings.home, 0)
            folder = _provide(layout, deployment, package, lambda target: extract(
                package, stream, target), keep=not args.dry_run)
        _hand_over(layout, folder, lock, args)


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


def _hand_over(layout: Layout, folder: Path, lock: int, args: argparse.Namespace,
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
        layout, deployment = _installation(args.root)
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
    problems = []
    try:
        remove_scratch(layout)
    except OSError as error:
        problems.append(f"{layout.scratch} could not be deleted: {error}. It can hold a copy of "
                        "the database; delete it")
    if not args.dry_run:
        try:
            restore_pickups(deployment.settings.home)
        except (ServerError, OSError) as error:
            problems.append(str(error))
    if BUNDLE.name.startswith(".incoming-"):
        shutil.rmtree(BUNDLE, ignore_errors=True)
    return problems


def _take_over(args: argparse.Namespace, layout: Layout, deployment: Deployment) -> int:
    account, release, home = service_account(), package_release(), deployment.settings.home
    units = render_units(layout, deployment.settings, account)
    sudo = Sudo()
    if change := read_change(layout):
        if args.dry_run:
            say(f"The update from {change.source} to {change.target} was interrupted. Without "
                "--dry-run this command finishes or undoes it first.\nNothing was changed")
            return 0
        _continue(Switch(layout, deployment.settings, sudo, change, release, units, "updated"),
                  args.wait)
        if layout.current_name() == release.name:
            restore_pickups(home)
            return _report(layout, deployment, release, change.source, change.backup)
        if args.finish:
            say(f"The interrupted update was undone; {change.source} is the current release")
            return 0
    before, source = _check(layout, deployment, account, release, units)
    differing = [unit for unit in UNITS if before[unit].text != units[unit]]
    _describe(layout, source, release, before, units, account, deployment)
    if args.dry_run:
        if paused := own_pauses(home):
            say(f"An interrupted update left ticket pickup paused for {', '.join(paused)}; "
                "without --dry-run this command resumes it")
        if not args.wait:
            _idle(home, 0)
        say("\nDry run: nothing was changed")
        return 0
    if differing and not args.replace_units:
        _confirm_units()
        check_unchanged(before)
    _probe_sudo(sudo, before, replace=bool(differing))
    if not args.wait:
        _idle(home, 0)
    # The pause stays until the new release is accepted: a return would end a job that it started.
    pause_pickups(home)
    _idle(home, args.wait)
    if args.wait:  # Waiting can take long; people work meanwhile.
        check_data(layout, home)
        check_unchanged(before)
        _probe_sudo(sudo, before, replace=bool(differing), ask=False)
    else:
        check_unchanged(before)
    change = Change(
        source.name, release.name, new_backup_name(layout), bool(differing),
        tuple(unit for unit in UNITS if before[unit].service.active),
        all(before[unit].service.running for unit in UNITS)
        and readiness(deployment.settings) == "ready")
    Switch(layout, deployment.settings, sudo, change, release, units, "updated").run()
    restore_pickups(home)  # Now, because the report can take a minute.
    return _report(layout, deployment, release, source.name, change.backup)


def _continue(switch: Switch, minutes: int) -> None:
    """
    Finish or undo an interrupted update; a failure to finish returns to the old release.
    Raises ServerError: ADORE is at work, or the change failed.
    """
    change, home = switch.change, switch.settings.home
    say(f"The update from {change.source} to {change.target} was interrupted")
    if any(read_service(unit).active for unit in UNITS):
        pause_pickups(home)
        _idle(home, minutes)
    if (change.target == switch.target.name == switch.layout.current_name()
            and not change.undoing):
        say("Finishing it")
        switch.finish()
    else:
        say(f"Returning to {change.source}")
        switch.undo_interrupted()


def _check(layout: Layout, deployment: Deployment, account: Account, release: Release,
           units: dict[str, str]) -> tuple[dict[str, InstalledUnit], Release]:
    """
    Check everything that can refuse the new release while the old one keeps running.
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
    say("Testing the present data with the new build")
    check_data(layout, deployment.settings.home)
    return before, source


def _describe(layout: Layout, source: Release, release: Release,
              before: dict[str, InstalledUnit], units: dict[str, str], account: Account,
              deployment: Deployment) -> None:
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
            say(f"Note: {unit} does not run; the update starts it")
        if installed.text == units[unit]:
            say(f"{UNIT_FOLDER / unit} is unchanged")
        else:
            say(f"{UNIT_FOLDER / unit} changes:\n" + unit_difference(
                installed, units[unit], own=installed.text == own.get(unit)))


def _confirm_units() -> None:
    """
    Ask before unit files are replaced.
    Raises ServerError: The answer is not yes, or nobody can answer.
    """
    refused = "Nothing was changed. Add --replace-units to accept the new unit files"
    if not sys.stdin.isatty():
        raise ServerError(f"the unit files change and there is no terminal to ask. {refused}")
    try:
        answer = input("\nReplace the unit files? The old ones are saved. [y/N] ")
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        raise ServerError(f"the new unit files were not accepted. {refused}")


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
                    "wait that outlasts sudo's memory of the password ends the update")
        except ServerError as error:
            raise ServerError(f"{error}\nThis account must be allowed to start and stop the two "
                              "services. Nothing was changed") from error


def _idle(home: Path, minutes: int) -> None:
    try:
        wait_until_idle(home, minutes)
    except ServerError as error:
        advice = "Nothing was changed. Run the command again later"
        raise ServerError(f"{error}\n{advice}" + (
            "" if minutes else ", or let it wait with --wait <minutes>")) from error


def _report(layout: Layout, deployment: Deployment, release: Release, source: str,
            backup: str) -> int:
    """Say what runs now, and which project images are older than it."""
    say(f"\n{release.title} runs at {deployment.settings.url}\n"
        f"Previous release: {source}\nDatabase before the update: "
        f"{layout.backups / backup / 'web.db'}")
    try:
        outdated = [line for line in read_images(deployment.settings.home, release.pi_version)
                    if "OUTDATED" in line]
    except (OSError, ValueError, RuntimeError) as error:
        outdated = [f"cannot be read ({error})"]
    if outdated:
        say("Outdated project images; the update changes none, rebuild them in ADORE:\n  "
            + "\n  ".join(outdated))
    return 0
