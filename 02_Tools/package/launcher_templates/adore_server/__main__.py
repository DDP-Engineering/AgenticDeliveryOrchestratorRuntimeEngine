"""Command line of adore-server."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

# The package folder holds this command and the launcher whose checks it uses.
sys.path[0] = str(Path(__file__).resolve().parents[1])

from adore_server.install import install  # noqa: E402
from adore_server.layout import Interrupted, ServerError  # noqa: E402
from adore_server.prune import prune  # noqa: E402
from adore_server.rollback import rollback  # noqa: E402
from adore_server.status import status  # noqa: E402
from adore_server.update import take_over, update  # noqa: E402


def _minutes(text: str) -> int:
    if not text.isascii() or not text.isdecimal() or int(text) > 10080:
        raise argparse.ArgumentTypeError("must be a number of minutes up to 10080 (a week)")
    return int(text)


def main(argv: list[str] | None = None) -> int:
    """Run one command. Returns: 0, 1 for a failure or an unhealthy status, 2 for wrong usage."""
    parser = argparse.ArgumentParser(prog="adore-server", description="Run ADORE as "
                                     "systemd services on a Linux server.")
    commands = parser.add_subparsers(dest="command", required=True,
                                     metavar="install | update | rollback | prune | status")
    setup = commands.add_parser("install", help="install this package as two systemd services",
                                description="Install this package as two systemd services. The "
                                "same command repairs an installation. Run it as the account that "
                                "will run ADORE, not as root.")
    setup.add_argument("--listen", metavar="ADDRESS:PORT",
                       help="address of the web interface (default 127.0.0.1:8765); outside "
                       "loopback only with a certificate")
    setup.add_argument("--tls-cert", type=Path, metavar="FILE",
                       help="serve HTTPS with this PEM certificate, followed by its chain")
    setup.add_argument("--tls-key", type=Path, metavar="FILE",
                       help="its unencrypted PEM key, readable only by this account")
    setup.add_argument("--home", type=Path, metavar="FOLDER",
                       help="ADORE data folder (default: that of this account)")
    setup.add_argument("--replace-units", action="store_true",
                       help="save and replace stopped units that have other content")
    setup.add_argument("--dry-run", action="store_true",
                       help="check everything, show the steps and change nothing")
    change = commands.add_parser(
        "update", help="replace the running release with a new one",
        description="Replace the running release with the one in a package archive. If the new "
        "release does not work, the old one runs again. An active job stops the update before "
        "anything changes. Jobs that wait for a person can stay.")
    change.add_argument("archive", type=Path, nargs="?", metavar="ARCHIVE",
                        help="adore-<version>-offline-linux-x64.tar.gz, with its .sha256 file "
                        "beside it; leave it out to finish or undo an interrupted "
                        "command and to resume the pickup that it paused")
    back = commands.add_parser(
        "rollback", help="return to the previous release",
        description="Return to the previous release, with the same checks as an update. The data "
        "stays as it is. If the previous release does not work, the present one runs again. A "
        "second rollback returns to the present release.")
    # Started by `update` of another build. Keep it compatible, or change the number in the file
    # `take-over`: a command starts only packages with its own number.
    handover = commands.add_parser("take-over", description="Internal: second part of "
                                   "update and rollback.")
    handover.add_argument("--lock", type=int, required=True)
    handover.add_argument("--rollback", action="store_true")
    for command in (back, handover):
        command.add_argument("--restore-data", metavar="BACKUP",
                             help="also restore the web.db of this folder in backups/ and lose "
                             "everything that was saved in the web interface since then")
        command.add_argument("--discard-new-data", action="store_true",
                             help="accept that loss without a question")
    for command in (change, back, handover):
        command.add_argument("--wait", type=_minutes, default=0, metavar="MINUTES",
                             help="pause the pickup of new tickets and wait so long for active "
                             "jobs; the pause state of each project is restored afterwards")
        command.add_argument("--replace-units", action="store_true",
                             help="accept changed service unit files without a question")
        command.add_argument("--dry-run", action="store_true",
                             help="check everything, show the changes and change nothing")
    clean = commands.add_parser(
        "prune", help="delete old releases",
        description="Delete all releases except the current and the previous one. Backups, "
        "releases in use and unknown folders stay.")
    clean.add_argument("--yes", action="store_true", help="delete without a question")
    clean.add_argument("--dry-run", action="store_true", help="show the list and delete nothing")
    show = commands.add_parser("status", help="show the state of the installation",
                               description="Show the state of the installation. Needs no sudo and "
                               "changes nothing.")
    for command, action in ((setup, install), (change, update), (back, rollback),
                            (handover, take_over), (clean, prune), (show, status)):
        command.add_argument("--root", type=Path, metavar="FOLDER",
                             help="installation folder (default ~/apps/adore)")
        command.set_defaults(action=action)
    args = parser.parse_args(argv)
    return args.action(args)


if __name__ == "__main__":
    # A terminal without UTF-8 shows other characters escaped instead of failing.
    for output in (sys.stdout, sys.stderr):
        output.reconfigure(errors="backslashreplace")
    os.umask(0o077)
    try:
        raise SystemExit(main())
    except (ServerError, OSError) as failure:
        print(f"adore-server: error: {failure}", file=sys.stderr, flush=True)
        raise SystemExit(1) from failure
    except (KeyboardInterrupt, Interrupted) as failure:
        print("adore-server: stopped", file=sys.stderr, flush=True)
        raise SystemExit(130) from failure
