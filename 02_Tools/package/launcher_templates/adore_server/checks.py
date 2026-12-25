"""Checks before a change; none of them changes anything."""

from __future__ import annotations

import argparse
from contextlib import suppress
import fcntl
import os
from pathlib import Path
import pwd
import re
import shutil

import launch

from .layout import (
    BUNDLE,
    Account,
    Deployment,
    Layout,
    Release,
    ServerError,
    Settings,
    read_release,
)
from .services import UNIT_FOLDER, InstalledUnit, override_files, run, unit_difference

#: Space that stays free beside a new release, for the database and its backups.
SPARE_BYTES = 512 * 1024 * 1024


def service_account() -> Account:
    """
    Name the account of this process.
    Raises ServerError: It is root, or its name does not fit into a unit.
    """
    if os.geteuid() == 0:
        raise ServerError("do not run this command as root or with sudo. Run it as the account "
                          "that will run ADORE; it calls sudo itself where needed")
    try:
        entry = pwd.getpwuid(os.geteuid())
    except KeyError as error:
        raise ServerError("this account has no entry in the user database") from error
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", entry.pw_name):
        raise ServerError(f"the account name {ascii(entry.pw_name)} cannot be written into a unit")
    # `sudo -u` can leave HOME of another account; defaults must not go there.
    os.environ["HOME"] = entry.pw_dir
    return Account(entry.pw_name, Path(entry.pw_dir).resolve())


def package_release() -> Release:
    """
    Check that this package fits this host.
    Raises ServerError: No systemd, wrong host or not an offline package.
    """
    if not Path("/run/systemd/system").is_dir():
        raise ServerError("systemd does not run on this host; ADORE needs it to run as a service")
    try:
        manifest = launch.read_manifest(BUNDLE)
    except launch.DeliveryError as error:
        raise ServerError(str(error)) from error
    if manifest["runtime_delivery"] != "offline":
        raise ServerError("this is an online package; a server needs the offline package")
    return read_release(BUNDLE)


def default_root(account: Account) -> Path:
    """The installation this command belongs to, otherwise ~/apps/adore."""
    root = BUNDLE.parent.parent
    if BUNDLE.parent.name == "releases" and (root / "current").is_symlink():
        return root
    return account.home / "apps/adore"


def choose_settings(args: argparse.Namespace, deployment: Deployment | None) -> Settings:
    """
    Take each option from the command line, then from the last installation.
    Raises ServerError: The listen address is malformed.
    """
    from adore.profiles import adore_home

    saved = deployment.settings if deployment else Settings(adore_home().resolve())
    host, port, cert, key = saved.host, saved.port, saved.cert, saved.key
    if args.listen is not None:
        match = re.fullmatch(r"(?:\[([0-9A-Fa-f:.]+)\]|([A-Za-z0-9.-]+)):(\d{1,5})", args.listen)
        if not match or not 1 <= int(match[3]) <= 65535:
            raise ServerError(f"--listen {ascii(args.listen)} is not <address>:<port>, "
                              "for example 192.0.2.10:18443 or [2001:db8::1]:18443")
        host, port = match[1] or match[2], int(match[3])
        if args.tls_cert is None and args.tls_key is None and host in ("127.0.0.1", "localhost",
                                                                       "::1"):
            cert = key = None
    if args.tls_cert is not None or args.tls_key is not None:
        cert, key = (Path(os.path.abspath(path)) if path is not None else None
                     for path in (args.tls_cert, args.tls_key))
    if (cert is None) != (key is None):
        raise ServerError("--tls-cert and --tls-key must be given together")
    home = args.home.expanduser().resolve() if args.home is not None else saved.home
    return Settings(home, host, port, cert, key)


def check_folders(layout: Layout, settings: Settings, account: Account) -> None:
    """
    Refuse nested folders and files that this account cannot replace.
    Raises ServerError: The message names the first files and the command that repairs them.
    """
    if (settings.home.is_relative_to(layout.root) or layout.root.is_relative_to(settings.home)):
        raise ServerError(f"the data folder {settings.home} and the installation folder "
                          f"{layout.root} must not contain each other")
    if BUNDLE.is_relative_to(settings.home) or settings.home.is_relative_to(BUNDLE):
        raise ServerError(f"the data folder {settings.home} must be outside the package {BUNDLE}")
    if layout.root.is_relative_to(BUNDLE):
        raise ServerError(f"the installation folder must be outside the package {BUNDLE}")
    foreign: list[str] = []
    for folder in (layout.root, layout.releases, layout.backups, settings.home,
                   account.command_link.parent):
        existing = folder
        while not existing.exists() and existing != existing.parent:
            existing = existing.parent
        if not existing.is_dir():
            raise ServerError(f"{existing} is not a folder")
        if existing == folder and folder.stat().st_uid != os.geteuid():
            foreign.append(str(folder))
        elif not os.access(existing, os.R_OK | os.W_OK | os.X_OK):
            raise ServerError(f"the account {account.name} cannot write to {existing}")
        elif existing == folder and folder in (layout.root, settings.home):
            foreign += [entry.path for entry in os.scandir(folder)
                        if entry.stat(follow_symlinks=False).st_uid != os.geteuid()]
    if foreign:
        more = f" and {len(foreign) - 3} more" if len(foreign) > 3 else ""
        raise ServerError(f"{', '.join(foreign[:3])}{more}: owned by another account. "
                          f"Give them to {account.name}: sudo chown -R {account.name}: <path>")


