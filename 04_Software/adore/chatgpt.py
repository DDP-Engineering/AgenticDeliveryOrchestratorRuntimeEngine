"""The ADORE server's one ChatGPT sign-in and the short-lived tokens runs get."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
import json
import math
import os
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
from threading import Lock, Thread, Timer
from time import monotonic, time
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from adore.branding import CHATGPT_CREDENTIAL_DIR
from adore.pi_providers import CHATGPT_PI_PROVIDER, CHATGPT_TOKEN_VARIABLE
from adore.resource_lock import ResourceLockError, resource_lock
from adore.setting_rules import numeric_domain
from adore.util import (
    background_process_options,
    read_agent_file,
    run_command,
    strict_json_loads,
)

AUTH_FILE = "auth.json"
MARK_FILE = "sign-in-again"
#: Pi provider whose OAuth credential the server stores (ChatGPT Plus/Pro).
PI_CREDENTIAL = CHATGPT_PI_PROVIDER
#: Sign-in methods: OpenAI's device code (default) or the browser link.
METHODS = ("device_code", "browser")
#: The redirect address of Pi's browser sign-in; a browser without Pi beside it
#: fails to load it, and the administrator pastes it into ADORE.
CALLBACK_URL = "http://localhost:1455/auth/callback"
AUTHORIZE_PREFIX = "https://auth.openai.com/"
#: OpenAI's page where the administrator enters a device code.
DEVICE_PAGE = "https://auth.openai.com/codex/device"
#: Extra wait past a device code's expiry, so the helper reports it itself.
DEVICE_GRACE_SECONDS = 60
#: Longest stage limit a ChatGPT project accepts: an access token lasts 60
#: minutes minus Pi's 3-minute margin, and ADORE asks for 5 minutes more.
MAX_STAGE_SECONDS = numeric_domain("budgets.per_gate_timeout_seconds", "chatgpt")["maximum"]
TOKEN_MARGIN_SECONDS = 300
#: The only variable a ChatGPT stage receives (Pi provider `openai-codex`).
TOKEN_VARIABLE = CHATGPT_TOKEN_VARIABLE
#: How long a started sign-in waits for the redirect address.
SIGN_IN_SECONDS = 900
TOKEN_TIMEOUT_SECONDS = 90.0
STATUSES = ("signed-in", "not-signed-in", "sign-in-again")
#: Cause codes the helper script may answer with.
HELPER_CODES = frozenset({
    "not-signed-in", "sign-in-again", "not-eligible", "denied", "code-rejected",
    "unavailable", "unreadable", "too-long", "refused", "failed",
    "device-code-unavailable", "device-code-expired",
})
#: One English sentence per cause, for run evidence and logs.
SENTENCES = {
    "not-signed-in": "ADORE is not signed in with ChatGPT; an administrator signs in under "
                     "Settings > Agent and model.",
    "sign-in-again": "The ChatGPT sign-in can no longer be refreshed; an administrator signs in "
                     "again under Settings > Agent and model.",
    "not-eligible": "OpenAI refused the ChatGPT account: its plan cannot share the subscription "
                    "with Pi (subscription_sharing_user_not_eligible).",
    "denied": "The ChatGPT sign-in was declined.",
    "device-code-unavailable": "OpenAI does not offer sign-in with a device code here; "
                               "use the browser link instead.",
    "device-code-expired": "The device code expired before it was approved; start the "
                           "sign-in again.",
    "code-rejected": "OpenAI rejected the sign-in code; it expired or was already used. Start "
                     "the sign-in again.",
    "refused": "OpenAI refused the ChatGPT sign-in.",
    "unavailable": "OpenAI could not be reached for the ChatGPT sign-in; check the server's "
                   "network and try again.",
    "unreadable": "The stored ChatGPT sign-in cannot be read; disconnect it, then sign in again.",
    "too-long": "A ChatGPT access token does not last as long as this stage limit; use a stage "
                f"limit of at most {MAX_STAGE_SECONDS} seconds.",
    "redirect-invalid": f"Paste the full address the browser showed, starting with {CALLBACK_URL}.",
    "state-mismatch": "This address belongs to another sign-in attempt; paste the address that "
                      "follows the latest link.",
    "not-pending": "No ChatGPT sign-in is waiting; start it again.",
    "helper-failed": "ADORE's ChatGPT helper could not run on the server. As the ADORE "
                     "service account, run 'adore pi install', then 'adore pi verify'.",
    "failed": "The ChatGPT sign-in failed.",
}
#: Why the server's helper cannot run, by closed cause: never a path or host detail.
HELPER_REASONS = {
    "node-missing": "Node is not installed for the ADORE service account.",
    "node-invalid": "Node did not report a readable version.",
    "node-incompatible": "Managed Pi needs Node 22.23.4 or later in the 22.x line.",
    "npm-missing": "npm is not installed for the selected Node.",
    "npm-failed": "Installing managed Pi with npm failed.",
    "pi-missing": "Managed Pi is not installed.",
    "version-invalid": "Managed Pi reports an unexpected version.",
    "permission-denied": "The ADORE service account cannot use the managed Pi files.",
    "timeout": "Checking managed Pi timed out.",
    "executor-exit": "Managed Pi did not start.",
    "helper-missing": "The ChatGPT helper is missing from this ADORE installation.",
}
_TOKEN_RE = re.compile(r"[A-Za-z0-9._~+/=-]{16,16384}")
_STATE_RE = re.compile(r"[A-Za-z0-9._~-]{8,512}")
_USER_CODE_RE = re.compile(r"[A-Za-z0-9]{2,16}(?:-[A-Za-z0-9]{2,16}){0,3}")
_AUTH_LIMIT = 1_048_576
_LINE_LIMIT = 65_536
_EOF = object()



class ChatGptError(RuntimeError):
    """
    A typed, value-free ChatGPT sign-in or token failure.
    `code` is one of `SENTENCES`; the interface localizes it.
    """

    def __init__(self, code: str, reason: str = "") -> None:
        """
        Carry one cause code and, for a helper that cannot run, why.
        reason: A `HELPER_REASONS` key; anything else is dropped.
        """
        super().__init__(code)
        self.code = code if isinstance(code, str) and code in SENTENCES else "failed"
        self.reason = reason if reason in HELPER_REASONS else ""

    def diagnostic(self) -> str:
        """The closed English reason, or "" when there is none."""
        return HELPER_REASONS.get(self.reason, "")

    def sentence(self) -> str:
        """The English sentence for evidence and logs."""
        return " ".join(part for part in (SENTENCES[self.code], self.diagnostic()) if part)




class NativeHelper:
    """
    Trusted native OAuth transport, with no project code or shell.
    Uses only verified managed Node/Pi and the packaged helper. The
             helper never loads project extensions and never starts children.
    """

    def __init__(self, *, runner=run_command) -> None:
        """Bind the injectable native command boundary."""
        self.runner = runner

    def command(self, directory: Path, args: list[str]) -> tuple[list[str], dict]:
        """
        Return verified argv and an isolated native child environment.
        directory: ADORE-owned credential directory outside the project.
        args: Trusted helper operation and validity limit.
        Returns: Native argv and explicit cwd/environment options.
        Raises ChatGptError: Missing managed prerequisites or packaged helper.
        """
        from adore.pi_installation import (
            PI_PACKAGE,
            PiInstallationError,
            host_environment,
            verify_pi,
        )

        script = Path(__file__).with_name("executor") / "adore-chatgpt.mjs"
        try:
            pi = verify_pi(runner=self.runner)
            if not script.is_file() or script.is_symlink():
                raise ChatGptError("helper-failed", "helper-missing")
        except TimeoutError as exc:
            raise ChatGptError("unavailable") from exc
        except PiInstallationError as exc:
            raise ChatGptError("helper-failed", exc.reason) from exc
        except OSError as exc:
            raise ChatGptError("helper-failed") from exc
        directory = directory.resolve()
        env = host_environment(path=False)
        env.update(PI_CODING_AGENT_DIR=str(directory), PI_TELEMETRY="0",
                   PI_SKIP_VERSION_CHECK="1", HOME=str(directory), USERPROFILE=str(directory),
                   APPDATA=str(directory), LOCALAPPDATA=str(directory),
                   XDG_CONFIG_HOME=str(directory), XDG_CACHE_HOME=str(directory),
                   PATH=str(pi.node.parent),
                   ADORE_PI_PACKAGE=str(pi.prefix / "node_modules" / PI_PACKAGE))
        return [str(pi.node), str(script), *args], {"cwd": directory, "env": env}


def _answer(stdout: str) -> dict | None:
    """
    The helper's answer: its last non-empty line as one JSON object.
    stdout: Captured helper output.
    Returns: The object, or None when the output is not the protocol.
    """
    lines = [line for line in stdout[-_LINE_LIMIT:].splitlines() if line.strip()]
    if not lines:
        return None
    try:
        value = strict_json_loads(lines[-1])
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _unmark(directory: Path) -> None:
    """Forget a refused refresh."""
    (directory / MARK_FILE).unlink(missing_ok=True)


def _mark(directory: Path) -> None:
    """Remember that OpenAI refused the last refresh."""
    (directory / MARK_FILE).write_bytes(b"")


def _query(url: str) -> dict[str, str] | None:
    """Single-valued query parameters, or None for a repeated name."""
    pairs = parse_qsl(urlsplit(url).query, keep_blank_values=True)
    values = dict(pairs)
    return values if len(values) == len(pairs) else None




def credential_dir(home: str | Path | None = None) -> Path:
    """
    The server's ChatGPT credential directory.
    home: ADORE home; the resolved `adore_home()` when omitted.
    Returns: `<home>/chatgpt`.
    """
    if home is None:
        from adore.profiles import adore_home

        home = adore_home()
    return Path(home) / CHATGPT_CREDENTIAL_DIR


def prepare(directory: Path) -> Path:
    """
    Create the private credential directory.
    directory: Credential directory.
    Returns: The directory.
    Raises OSError: When the directory cannot be created.
    """
    directory.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        directory.chmod(0o700)
    return directory


def status(directory: Path) -> str:
    """
    The sign-in status, read from the files without starting Pi.
    directory: Credential directory.
    Returns: `not-signed-in` without an openai-codex entry; `sign-in-again` for an
                unreadable file or entry, or after a refused refresh;
                otherwise `signed-in`.
    """
    path = directory / AUTH_FILE
    try:
        if path.is_symlink() or (path.exists() and (not path.is_file()
                                                    or path.stat().st_size > _AUTH_LIMIT)):
            return "sign-in-again"
        raw = path.read_bytes()
    except FileNotFoundError:
        return "not-signed-in"
    except OSError:
        return "sign-in-again"
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError):
        return "sign-in-again"
    if not isinstance(data, dict):
        return "sign-in-again"
    entry = data.get(PI_CREDENTIAL)
    if entry is None:
        return "not-signed-in"
    if (not isinstance(entry, dict) or entry.get("type") != "oauth"
            or not all(isinstance(entry.get(key), str) and entry[key]
                       for key in ("access", "refresh"))
            or isinstance(entry.get("expires"), bool)
            or not isinstance(entry.get("expires"), int | float)):
        return "sign-in-again"
    return "sign-in-again" if (directory / MARK_FILE).exists() else "signed-in"


def stored_tokens(directory: Path) -> set[str]:
    """
    The token values of the stored sign-in, so that a caller can mask them.
    directory: Credential directory.
    Returns: Access and refresh token; empty when there is no readable sign-in.
    """
    try:
        raw = read_agent_file(directory / AUTH_FILE, _AUTH_LIMIT)
        entry = json.loads(raw.decode("utf-8-sig"))[PI_CREDENTIAL] if raw else {}
        return {entry[key] for key in ("access", "refresh")
                if isinstance(entry.get(key), str) and entry[key]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return set()


def disconnect(directory: Path) -> None:
    """
    Delete the stored credential and the mark.
    directory: Credential directory.
    Raises OSError: When a file cannot be removed.
    """
    if not directory.exists():
        return
    try:
        with resource_lock(directory / "refresh.lock"):
            for name in (AUTH_FILE, MARK_FILE):
                (directory / name).unlink(missing_ok=True)
    except ResourceLockError as exc:
        raise OSError("ChatGPT credential mutation is busy or unavailable") from exc


def check_redirect(url: object, state: str) -> str:
    """
    Validate a pasted redirect address before Pi sees it.
    The address must be Pi's callback with a code and the `state`
                of the pending link; an `error` parameter is OpenAI's refusal.
    url: The pasted address.
    state: `state` of the pending authorization link.
    Returns: The address, trimmed.
    Raises ChatGptError: redirect-invalid, state-mismatch, or a refusal
                (denied, not-eligible, refused).
    """
    if not isinstance(url, str):
        raise ChatGptError("redirect-invalid")
    url = url.strip()
    if (not url or len(url) > 8192 or any(ord(char) <= 32 or ord(char) == 127 for char in url)):
        raise ChatGptError("redirect-invalid")
    try:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}{parts.path}"
    except ValueError as exc:
        raise ChatGptError("redirect-invalid") from exc
    query = _query(url)
    if origin != CALLBACK_URL or query is None:
        raise ChatGptError("redirect-invalid")
    if query.get("error"):
        if query.get("state") not in (None, state):
            raise ChatGptError("state-mismatch")
        raise ChatGptError({"access_denied": "denied",
                            "subscription_sharing_user_not_eligible": "not-eligible"}
                           .get(query["error"], "refused"))
    if not query.get("code"):
        raise ChatGptError("redirect-invalid")
    if query.get("state") != state:
        raise ChatGptError("state-mismatch")
    return url


def bearer_token(helper: NativeHelper, directory: Path, min_validity_seconds: int, *,
                 timeout: float = TOKEN_TIMEOUT_SECONDS) -> str:
    """
    An access token valid for at least `min_validity_seconds`.
    Runs the server's managed Pi helper for container and local
                stages alike; only the helper opens the credential store and
                no executor image or container takes part. Pi refreshes an expiring
                credential under its own lock. A refused refresh marks the
                status sign-in-again; a good answer clears the mark. Nothing
                starts when the status is not signed-in.
    helper: The server's native helper transport.
    directory: Credential directory.
    min_validity_seconds: Seconds the token must stay valid.
    timeout: Wall-clock bound of the helper.
    Returns: The access token (memory only).
    Raises ChatGptError: With the cause code.
    """
    try:
        with resource_lock(directory / "refresh.lock", timeout=timeout):
            state = status(directory)
            if state != "signed-in":
                raise ChatGptError(state)
            argv, options = helper.command(
                directory, ["token", "--min-validity-seconds", str(int(min_validity_seconds))])
            try:
                result = helper.runner(argv, timeout=timeout, **options)
            except TimeoutError as exc:
                raise ChatGptError("unavailable") from exc
            except OSError as exc:
                raise ChatGptError("helper-failed") from exc
            if result.timed_out:
                raise ChatGptError("unavailable")
            answer = _answer(result.stdout)
            code = answer.get("status") if answer else None
            if (result.ok and code == "ok" and set(answer) == {"status", "token", "expires"}
                    and isinstance(answer["token"], str) and _TOKEN_RE.fullmatch(answer["token"])
                    and type(answer["expires"]) in (int, float)
                    and (type(answer["expires"]) is int or math.isfinite(answer["expires"]))
                    and answer["expires"] >= (time() + min_validity_seconds) * 1000):
                _unmark(directory)
                return answer["token"]
            if code == "sign-in-again":
                _mark(directory)
            raise ChatGptError(
                code if isinstance(code, str) and code in HELPER_CODES else "helper-failed")
    except ResourceLockError as exc:
        raise ChatGptError("unavailable") from exc


class SignIn:
    """
    One pending Sign in with ChatGPT, held by the web server.
    `start` runs the helper's `login`. With the device-code method
             it returns OpenAI's one-time code and page, and the helper
             polls OpenAI until the code is approved (`poll` observes it);
             with the browser method it returns the authorization link and
             `submit` validates the pasted redirect address and passes it
             on. The helper stores the credential through Pi's own store. A
             sign-in ends on success, on a refusal, on `cancel` or when its
             wait runs out.
    """

    def __init__(self, helper: NativeHelper, directory: Path, *, method: str = "device_code",
                 popen: Callable[..., Any] = subprocess.Popen,
                 clock: Callable[[], float] = monotonic) -> None:
        """
        Bind a sign-in to the selected trusted helper transport.
        helper: The server's native helper transport.
        directory: Credential directory.
        method: `device_code` or `browser`.
        popen: Process factory (tests inject a fake helper).
        clock: Monotonic clock (tests move it).
        Raises ValueError: For an unknown method.
        """
        if method not in METHODS:
            raise ValueError("unknown ChatGPT sign-in method")
        self.helper, self.directory, self.method = helper, directory, method
        self.popen, self.clock = popen, clock
        self.process = None
        self.state = ""
        #: The pending device code shown to the administrator, or None.
        self.device: dict | None = None
        self.limit = SIGN_IN_SECONDS
        self.started_at: float | None = None
        self.finished = False
        self._lines: Queue = Queue()
        self._lock = Lock()

    @property
    def expired(self) -> bool:
        """Whether the sign-in waited longer than its limit."""
        return (self.started_at is not None
                and self.clock() - self.started_at > self.limit)

    @property
    def pending(self) -> bool:
        """Whether the sign-in still waits for an approval or an address."""
        return self.started_at is not None and not self.finished and not self.expired

    def _read(self, stream) -> None:
        """Reader thread: queue each protocol object, then end-of-output."""
        try:
            for raw in iter(lambda: stream.readline(_LINE_LIMIT), b""):
                try:
                    value = strict_json_loads(raw.decode("utf-8"))
                except (UnicodeError, ValueError):
                    continue
                if isinstance(value, dict):
                    self._lines.put(value)
        except (OSError, ValueError):
            pass
        self._lines.put(_EOF)

    def _next(self, timeout: float) -> object:
        """The next protocol object, `_EOF`, or None after `timeout`."""
        try:
            return self._lines.get(timeout=timeout)
        except Empty:
            return None

    def _end(self, answered: bool) -> bool:
        """
        Mark finished and make sure the helper is gone.
        A helper that answered exits on its own once its stdin
                    closes; a silent one is killed at once. The reader
                    thread owns stdout and ends at EOF, so stdout is never
                    closed here (closing it would wait for a blocked read).
        answered: Whether the helper sent its final answer.
        Returns: True only for a clean helper exit before forced cleanup.
        """
        self.finished = True
        process = self.process
        if process is None:
            return False
        with suppress(OSError, ValueError):
            process.stdin.close()
        if answered:
            try:
                return process.wait(timeout=10) == 0
            except subprocess.TimeoutExpired:
                pass
        process.kill()
        with suppress(subprocess.TimeoutExpired):
            process.wait(timeout=10)
        return False

    def _wait(self, limit: float) -> None:
        """Record the start and stop an abandoned helper after `limit` seconds."""
        self.limit, self.started_at = limit, self.clock()
        expiry = Timer(limit, self.cancel)
        expiry.daemon = True
        expiry.start()

    def _device(self, answer: object) -> dict | None:
        """The validated device code of a helper's first answer, or None."""
        if not isinstance(answer, dict) or answer.get("event") != "device_code":
            return None
        code, page, seconds = (answer.get("user_code"), answer.get("verification_uri"),
                               answer.get("expires_in"))
        if (isinstance(code, str) and _USER_CODE_RE.fullmatch(code) and page == DEVICE_PAGE
                and type(seconds) is int and 0 < seconds <= SIGN_IN_SECONDS):
            return {"user_code": code, "verification_uri": page, "expires_in": seconds}
        return None

    def start(self, timeout: float = 60.0) -> dict:
        """
        Start the helper and return what the administrator needs next.
        timeout: Seconds to wait for the helper's first answer.
        Returns: `{method, user_code, verification_uri, expires_in}` for a
                    device code, or `{method, authorize_url, expires_in}` for
                    the browser link (shown to the administrator, never logged).
        Raises ChatGptError: unavailable (no answer in time), helper-failed,
                    or the helper's cause code.
        """
        prepare(self.directory)
        argv, options = self.helper.command(self.directory, ["login", "--method", self.method])
        try:
            self.process = self.popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, **options,
                                      **background_process_options())
        except OSError as exc:
            self.finished = True
            raise ChatGptError("helper-failed") from exc
        Thread(target=self._read, args=(self.process.stdout,), daemon=True).start()
        answer = self._next(timeout)
        if self.method == "device_code":
            device = self._device(answer)
            if device is not None:
                self.device = device
                # The helper reports the expiry itself; this only stops a silent one.
                self._wait(device["expires_in"] + DEVICE_GRACE_SECONDS)
                return {"method": self.method, **device}
        else:
            url = answer.get("url") if isinstance(answer, dict) else None
            if (isinstance(answer, dict) and answer.get("event") == "auth_url"
                    and isinstance(url, str) and url.startswith(AUTHORIZE_PREFIX)
                    and len(url) <= 8192):
                query = _query(url)
                state = query.get("state", "") if query else ""
                if _STATE_RE.fullmatch(state):
                    self.state = state
                    # An abandoned sign-in stops its helper by itself.
                    self._wait(SIGN_IN_SECONDS)
                    return {"method": self.method, "authorize_url": url,
                            "expires_in": SIGN_IN_SECONDS}
        self.cancel()
        if answer is None:
            raise ChatGptError("unavailable")
        code = answer.get("code") if isinstance(answer, dict) else None
        raise ChatGptError(
            code if isinstance(code, str) and code in HELPER_CODES else "helper-failed")

    def _finish(self, answer: object) -> None:
        """
        Validate and reap a manual or automatic helper completion.
        answer: Untrusted helper protocol object or end-of-output.
        Raises ChatGptError: Refusal, corrupt store, bad output or failed exit.
        """
        clean_exit = self._end(isinstance(answer, dict))
        if isinstance(answer, dict) and answer.get("event") == "signed-in":
            if not clean_exit:
                raise ChatGptError("helper-failed")
            _unmark(self.directory)
            if status(self.directory) != "signed-in":
                raise ChatGptError("unreadable")
            return
        if answer is None:
            raise ChatGptError("unavailable")
        code = answer.get("code") if isinstance(answer, dict) else None
        raise ChatGptError(
            code if isinstance(code, str) and code in HELPER_CODES else "helper-failed")

    def _poll(self, timeout: float = 0) -> bool:
        """
        Consume a queued completion without requiring a manual redirect.
        timeout: Bounded grace for a pipe-close/completion race.
        Returns: True for completed login, False if no event is queued.
        Raises ChatGptError: A queued failure or invalid completion.
        """
        answer = self._next(timeout)
        if answer is None:
            return False
        self._finish(answer)
        return True

    def poll(self) -> bool:
        """
        Observe an already-running helper's automatic callback completion.
        Returns: True when completed, False while still waiting or already ended.
        Raises ChatGptError: A queued refusal or invalid completion.
        Note: Starts no process and performs no new model or refresh request.
        """
        with self._lock:
            return self._poll() if self.pending else False

    def submit(self, url: object, timeout: float = 60.0) -> None:
        """
        Pass the pasted redirect address to the waiting sign-in.
        A malformed address or another attempt's `state` is refused
                    and the sign-in stays pending; an OpenAI refusal ends it.
        url: The redirect address the browser showed.
        timeout: Seconds to wait for Pi's answer.
        Raises ChatGptError: With the cause code.
        """
        with self._lock:
            if not self.pending or self.method != "browser":
                raise ChatGptError("not-pending")
            try:
                address = check_redirect(url, self.state)
            except ChatGptError as exc:
                if exc.code not in {"redirect-invalid", "state-mismatch"}:
                    self.cancel()
                raise
            if self._poll():
                return
            try:
                self.process.stdin.write(address.encode("utf-8") + b"\n")
                self.process.stdin.flush()
            except (OSError, ValueError) as exc:
                # Pi may have won the race through its native loopback callback.
                if self._poll(timeout=1):
                    return
                self.cancel()
                raise ChatGptError("helper-failed") from exc
            self._finish(self._next(timeout))

    def cancel(self) -> None:
        """End the sign-in and stop its helper process (idempotent)."""
        if self.finished:
            return
        self.finished = True
        process = self.process
        if process is not None and process.poll() is None:
            process.kill()
        if process is not None:
            with suppress(subprocess.TimeoutExpired):
                process.wait(timeout=10)
