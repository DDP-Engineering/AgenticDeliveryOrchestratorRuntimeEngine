"""Delete releases that are neither the current nor the previous one."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import re
import shutil
import stat
import sys

from .checks import default_root, service_account
from .guard import only_one, orderly_stop
from .layout import (
    BUNDLE,
    RELEASE_NAME,
    Layout,
    ServerError,
    read_deployment,
    read_release,
    say,
    sync_folder,
)
from .switch import processes_using, read_change

#: A release gets this prefix before it is deleted, so that a half-deleted one never looks whole.
_DELETING = ".deleting-"
#: What a killed command leaves: a half-deleted release or a copy that was never complete.
_LEFTOVER = re.compile(rf"\.(deleting|incoming)-({RELEASE_NAME.pattern})")


@dataclass(frozen=True)
class Use:
    """
    Disk space of one folder.
    size: Bytes on disk; a file with several names in the folder counts once.
    links: Bytes and number of names by file, and how many of the names are in the folder.
    """

    size: int
    links: dict[tuple[int, int], tuple[int, int, int]]


def _measure(folder: Path) -> Use:
    links: dict[tuple[int, int], tuple[int, int, int]] = {}
    for parent, folders, files in os.walk(folder):
        for name in [*folders, *files]:
            state = os.lstat(os.path.join(parent, name))
            names = 1 if stat.S_ISDIR(state.st_mode) else state.st_nlink
            key = (state.st_dev, state.st_ino)
            links[key] = (state.st_blocks * 512, names, links.get(key, (0, 0, 0))[2] + 1)
    return Use(sum(size for size, _, _ in links.values()), links)


def _freed(uses: list[Use]) -> int:
    """Bytes that become free: only of files that have no other name outside these folders."""
    found: dict[tuple[int, int], tuple[int, int, int]] = {}
    for use in uses:
        for key, (size, names, here) in use.links.items():
            found[key] = (size, names, found.get(key, (0, 0, 0))[2] + here)
    return sum(size for size, names, here in found.values() if here >= names)


def _megabytes(size: int) -> str:
    return f"{size / 1e6:,.0f} MB"


def _is_release(folder: Path) -> bool:
    """Whether a folder is a release of this installation: by its name and by its manifest."""
    state = folder.lstat()
    if (not RELEASE_NAME.fullmatch(folder.name) or not stat.S_ISDIR(state.st_mode)
            or state.st_uid != os.geteuid() or os.path.ismount(folder)):
        return False
    try:
        return (stat.S_ISREG((folder / "manifest.json").lstat().st_mode)
                and read_release(folder).name == folder.name)
    except (ServerError, OSError):
        return False


def _delete(folder: Path) -> None:
    """
    Rename a folder, make sure that nothing uses it, then delete it.
    Raises ServerError: It is in use, and has its name again.
    """
    going = folder.with_name(_DELETING + folder.name)
    folder.rename(going)
    sync_folder(folder.parent)
    if users := processes_using([folder, going]):  # Started since the list was made.
        going.rename(folder)
        raise ServerError(f"{folder.name} is in use by {', '.join(users)}")
    shutil.rmtree(going)


def _confirm(count: int) -> None:
    """Raises ServerError: The answer is not yes, or nobody can answer."""
    if not sys.stdin.isatty():
        raise ServerError("there is no terminal to ask. Nothing was deleted. Add --yes to "
                          "delete without a question")
    try:
        answer = input(f"\nDelete {count} release{'s' if count > 1 else ''}? [y/N] ")
    except EOFError:
        answer = ""
    if answer.strip().lower() not in ("y", "yes"):
        raise ServerError("nothing was deleted")


def prune(args: argparse.Namespace) -> int:
    """
    List the releases that are not needed and delete them after a yes.
    Raises ServerError: It cannot be known what is needed, or something could not be deleted.
    """
    layout = Layout(args.root.expanduser().resolve() if args.root
                    else default_root(service_account()))
    with only_one(), orderly_stop():
        deployment, current = read_deployment(layout), layout.current_name()
        if deployment is None or current is None:
            raise ServerError(f"no finished installation in {layout.root}; nothing was deleted")
        reasons = {deployment.current: "current", deployment.previous: "previous"}
        if change := read_change(layout):
            reasons |= dict.fromkeys((change.source, change.target),
                                     f"needed by the interrupted {change.kind}")
        if BUNDLE.parent == layout.releases:
            reasons.setdefault(BUNDLE.name, "runs this command")
        reasons[current] = "current"
        releases, leftovers = [], []
        for folder in sorted(layout.releases.iterdir()):
            if (_LEFTOVER.fullmatch(folder.name) and not folder.is_symlink() and folder.is_dir()
                    and folder != BUNDLE and not processes_using([folder])):
                leftovers.append(folder)
            elif reason := reasons.get(folder.name):
                say(f"Kept     {folder.name}, {reason}")
            elif not _is_release(folder):
                say(f"Kept     {ascii(folder.name)}, not recognized as a release")
            elif users := processes_using([folder]):
                say(f"Kept     {folder.name}, in use by {', '.join(users)}")
            else:
                releases.append(folder)
        uses = [_measure(folder) for folder in releases]
        for folder, use in zip(releases, uses, strict=True):
            added = datetime.fromtimestamp(folder.stat().st_ctime)
            say(f"Delete   {folder.name}, {_megabytes(use.size)}, added {added:%Y-%m-%d}")
        if leftovers:
            say("Delete   what an interrupted command left: "
                + ", ".join(folder.name for folder in leftovers))
        if args.dry_run:
            say("\nDry run: nothing was deleted")
            return 0
        if releases:
            say(f"This frees {_megabytes(_freed(uses))}. Backups stay")
            if not args.yes:
                _confirm(len(releases))
        elif not leftovers:
            say("No release to delete")
        for folder in leftovers:  # Alone they need no yes: they were never or are not complete.
            shutil.rmtree(folder)
        failed = []
        for folder in releases:
            try:
                _delete(folder)
                say(f"Deleted  {folder.name}")
            except (ServerError, OSError) as error:
                failed.append(str(error))
        if failed:
            raise ServerError("not everything was deleted: " + "; ".join(failed))
    return 0
