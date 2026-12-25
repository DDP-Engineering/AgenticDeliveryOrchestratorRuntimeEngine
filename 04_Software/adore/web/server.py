"""Entrypoint for the optional ADORE web service."""

import argparse
import errno
import ipaddress
import os
from pathlib import Path
import socket
import ssl
import stat
import sys
from typing import NoReturn

import uvicorn

from adore.web.app import create_app
from adore.web.store import WebStoreError

_PROGRAM = "adore-web"
#: The only hosts that plain HTTP may use.
_LOOPBACK = ("127.0.0.1", "::1", "localhost")
#: Seconds that open requests may still take when an HTTPS server stops.
_STOP_SECONDS = 30
#: How OpenSSL says that a certificate and a key are no pair: same key type, other key type.
_NO_PAIR = ("KEY_VALUES_MISMATCH", "KEY_TYPE_MISMATCH", "NO_CERTIFICATE_ASSIGNED",
            "NO_PRIVATE_KEY_ASSIGNED")


class StartError(RuntimeError):
    """The web server cannot start; the message is one line for the operator."""


class _Parser(argparse.ArgumentParser):
    """Report a wrong option without the usage text: the service log gets one line."""

    def error(self, message: str) -> NoReturn:
        self.exit(2, f"{self.prog}: error: {' '.join(message.splitlines())}\n")


def _open_regular(path: Path, name: str) -> int:
    """Open a file for reading; a named pipe is refused instead of waited for."""
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    except OSError as exc:
        raise StartError(f"cannot read the {name} {path}: {exc.strerror}") from exc
    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
        os.close(descriptor)
        raise StartError(f"the {name} {path} is not a regular file")
    return descriptor


def _check_private(path: Path, info: os.stat_result) -> None:
    """Refuse a key that an account other than this one can open. POSIX only."""
    if info.st_uid != os.geteuid():
        raise StartError(f"the TLS key {path} belongs to another account; it must belong to the "
                         "account that runs ADORE and have mode 0600")
    if info.st_mode & 0o077:
        raise StartError(f"the TLS key {path} is open to other accounts (mode "
                         f"{stat.S_IMODE(info.st_mode):04o}); set mode 0600")


def _tls_context(cert: Path, key: Path) -> ssl.SSLContext:
    """
    Load the certificate and key once, for the whole life of the server.
    On POSIX the key is loaded through its open file, so it is the file whose
    owner and mode were checked, even when the path changes meanwhile. Windows
    has no such modes, so nothing is checked there; `_start` says so.
    Raises StartError: One line for each cause, never with key content.
    """
    def refuse_passphrase() -> str:
        # Without this callback OpenSSL would ask on the terminal.
        raise StartError(f"the TLS key {key} is encrypted; ADORE needs a key without a passphrase")

    os.close(_open_regular(cert, "TLS certificate"))
    try:
        ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cert)
    except (OSError, ValueError) as exc:
        raise StartError(
            f"the TLS certificate {cert} has no usable certificate in PEM form") from exc
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    descriptor = _open_regular(key, "TLS key")
    try:
        source = str(key)
        if os.name != "nt":
            _check_private(key, os.fstat(descriptor))
            source = f"/dev/fd/{descriptor}"
        context.load_cert_chain(cert, source, refuse_passphrase)
    except ssl.SSLError as exc:
        if exc.reason in _NO_PAIR:
            raise StartError(
                f"the TLS key {key} does not belong to the certificate {cert}") from exc
        if exc.reason:
            raise StartError(f"cannot use the TLS certificate {cert} with the key {key}: "
                             f"{exc.reason}") from exc
        raise StartError(f"the TLS key {key} has no usable private key in PEM form") from exc
    except OSError as exc:
        raise StartError(f"cannot read the TLS certificate {cert} or the key {key}: "
                         f"{exc.strerror}") from exc
    finally:
        os.close(descriptor)
    return context


