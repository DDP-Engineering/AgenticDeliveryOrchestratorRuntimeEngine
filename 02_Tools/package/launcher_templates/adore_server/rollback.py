"""Return to the previous release, optionally with a saved database."""

from __future__ import annotations

import argparse
from pathlib import Path

from .archive import INTERFACE_FILE
from .checks import default_root, service_account, verify_package
from .data import find_backup
from .guard import only_one, orderly_stop
from .layout import RELEASE_NAME, Deployment, Layout, ServerError, read_release, say
from .switch import Change, read_change, settle
from .update import INTERFACE, hand_over, installation, report_settled, resume_leftovers
from .work import require_idle


def rollback(args: argparse.Namespace) -> int:
    """
    Check the previous release, then start the command inside it.
    Raises ServerError: A check failed; the running installation was not touched.
    """
    account = service_account()
    layout, deployment = installation(
        args.root.expanduser().resolve() if args.root else default_root(account))
    if args.discard_new_data and args.restore_data is None:
        raise ServerError("--discard-new-data is only for --restore-data")
    restore = find_backup(layout, args.restore_data) if args.restore_data is not None else None
    with only_one() as lock, orderly_stop():
        if change := read_change(layout):
            if args.dry_run:
                say(change.dry_run_text)
                return 0
            settle(layout, deployment.settings, account, change, args.wait)
            layout, deployment = installation(layout.root)
            if _is_done(change, deployment, restore):
                return report_settled(layout, deployment, change)
        elif not args.dry_run:
            resume_leftovers(layout, deployment)
        folder = _previous(layout, deployment)
        say(f"Checking {folder}")
        try:
            verify_package(folder)
        except ServerError as error:
            raise ServerError(f"{error}\nThe previous release {folder} cannot be used. Move it "
                              "away, then return with: adore-server update <its archive>"
                              ) from error
        if not args.wait:  # The previous release checks this again.
            require_idle(deployment.settings.home)
        hand_over(layout, folder, lock, args, "--rollback",
                  *(["--restore-data", restore] if restore else []),
                  *(["--discard-new-data"] if args.discard_new_data else []))


def _is_done(change: Change, deployment: Deployment, restore: str | None) -> bool:
    """
    Whether the end of an interrupted change is already what this rollback should do.
    Raises ServerError: It is not, and going on could do something that nobody asked for.
    """
    finished = deployment.current == change.target
    if change.kind == "update":
        if finished:
            return False
        if restore is None:
            return True  # The release before the update runs again.
        advice = "Check it, then decide again about --restore-data"
    elif finished:
        if restore in (None, change.restore):
            return True
        advice = "Check it, then decide again about --restore-data"
    else:
        if restore or not change.restore:
            return False
        advice = f"To try it again: adore-server rollback --restore-data {change.restore}"
    raise ServerError(f"the interrupted {change.kind} was {'finished' if finished else 'undone'}; "
                      f"{deployment.current} is the current release. Nothing else was done. "
                      f"{advice}")


def _previous(layout: Layout, deployment: Deployment) -> Path:
    """
    Find the folder of the previous release.
    Raises ServerError: There is none, or its command cannot conduct a rollback.
    """
    name, other = deployment.previous, "To run another release, use: adore-server update <archive>"
    if deployment.current != layout.current_name():
        raise ServerError(f"{layout.record} names the release {deployment.current}, but "
                          f"{layout.current} points to {layout.current_name()}. Run install first")
    if name is None or name == deployment.current:
        raise ServerError(f"there is no previous release. {other}")
    folder = layout.releases / name
    if not RELEASE_NAME.fullmatch(name) or folder.is_symlink() or not folder.is_dir():
        raise ServerError(f"the previous release {name} is not in {layout.releases} any more. "
                          "Return to it with: adore-server update <its archive>")
    release = read_release(folder)
    if release.name != name:
        raise ServerError(f"{folder} holds another release: {release.name}. {other}")
    try:
        interface = (folder / INTERFACE_FILE).read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        interface = ""
    if interface != INTERFACE:
        # Only that build can test the data with its own loaders, and its command must conduct.
        raise ServerError(
            f"{release.title} cannot conduct a rollback, because it "
            + (f"has no command for it. {other}" if not interface else
               "expects another command. Its own command can return to it: "
               f"{folder / 'adore-server.sh'} update --root {layout.root} <its archive>"))
    return folder
