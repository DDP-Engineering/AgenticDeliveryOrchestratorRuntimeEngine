"""systemd units, sudo and the health of the running services."""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
import difflib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import tempfile
import time

from .layout import Account, Interrupted, Layout, Release, ServerError, Settings

WEB, WORKER = UNITS = ("adore-web.service", "adore-web-worker.service")
UNIT_FOLDER = Path("/etc/systemd/system")
START_SECONDS = 90
_TEMPLATES = Path(__file__).resolve().parent / "units"
_SYSTEM_PATH = "/usr/local/bin:/usr/bin:/bin"


def _environment() -> dict[str, str]:
    """English messages without colours or a pager."""
    return {**os.environ, "LC_ALL": "C.UTF-8", "SYSTEMD_COLORS": "0", "SYSTEMD_PAGER": ""}


def run(argv: list[str], *, timeout: float = 30) -> subprocess.CompletedProcess[str]:
    """
    Run a system command with English messages and captured output.
    Raises ServerError: The command is missing or does not end in time.
    """
    try:
        return subprocess.run(argv, env=_environment(), stdin=subprocess.DEVNULL,
                              capture_output=True, encoding="utf-8", errors="replace",
                              timeout=timeout, check=False)
    except FileNotFoundError as error:
        raise ServerError(f"{argv[0]} is not installed") from error
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ServerError(f"{argv[0]} failed: {error}") from error


def system_command(name: str) -> str:
    """Find a system program at a fixed place; the printed sudo rule names the same path."""
    return shutil.which(name, path="/usr/bin:/bin") or f"/usr/bin/{name}"