def _plain_http_refused(host: str) -> StartError:
    return StartError(f"plain HTTP is served only on loopback, not on '{host}'; give --tls-cert "
                      "and --tls-key or use a TLS reverse proxy on this host")


def _check_address(host: str, port: int, *, secure: bool) -> None:
    """
    Open and close the listener once, so that a refusal is one clear line.
    Like asyncio, it accepts a name when at least one of its addresses exists here.
    Without TLS, every address of the name must be loopback.
    """
    if not host:
        raise StartError("--host is empty")
    if not 0 <= port <= 65535:
        raise StartError(f"--port {port} is not between 0 and 65535")
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, flags=socket.AI_PASSIVE)
    except (OSError, UnicodeError) as exc:
        raise StartError(f"cannot listen on {host}: the name cannot be resolved") from exc
    if not secure and not all(ipaddress.ip_address(item[4][0]).is_loopback for item in found):
        raise _plain_http_refused(host)
    present = False
    for family, _, _, _, address in found:
        try:
            socket.create_server(address, family=family).close()
        except OSError as exc:
            if exc.errno in (errno.EADDRNOTAVAIL, errno.EAFNOSUPPORT):
                continue
            reason = ("the address is already in use" if exc.errno == errno.EADDRINUSE
                      else exc.strerror)
            raise StartError(f"cannot listen on {host} port {port}: {reason}") from exc
        present = True
    if not present:
        raise StartError(
            f"cannot listen on {host} port {port}: this host does not have the address")


def check_listener(host: str, port: int, cert: Path | None,
                   key: Path | None) -> ssl.SSLContext | None:
    """
    Refuse listen options that would stop the start, without opening the ADORE home.
    Returns: The loaded TLS context, or None for plain HTTP on loopback.
    Raises StartError: One line with the cause.
    """
    if (cert is None) != (key is None):
        raise StartError("--tls-cert and --tls-key must be given together")
    context = None
    if cert is not None and key is not None:
        context = _tls_context(cert, key)
    elif host not in _LOOPBACK:
        raise _plain_http_refused(host)
    _check_address(host, port, secure=context is not None)
    return context


def _start(args: argparse.Namespace) -> None:
    """Check everything that can refuse the start, then serve until the process is stopped."""
    context = check_listener(args.host, args.port, args.tls_cert, args.tls_key)
    if context is not None:
        # The browser is connected directly, so nobody may speak for another client.
        options = {"proxy_headers": False, "timeout_graceful_shutdown": _STOP_SECONDS,
                   "ssl_context_factory": lambda _config, _default: context}
    else:
        options = {"proxy_headers": True, "forwarded_allow_ips": "127.0.0.1,::1"}
    try:
        app = create_app(args.home)
    except (WebStoreError, OSError) as exc:
        raise StartError(f"cannot open the ADORE home: {exc}") from exc
    if args.tls_key is not None and os.name == "nt":
        print(f"{_PROGRAM}: warning: ADORE does not check on Windows who can read the TLS key "
              f"{args.tls_key}; restrict it to the account that runs ADORE", file=sys.stderr)
    uvicorn.run(app, host=args.host, port=args.port, **options)


def main(argv: list[str] | None = None) -> int:
    """Run the bundled web API and frontend; a refused start exits with code 2."""
    parser = _Parser(prog=_PROGRAM, description="ADORE web interface")
    parser.add_argument("--home", type=Path, default=None)
    parser.add_argument("--host", default="127.0.0.1",
                        help="address to listen on; outside loopback only with a certificate")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--tls-cert", type=Path, metavar="FILE",
                        help="serve HTTPS with this PEM certificate, followed by its chain")
    parser.add_argument("--tls-key", type=Path, metavar="FILE",
                        help="its unencrypted PEM key, readable only by this account")
    args = parser.parse_args(argv)
    try:
        _start(args)
    except StartError as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
