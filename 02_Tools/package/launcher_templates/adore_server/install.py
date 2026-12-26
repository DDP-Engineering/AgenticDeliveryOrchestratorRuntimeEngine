"""Install this package as two services, or repair such an installation."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import UTC, datetime
import os
import shutil
import signal

import launch

from .checks import (
    check_folders,
    check_other_instance,
    check_release,
    check_space,
    check_units,
    choose_settings,
    default_root,
    package_release,
    package_size,
    service_account,
    verify_package,
)
from .guard import ignore_stops, only_one, orderly_stop
from .layout import (
    BUNDLE,
    Account,
    Deployment,
    Interrupted,
    Layout,
    Release,
    ServerError,
    Settings,
    now,
    read_deployment,
    say,
    write_deployment,
)
from .services import (
    UNIT_FOLDER,
    UNITS,
    WEB,
    InstalledUnit,
    Sudo,
    read_unit,
    render_units,
    run,
    sudo_rule,
    wait_until_running,
    write_unit,
)
from .switch import read_change, settle


@dataclass
class Plan:
    """Everything the checks found out; nothing is changed yet."""

    account: Account
    layout: Layout
    settings: Settings
    source: Release
    deployment: Deployment | None
    units: dict[str, str]
    before: dict[str, InstalledUnit]
    had_current: bool

    @property
    def unfinished(self) -> bool:
        """No installation was finished here, and nothing ran when this command began."""
        return (self.deployment is None
                and not any(item.service.active for item in self.before.values()))

    @property
    def release(self) -> Release:
        """This package at its place in the installation folder."""
        return replace(self.source, folder=self.layout.releases / self.source.name)

    @property
    def copy(self) -> bool:
        return not self.release.folder.exists()

    @property
    def changed_units(self) -> list[str]:
        return [unit for unit in UNITS if self.before[unit].text != self.units[unit]]

    @property
    def needs_sudo(self) -> bool:
        return bool(self.changed_units) or any(
            not item.service.running or not item.service.enabled
            or item.service.values["NeedDaemonReload"] == "yes" for item in self.before.values())


def prepare(args: argparse.Namespace) -> Plan:
    """
    Check the host, the folders and the present state without changing anything.
    Raises ServerError: The first condition that is not met.
    """
    account = service_account()
    source = package_release()
    layout = Layout(args.root.expanduser().resolve() if args.root else default_root(account))
    deployment = read_deployment(layout)
    current = layout.current_name() or (deployment.current if deployment else None)
    if current is not None and current != source.name:
        raise ServerError(f"{layout.root} already has the release {current}; this package is "
                          f"{source.name}. Install repairs a release; to replace it, use: "
                          "adore-server update <archive>")
    settings = choose_settings(args, deployment)
    units = render_units(layout, settings, account)
    check_folders(layout, settings, account)
    link, target = account.command_link, command_target(layout)
    if os.path.lexists(link) and not (link.is_symlink() and os.readlink(link) == target):
        raise ServerError(f"{link} exists and is not the link to {target}; move it away")
    before = {unit: read_unit(unit) for unit in UNITS}
    check_units(units, before, replace=args.replace_units)
    # A service of this release can still run after its unit file was deleted.
    own = [unit for unit in UNITS if before[unit].text == units[unit]
           or before[unit].text is None and before[unit].service.running
           and before[unit].service.release_folder() == layout.releases / source.name]
    check_other_instance(settings, own)
    if not (WEB in own and before[WEB].service.running):
        from adore.web.server import StartError, check_listener

        try:
            check_listener(settings.host, settings.port, settings.cert, settings.key)
        except StartError as error:
            raise ServerError(str(error)) from error
    plan = Plan(account, layout, settings, source, deployment, units, before,
                layout.current_name() is not None)
    if plan.copy:
        check_space(layout.root, package_size(BUNDLE))
    return plan


def copy_release(plan: Plan) -> None:
    """
    Put a checked copy of the package into releases/, complete or not at all.
    Raises ServerError: The copy differs from the package.
    """
    releases = plan.layout.releases
    releases.mkdir(exist_ok=True)
    for leftover in releases.glob(".incoming-*"):
        shutil.rmtree(leftover)
    incoming = releases / f".incoming-{plan.source.name}"
    try:
        shutil.copytree(BUNDLE, incoming, symlinks=True)
        launch.verify(incoming)
        if (incoming / "manifest.json").read_bytes() != plan.source.manifest:
            raise ServerError("the package was replaced while it was copied; run install again")
        os.sync()
        incoming.rename(plan.release.folder)
    except shutil.Error as error:  # It lists every file that failed.
        failures = error.args[0]
        raise ServerError(f"cannot copy {len(failures)} files of the package, first "
                          f"{failures[0][2]}") from error
    except launch.DeliveryError as error:
        raise ServerError(f"the copy of the package is damaged: {error}") from error
    finally:
        shutil.rmtree(incoming, ignore_errors=True)


def check_unchanged(units: dict[str, InstalledUnit]) -> None:
    """
    Check the units again, because checking and copying the package takes time.
    Raises ServerError: Somebody changed, started or stopped one meanwhile.
    """
    for unit, before in units.items():
        present = read_unit(unit)
        if (present.text, present.service.active) != (before.text, before.service.active):
            raise ServerError(f"{unit} was changed by somebody else during this command. The "
                              "services were not touched; run the same command again")


def save_units(plan: Plan) -> None:
    """Keep a copy of the unit files that are about to be replaced."""
    replaced = [plan.before[unit] for unit in plan.changed_units
                if plan.before[unit].text is not None]
    if not replaced:
        return
    folder = plan.layout.backups / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(parents=True, exist_ok=True)
    for item in replaced:
        (folder / item.unit).write_bytes((item.text or "").encode("utf-8", "surrogateescape"))
    say(f"Saved the old unit files in {folder}")


def start_services(plan: Plan, sudo: Sudo) -> None:
    """Install the units that differ, then enable and start what does not run yet."""
    for unit in plan.changed_units:
        write_unit(sudo, unit, plan.units[unit])
    sudo.systemctl("daemon-reload")
    for unit in UNITS:
        if not plan.before[unit].service.enabled:
            sudo.systemctl("enable", unit)
    for unit in UNITS:
        if not plan.before[unit].service.running:
            sudo.systemctl("start", unit)


def undo_services(plan: Plan, sudo: Sudo) -> None:
    """
    Return the units to their state before this command.
    An installation that was never finished leaves no units behind.
    Raises ServerError: A step failed; the message has the steps for the operator.
    """
    steps: list[tuple[str, Callable[[], object]]] = []
    for unit in reversed(UNITS):
        before, target = plan.before[unit], UNIT_FOLDER / unit
        remove = before.text is None or (plan.unfinished and before.text == plan.units[unit])
        if target.exists() and (remove or not before.service.active):
            steps.append((f"sudo systemctl stop {unit}",
                          lambda unit=unit: sudo.systemctl("stop", unit)))
        if target.exists() and (remove or not before.service.enabled):
            steps.append((f"sudo systemctl disable {unit}",
                          lambda unit=unit: sudo.systemctl("disable", unit)))
        if remove:
            steps.append((f"sudo rm -f {target} {target}.new",
                          lambda target=target: sudo("rm", "-f", "--", str(target),
                                                     f"{target}.new")))
        elif before.text != plan.units[unit]:
            steps.append((f"copy the newest {unit} in {plan.layout.backups} to {target}",
                          lambda before=before: write_unit(sudo, before.unit, before.text,
                                                           before.access)))
    steps.append(("sudo systemctl daemon-reload", lambda: sudo.systemctl("daemon-reload")))
    failed = []
    for text, action in steps:
        try:
            action()
        except (ServerError, OSError):
            failed.append(text)
    for unit in UNITS:
        # A removed unit stays listed as failed until it is reset; there is nothing else to do.
        if not (UNIT_FOLDER / unit).exists():
            with suppress(ServerError):
                sudo.systemctl("reset-failed", unit)
    if failed:
        raise ServerError("the services could not be returned to their earlier state. Do this:"
                          "\n  " + "\n  ".join(failed))


def command_target(layout: Layout) -> str:
    """The file behind the `adore-server` command of the account."""
    return str(layout.current / "adore-server.sh")


def link_command(plan: Plan) -> None:
    """Make `adore-server` a command of the account; the checks refused a foreign file."""
    link = plan.account.command_link
    link.parent.mkdir(parents=True, exist_ok=True)
    with suppress(FileExistsError):
        link.symlink_to(command_target(plan.layout))


def describe(plan: Plan) -> None:
    """Show the steps and the text of every unit that will be written."""
    release = plan.release.folder
    say(f"{plan.source.title}\n  Release  {release}{'' if plan.copy else ' (present)'}\n"
        f"  Data     {plan.settings.home}\n  Address  {plan.settings.url}\n"
        f"  Account  {plan.account.name}")
    for unit in UNITS:
        if unit in plan.changed_units:
            say(f"\n--- {UNIT_FOLDER / unit}\n{plan.units[unit]}")
        else:
            say(f"\n--- {UNIT_FOLDER / unit} is unchanged")


def container_note() -> str | None:
    """Say when this account can use neither Docker nor Podman; that is no error."""
    for argv in (["docker", "version", "--format", "{{.Server.Version}}"], ["podman", "version"]):
        with suppress(ServerError):
            if run(argv, timeout=20).returncode == 0:
                return None
    return ("Note: this account cannot use Docker or Podman, so container jobs will not start. "
            "Native jobs do not need them.")


def install(args: argparse.Namespace) -> int:
    """
    Turn this package into two running services, or repair such an installation.
    Raises ServerError: A check or step failed; an unfinished installation has no units.
    """
    with only_one():
        if not _settle_first(args):
            return 0
        plan = prepare(args)
        say("Checking the package. This can take a minute.")
        verify_package(BUNDLE)
        if not plan.copy and plan.release.folder != BUNDLE:
            check_release(plan.release)
        describe(plan)
        if args.dry_run:
            say(f"\nDry run: nothing was changed. sudo is "
                f"{'needed for the services' if plan.needs_sudo else 'not needed'}.")
            return 0
        with orderly_stop():
            apply(plan)
    say(f"\n{plan.source.title} runs at {plan.settings.url}")
    finish_notes(plan)
    return 0


def _settle_first(args: argparse.Namespace) -> bool:
    """
    Finish or undo an interrupted update or rollback before the repair.
    Returns: Whether the installation can go on; not in a dry run with something interrupted.
    """
    account = service_account()
    layout = Layout(args.root.expanduser().resolve() if args.root else default_root(account))
    change, deployment = read_change(layout), read_deployment(layout)
    if change is None:
        return True
    if deployment is None:
        raise ServerError(f"{layout.unfinished} exists, but {layout.record} is missing. Restore "
                          "that file")
    if args.dry_run:
        say(change.dry_run_text)
        return False
    settle(layout, deployment.settings, account, change, None)
    current = layout.current_name()
    if BUNDLE.parent == layout.releases and BUNDLE.name != current:
        raise ServerError(f"the interrupted {change.kind} was undone; {current} is the current "
                          "release. If something is still missing, run adore-server install again")
    say(f"{current} is the current release. Now the installation")
    return True


def apply(plan: Plan) -> None:
    """Carry out the plan; a failure after the first change of the services is undone."""
    layout, settings = plan.layout, plan.settings
    sudo = Sudo()
    if plan.needs_sudo:
        say("sudo is needed to install and start the two services.")
        sudo.check()
    layout.root.mkdir(mode=0o700, parents=True, exist_ok=True)
    settings.home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if plan.copy:
        say(f"Copying the package to {plan.release.folder}")
        copy_release(plan)
    check_unchanged(plan.before)
    save_units(plan)
    # Without its terminal sudo cannot ask again: finishing is safer than returning.
    ignore_stops(signal.SIGHUP)
    try:
        if layout.current_name() is None:
            layout.switch(plan.source.name)
        if plan.needs_sudo:
            say("Starting the services")
            start_services(plan, sudo)
        wait_until_running(plan.release, settings, sudo)
        link_command(plan)
        if plan.deployment is None or (plan.deployment.settings, plan.deployment.current) != (
                settings, plan.source.name):
            previous = plan.deployment.previous if plan.deployment else None
            write_deployment(layout, Deployment(plan.source.name, previous, now(), "installed",
                                                settings))
    except (Exception, Interrupted) as error:
        ignore_stops()
        cause = f"stopped by {error}" if isinstance(error, Interrupted) else str(error)
        say("The installation failed; returning the services to their earlier state.")
        try:
            undo_services(plan, sudo)
        except ServerError as left:
            raise ServerError(f"{cause}\nAlso, {left}\nThen run the same command again"
                              ) from error
        if plan.unfinished and not (plan.had_current
                                    and any((UNIT_FOLDER / unit).exists() for unit in UNITS)):
            layout.current.unlink(missing_ok=True)
        raise ServerError(
            f"{cause}\nThe services are as they were before. The release stays in "
            f"{plan.release.folder}, the data in {settings.home}.\n"
            "Correct the cause and run the same command again") from error


def finish_notes(plan: Plan) -> None:
    """Tell the operator what only a person can do now; the installation is complete."""
    if plan.deployment is None:
        say("\nA new ADORE has the account admin with the password admin. If that is still so, "
            "sign in and change it now:\nuntil then everybody who reaches the address can do "
            "the same.")
        say("\nOptional: this sudo rule lets the account start and stop the two services, and "
            "nothing else.\nAdd it with: sudo visudo -f /etc/sudoers.d/adore-server\n"
            f"  {sudo_rule(plan.account)}")
    if str(plan.account.command_link.parent) not in os.environ.get("PATH", "").split(":"):
        say(f"\nNote: {plan.account.command_link.parent} is not in PATH of this shell. Sign in "
            f"again, or use {plan.account.command_link}")
    if note := container_note():
        say(f"\n{note}")