def process_home(pid: int) -> Path | None:
    """
    The data folder that a process of ADORE uses.
    Returns: None for other programs and for processes that cannot be read.
    """
    process = Path("/proc") / str(pid)
    try:
        argv = (process / "cmdline").read_bytes().decode("utf-8", "surrogateescape").split("\0")
        programs, modules = [os.path.basename(argv[0])], []
        if programs[0].startswith("python"):
            programs += [os.path.basename(item) for item in argv[1:2]]
            modules = [argv[index + 1] for index, item in enumerate(argv[:-1]) if item == "-m"]
        if (not any(re.fullmatch(r"adore(\..+)?", module) for module in modules)
                and not {"adore", "adore-web", "adore-web-worker"} & set(programs)):
            return None
        variables = dict(item.split("=", 1) for item in (process / "environ").read_bytes().decode(
            "utf-8", "surrogateescape").split("\0") if "=" in item)
        home = (variables.get("ADORE_HOME")
                or (f"{variables['XDG_CONFIG_HOME']}/adore" if variables.get("XDG_CONFIG_HOME")
                    else f"{variables.get('HOME', '')}/.config/adore"))
        for index, item in enumerate(argv):
            if item == "--home" and index + 1 < len(argv):
                home = argv[index + 1]
            elif item.startswith("--home="):
                home = item.removeprefix("--home=")
        return Path(os.readlink(process / "cwd"), home).resolve()
    except (OSError, ValueError):
        return None


def check_other_instance(settings: Settings, own_units: list[str]) -> None:
    """
    Refuse a data folder that another ADORE uses.
    own_units: Services whose processes belong to this installation.
    Raises ServerError: The message names the process or the portable launcher.
    """
    with suppress(FileNotFoundError), (settings.home / ".launcher.lock").open("rb") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ServerError(f"ADORE already runs on {settings.home}, started with "
                              "start-adore.sh; stop it with ./stop-adore.sh") from None
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or process_home(int(entry.name)) != settings.home:
            continue
        try:
            group = (entry / "cgroup").read_text(encoding="utf-8")
        except OSError:
            continue
        if not any(re.search(rf"/{re.escape(unit)}(/|$)", group, re.M) for unit in own_units):
            raise ServerError(f"process {entry.name} of another ADORE already uses "
                              f"{settings.home}; stop it first")


def check_units(units: dict[str, str], before: dict[str, InstalledUnit],
                *, replace: bool) -> None:
    """
    Refuse units that this command did not write.
    replace: The operator accepts that stopped units are saved and replaced.
    Raises ServerError: The message shows the difference and what to do.
    """
    for unit, installed in before.items():
        if overrides := override_files(unit):
            raise ServerError(f"{unit} has override files that would change the service: "
                              f"{', '.join(overrides)}. Remove them first")
        if installed.text is None or installed.text == units[unit]:
            continue
        difference = unit_difference(installed, units[unit])
        if not replace:
            raise ServerError(
                f"{UNIT_FOLDER / unit} exists with other content:\n{difference}\n"
                "Nothing was changed. Use the options of the first installation, or add "
                "--replace-units to save the old file and replace it")
        if installed.service.active:
            raise ServerError(f"{unit} still runs with other content. Stop it first: "
                              f"sudo systemctl stop {unit}")


def package_size(folder: Path) -> int:
    return sum(path.lstat().st_size for path in folder.rglob("*"))


def check_space(folder: Path, needed: int) -> None:
    """
    Require room for a release and a reserve.
    Raises ServerError: The file system has less.
    """
    while not folder.exists():
        folder = folder.parent
    free = shutil.disk_usage(folder).free
    if free < needed + SPARE_BYTES:
        raise ServerError(f"{folder} has {free // 2**20} MiB free; the installation needs "
                          f"{(needed + SPARE_BYTES) // 2**20} MiB")


def verify_package(folder: Path) -> None:
    """
    Run the package's own full verification.
    Raises ServerError: The message is that of the package.
    """
    result = run([str(folder / "python/bin/python3.12"), "-I", "-B", str(folder / "launch.py"),
                  "--verify"], timeout=600)
    if result.returncode:
        raise ServerError("the package is damaged; extract the archive again. "
                          + (result.stderr.strip().splitlines() or ["no message"])[-1])


def check_release(release: Release) -> None:
    """
    Check a release folder that is already there.
    Raises ServerError: It holds another build or a file changed.
    """
    try:
        same = (release.folder / "manifest.json").read_bytes() == release.manifest
        if same:
            launch.verify(release.folder)
    except (OSError, launch.DeliveryError) as error:
        raise ServerError(f"the release folder {release.folder} is damaged: {error}. Stop both "
                          "services, move the folder away and run install from the "
                          "extracted package") from error
    if not same:
        raise ServerError(f"{release.folder} holds another build of the same commit")
