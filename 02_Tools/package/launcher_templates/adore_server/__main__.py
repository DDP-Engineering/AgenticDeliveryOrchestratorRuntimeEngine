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
from adore_server.status import status  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Run one command. Returns: 0, 1 for a failure or an unhealthy status, 2 for wrong usage."""
    parser = argparse.ArgumentParser(prog="adore-server", description="Install ADORE as "
                                     "systemd services on a Linux server and show their state.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="install | status")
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
    show = commands.add_parser("status", help="show the state of the installation",
                               description="Show the state of the installation. Needs no sudo and "
                               "changes nothing.")
    for command, action in ((setup, install), (show, status)):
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