class Sudo:
    """
    Run single commands as root; sudo itself asks for the password.
    Not with subprocess.run: it kills its child on a stop, and sudo belongs to root.
    """

    def __init__(self) -> None:
        try:
            os.close(os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY))
            self.options: list[str] = []
        except OSError:
            self.options = ["-n"]

    def check(self, *, ask: bool = True) -> None:
        """
        Let sudo ask for the password now, before anything is changed.
        ask: Otherwise only a password that sudo still remembers counts.
        Raises ServerError: sudo is missing or refuses.
        """
        try:
            code = subprocess.Popen(["sudo", *(self.options if ask else ["-n"]), "true"]).wait()
        except OSError as error:
            raise ServerError("sudo is not available; it is needed to install the services. "
                              "Nothing was changed") from error
        if code:
            hint = ("" if not self.options else
                    " There is no terminal to ask for a password; run the command in one.")
            raise ServerError(f"sudo refused; it is needed to install the services.{hint} "
                              "Nothing was changed")

    def __call__(self, *argv: str, timeout: float = 120, ask: bool = True) -> str:
        """
        Run one command as root.
        ask: sudo may ask for a password when there is a terminal.
        A stop signal waits for the command, so that the cleanup finds a clear state.
        Raises ServerError: The command failed; the message has its last line.
        """
        try:
            options = self.options if ask else ["-n"]
            process = subprocess.Popen(["sudo", *options, *argv], env=_environment(),
                                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
        except OSError as error:
            raise ServerError(f"sudo failed: {error}") from error
        try:
            output, errors = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            raise ServerError(f"sudo {' '.join(argv)} did not end in {timeout:.0f} seconds"
                              ) from error
        except Interrupted:
            with suppress(subprocess.TimeoutExpired):
                process.communicate(timeout=timeout)
            raise
        if process.returncode:
            lines = (errors or output).strip().splitlines() or ["no message"]
            raise ServerError(f"sudo {' '.join(argv)} failed: {lines[-1]}")
        return output

    def systemctl(self, action: str, *units: str, ask: bool = True) -> None:
        """Run systemctl exactly as the optional sudo rule allows it."""
        self(system_command("systemctl"), action, *units, ask=ask)

    def needs_password(self, action: str, unit: str) -> bool:
        """Whether sudo runs this call only because it still remembers a password."""
        return bool(run(["sudo", "-k", "-n", system_command("systemctl"), action,
                         unit]).returncode)


_PROPERTIES = ("LoadState", "ActiveState", "SubState", "Result", "ExecMainStatus", "MainPID",
               "NRestarts", "FragmentPath", "NeedDaemonReload", "UnitFileState",
               "ActiveEnterTimestamp", "InvocationID")


@dataclass(frozen=True)
class Service:
    """What systemd says about one unit at one moment."""

    unit: str
    values: dict[str, str]

    @property
    def active(self) -> bool:
        """Any state with a process, or with a restart that waits."""
        return self.values["ActiveState"] not in ("inactive", "failed")

    @property
    def running(self) -> bool:
        return self.values["ActiveState"] == "active" and self.values["SubState"] == "running"

    @property
    def crashed(self) -> bool:
        return (self.values["ActiveState"] == "failed"
                or self.values["SubState"].startswith("auto-restart"))

    @property
    def ending(self) -> str:
        """How the latest process ended."""
        number = self.values["ExecMainStatus"]
        killed = self.values["Result"] in ("signal", "core-dump")
        return f"killed by signal {number}" if killed else f"exit code {number}"

    @property
    def enabled(self) -> bool:
        return self.values["UnitFileState"] == "enabled"

    @property
    def pid(self) -> int:
        return int(self.values["MainPID"] or 0)

    def release_folder(self) -> Path | None:
        """
        The package folder that the running process was started from.
        Returns: None when the process ended or cannot be inspected.
        """
        try:
            program = Path(os.readlink(f"/proc/{self.pid}/exe"))
        except OSError:
            return None
        return program.parents[2] if len(program.parents) > 2 else None


def read_service(unit: str) -> Service:
    """
    Ask systemd for the state of a unit; needs no sudo.
    Raises ServerError: systemd does not answer completely.
    """
    result = run([system_command("systemctl"), "show", "--no-pager",
                  f"--property={','.join(_PROPERTIES)}", "--", unit])
    values = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    if result.returncode or not {"LoadState", "ActiveState", "SubState"} <= set(values):
        raise ServerError(f"systemd does not answer: {result.stderr.strip() or 'no state'}")
    return Service(unit, {name: values.get(name, "") for name in _PROPERTIES})


def override_files(unit: str) -> list[str]:
    """
    Find the override files of a unit on disk; those for all services do not count.
    systemd itself names none for a unit without a file, but would use them later.
    Raises ServerError: systemd does not name its folders.
    """
    folders = run([system_command("systemctl"), "show", "--property=UnitPath", "--value"])
    if folders.returncode or not folders.stdout.strip():
        raise ServerError(f"systemd does not answer: {folders.stderr.strip() or 'no folders'}")
    parts = unit.removesuffix(".service").split("-")
    names = [f"{unit}.d", *(f"{'-'.join(parts[:count])}-.service.d"
                            for count in range(1, len(parts)))]
    return sorted({str(path) for folder in folders.stdout.split() for name in names
                   for path in (Path(folder) / name).glob("*.conf")})


def service_log(service: Service, *, sudo: Sudo | None = None) -> list[str]:
    """
    The last lines that the latest process of a service printed, without credentials.
    Returns: Only the refusal of ADORE when there is one; nothing when it cannot be read.
    """
    from adore.redaction import redact_text

    invocation = service.values["InvocationID"]
    if not re.fullmatch(r"[0-9a-f]{32}", invocation):
        return []
    argv = [system_command("journalctl"), "--no-pager", "--quiet", "--output=cat", "--lines=40",
            f"_SYSTEMD_INVOCATION_ID={invocation}"]
    try:
        text = run(argv).stdout
        if sudo and not text.strip():
            # Never wait for a password here: an account may only be allowed to start and stop.
            text = sudo(*argv, ask=False)
    except ServerError:
        return []
    # The web server also logs every request; that never explains an end.
    lines = [line for line in redact_text(text).splitlines()
             if line.strip() and not re.match(r"INFO: .* HTTP/[\d.]+\" \d+", line)]
    refusals = [line for line in lines if re.match(r"adore-web(-worker)?: error: ", line)]
    return refusals[-1:] or lines[-8:]


_FORBIDDEN_PATH = re.compile(r"[^\w/.+@~,=-]")


def check_unit_path(path: Path, name: str) -> None:
    """
    Refuse a path that systemd would read differently.
    Raises ServerError: Relative, or with a space, %, $, quote, backslash or similar.
    """
    text = str(path)
    found = _FORBIDDEN_PATH.search(text)
    if found or not path.is_absolute() or not text.isprintable():
        character = f"has the character {ascii(found[0])}" if found else "is not usable"
        raise ServerError(f"the {name} {ascii(text)} {character}, which systemd would misread. "
                          "Use a path of letters, digits and / . _ - + @ ~ , =")


def render_units(layout: Layout, settings: Settings, account: Account,
                 templates: Path = _TEMPLATES) -> dict[str, str]:
    """
    Fill the unit templates of this package.
    templates: Folder with the templates, for those of another release.
    Returns: Complete text by unit name; every program path goes through `current`.
    Raises ServerError: A value cannot be written into a unit.
    """
    for path, name in ((layout.root, "installation folder"), (settings.home, "data folder"),
                       (account.home, "home folder of the account"),
                       (settings.cert, "TLS certificate path"), (settings.key, "TLS key path")):
        if path is not None:
            check_unit_path(path, name)
    if not re.fullmatch(r"[A-Za-z0-9.:-]+", settings.host):
        raise ServerError(f"the address {ascii(settings.host)} cannot be written into a unit")
    python = layout.current / "python"
    tools = python / "lib/python3.12/site-packages/adore/_native_tools"
    listen = ["--host", settings.host, "--port", str(settings.port)]
    if settings.cert and settings.key:
        listen += ["--tls-cert", str(settings.cert), "--tls-key", str(settings.key)]
    values = {
        "ROOT": str(layout.root), "HOME": str(settings.home), "USER": account.name,
        "ACCOUNT_HOME": str(account.home), "PYTHON": str(python / "bin/python3.12"),
        "LISTEN": " ".join(listen),
        "PATH": ":".join(map(str, (python / "bin", tools / "node/bin", tools / "bin",
                                   account.home / ".local/bin", _SYSTEM_PATH))),
    }
    return {unit: re.sub(r"@([A-Z_]+)@", lambda match: values[match[1]],
                         (templates / unit).read_text(encoding="utf-8"))
            for unit in UNITS}


@dataclass(frozen=True)
class InstalledUnit:
    """
    A unit file before this command changes it.
    text: Its content; bytes that are not UTF-8 are kept as surrogates.
    access: Options that give a restored file its mode and owner back.
    """

    unit: str
    text: str | None
    service: Service
    access: tuple[str, ...] = ()


def read_unit(unit: str) -> InstalledUnit:
    """
    Read an installed unit file.
    Raises ServerError: The unit is a link, comes from another folder or cannot be read.
    """
    path = UNIT_FOLDER / unit
    service = read_service(unit)
    origin = service.values["FragmentPath"]
    if service.values["LoadState"] == "masked":
        raise ServerError(f"{unit} is masked; run: sudo systemctl unmask {unit}")
    if path.is_symlink():
        raise ServerError(f"{path} is a link to {os.readlink(path)}; remove it first")
    text, access = None, ()
    try:
        text, state = path.read_bytes().decode("utf-8", "surrogateescape"), path.stat()
        access = ("-m", f"{state.st_mode & 0o7777:04o}", "-o", str(state.st_uid),
                  "-g", str(state.st_gid))
    except FileNotFoundError:
        if origin and Path(origin) != path:
            raise ServerError(f"this host already has {unit} in {origin}; remove it first"
                              ) from None
    except OSError as error:
        raise ServerError(f"cannot read {path}: {error.strerror}") from error
    return InstalledUnit(unit, text, service, access)


def unit_difference(installed: InstalledUnit, expected: str, *, own: bool = False) -> str:
    """
    Show how the installed unit file differs.
    A foreign file can hold any secret, so only the names of its directives are shown.
    own: The installed file is an unchanged one of ADORE and is shown completely.
    """
    def name(line: str) -> str:
        found = re.match(r"-(\[\w+\]$|[A-Za-z]+\s*=)", line)
        return line if not line.startswith("-") else f"-{found[1] if found else ''}..."

    head, *lines = difflib.unified_diff(
        (installed.text or "").splitlines(), expected.splitlines(),
        f"installed {installed.unit}", f"new {installed.unit}", lineterm="", n=0)
    if own:
        return "\n".join([head, *lines])
    return "\n".join([head, *map(name, lines), f"Show the installed file with: systemctl cat "
                      f"{installed.unit}"])


def write_unit(sudo: Sudo, unit: str, text: str,
               access: tuple[str, ...] = ("-m", "0644", "-o", "root", "-g", "root")) -> None:
    """
    Install one unit file in one atomic step.
    access: Mode and owner as options of `install`; normally readable by all, owned by root.
    Raises ServerError: The file has not the expected content afterwards.
    """
    target = UNIT_FOLDER / unit
    content = text.encode("utf-8", "surrogateescape")
    with tempfile.NamedTemporaryFile(prefix="adore-unit-") as stream:
        stream.write(content)
        stream.flush()
        sudo("install", *access, "--", stream.name, f"{target}.new")
    sudo("mv", "-fT", "--", f"{target}.new", str(target))
    if target.read_bytes() != content:
        raise ServerError(f"{target} has not the expected content")


def fetch(settings: Settings, path: str, limit: int = 8192) -> tuple[int, bytes]:
    """
    Read one public answer of the web interface.
    limit: Bytes to read at most.
    Raises OSError or ValueError: No answer, or not one of a web server.
    """
    host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(settings.host, settings.host)
    if settings.cert:
        # The question is whether the server answers on this host, not who it is: the
        # certificate names the public address and may come from a private authority.
        context = ssl.create_default_context()
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        connection = http.client.HTTPSConnection(host, settings.port, timeout=5, context=context)
    else:
        connection = http.client.HTTPConnection(host, settings.port, timeout=5)
    try:
        connection.request("GET", path)
        response = connection.getresponse()
        return response.status, response.read(limit)
    except http.client.HTTPException as error:
        raise ValueError(f"unexpected answer: {type(error).__name__}") from error
    finally:
        connection.close()


def fetch_json(settings: Settings, path: str, limit: int = 8192) -> tuple[int, dict]:
    """
    Read one public JSON answer of the web interface.
    Raises OSError or ValueError: No answer, or not one of ADORE.
    """
    status, content = fetch(settings, path, limit)
    answer = json.loads(content)
    if not isinstance(answer, dict):
        raise ValueError("unexpected answer")
    return status, answer


def health(settings: Settings) -> str:
    """Return "alive", or why the web interface does not answer."""
    try:
        status, answer = fetch_json(settings, "/api/v1/health")
    except (OSError, ValueError) as error:
        return f"no answer ({getattr(error, 'strerror', None) or error})"
    return "alive" if status == 200 and answer.get("status") == "alive" else f"HTTP {status}"


def readiness(settings: Settings) -> str:
    """Return "ready", or what the web interface still misses."""
    try:
        status, answer = fetch_json(settings, "/api/v1/ready")
    except (OSError, ValueError) as error:
        return f"no answer ({getattr(error, 'strerror', None) or error})"
    if status == 200 and answer.get("status") == "ready":
        return "ready"
    detail = answer.get("detail")
    components = detail.get("components") if isinstance(detail, dict) else None
    if isinstance(components, list):
        return f"not ready (no sign of life from: {', '.join(map(str, components))})"
    code = detail.get("code") if isinstance(detail, dict) else None
    return f"HTTP {status}{f' ({code})' if isinstance(code, str) else ''}"


def check_served(release: Release, settings: Settings) -> None:
    """
    Check that the web interface serves the pages and the version of this release.
    The commit is shown only after sign-in. It comes from the manifest of the folder that the
    process runs from, and wait_until_running has checked that folder.
    Raises ServerError: It serves something else.
    """
    page = release.folder / "python/lib/python3.12/site-packages/adore/web/static/index.html"
    try:
        expected = page.read_bytes()
        status, served = fetch(settings, "/", len(expected) + 1)
        _, about = fetch_json(settings, "/api/v1/about", 16 * 1024 * 1024)
    except (OSError, ValueError) as error:
        raise ServerError(f"the web interface cannot be checked: {error}") from error
    if status != 200 or served != expected or about.get("version") != release.version:
        raise ServerError(f"the web interface at {settings.url} does not serve {release.title}")


def wait_until_running(release: Release, settings: Settings, sudo: Sudo,
                       units: tuple[str, ...] = UNITS) -> None:
    """
    Wait until the services run from this release, answer and are ready.
    units: Only the web service, or both; without the worker ADORE is not ready.
    Raises ServerError: A process ended or the time is over; the message has the cause.
    """
    deadline = time.monotonic() + START_SECONDS
    while True:
        services = [read_service(unit) for unit in units]
        for service in services:
            if service.crashed:
                raise ServerError(start_failure(service, sudo))
        missing = [f"{service.unit} is {service.values['ActiveState']}"
                   for service in services if not service.running]
        missing += [f"{service.unit} runs from {service.release_folder() or 'an unknown folder'}"
                    for service in services
                    if service.running and service.release_folder() != release.folder]
        if not missing and (answer := health(settings)) != "alive":
            missing = [f"health: {answer}"]
        if not missing and WORKER in units and (answer := readiness(settings)) != "ready":
            missing = [f"readiness: {answer}"]
        if not missing:
            return
        if time.monotonic() >= deadline:
            raise ServerError(f"ADORE is not ready after {START_SECONDS} seconds: "
                              + "; ".join(missing))
        time.sleep(0.5)


def start_failure(service: Service, sudo: Sudo) -> str:
    """Describe why a service ended, with the line that ADORE printed."""
    lines: list[str] = []
    for _ in range(4):  # The journal can be a moment behind.
        lines = service_log(service, sudo=sudo)
        if lines:
            break
        time.sleep(0.5)
    text = f"{service.unit} does not start ({service.values['Result']}, {service.ending})"
    return text + ("\n  " + "\n  ".join(lines) if lines else "")


def sudo_rule(account: Account) -> str:
    """The rule that lets the account start and stop exactly the two units."""
    systemctl = system_command("systemctl")
    commands = ", ".join(f"{systemctl} {action} {unit}"
                         for unit in UNITS for action in ("start", "stop"))
    return f"{account.name} ALL=(root) NOPASSWD: {commands}"
