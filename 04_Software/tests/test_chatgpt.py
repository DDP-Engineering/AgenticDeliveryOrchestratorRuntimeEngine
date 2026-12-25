"""The server's ChatGPT credential: status, disconnect, stage tokens and sign-in."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread
import time

from adore import chatgpt
from adore.chatgpt import ChatGptError
from adore.util import CommandResult
import pytest

FAKE = Path(__file__).with_name("fake_chatgpt_helper.py")
CALLBACK = "http://localhost:1455/auth/callback"


class FakeRuntime:
    """Fake server helper transport: each operation runs the fake helper natively."""

    def __init__(self, *options: str, timeout: bool = False) -> None:
        self.options = list(options)
        self.timeout = timeout
        self.calls: list[list[str]] = []
        self.processes: list[subprocess.Popen] = []

    def command(self, directory: Path, args: list[str]) -> tuple[list[str], dict]:
        """The NativeHelper protocol: argv on the credential directory, no options."""
        return [sys.executable, "-I", str(FAKE), "--dir", str(Path(directory).resolve()),
                *self.options, *args], {}

    def runner(self, argv, **kwargs) -> CommandResult:
        """Run the fake helper, or report a wedged one as timed out."""
        argv = [str(part) for part in argv]
        self.calls.append(argv)
        if self.timeout:
            return CommandResult(argv, 124, timed_out=True)
        done = subprocess.run(argv, capture_output=True, text=True,  # noqa: S603
                              timeout=30, check=False)
        return CommandResult(argv, done.returncode, done.stdout, done.stderr)

    def popen(self, argv, **kwargs):
        """Start the fake login helper with live pipes."""
        argv = [str(part) for part in argv]
        self.calls.append(argv)
        process = subprocess.Popen(argv, stdin=subprocess.PIPE,  # noqa: S603
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.processes.append(process)
        return process


def manager(runtime: FakeRuntime) -> FakeRuntime:
    """The helper transport a token or sign-in uses: the server's own helper."""
    return runtime


def ended(runtime: FakeRuntime) -> bool:
    """Whether every helper process this sign-in started has exited."""
    return bool(runtime.processes) and all(
        process.poll() is not None for process in runtime.processes)


def signed_in(directory: Path, *, expires_in_ms: int = 3_600_000) -> None:
    """Store a fake OAuth credential the way Pi does."""
    chatgpt.prepare(directory)
    (directory / "auth.json").write_text(json.dumps({"openai-codex": {
        "type": "oauth", "access": "fake-access-token-1", "refresh": "fake-refresh-1",
        "expires": int(time.time() * 1000) + expires_in_ms, "clientId": "c", "scopes": []}}))


@pytest.mark.parametrize(("content", "mark", "expected"), [
    (None, False, "not-signed-in"),
    ("{}", False, "not-signed-in"),
    ('{"anthropic": {"type": "api_key", "key": "x"}}', False, "not-signed-in"),
    ('{"openai": {"type": "oauth", "access": "a", "refresh": "r", "expires": 1}}', False,
     "not-signed-in"),
    ('{"openai-codex": {"type": "oauth", "access": "a", "refresh": "r", "expires": 1}}', False,
     "signed-in"),
    ('﻿{"openai-codex": {"type": "oauth", "access": "a", "refresh": "r", "expires": 1}}',
     False, "signed-in"),
    ('{"openai-codex": {"type": "oauth", "access": "a", "refresh": "r", "expires": 1}}', True,
     "sign-in-again"),
    ('{"openai-codex": {"type": "oauth", "access": "a", "expires": 1}}', False, "sign-in-again"),
    ('{"openai-codex": {"type": "api_key", "key": "k"}}', False, "sign-in-again"),
    ("{broken", False, "sign-in-again"),
    ("[]", False, "sign-in-again"),
])
def test_status_reads_the_credential_files_only(tmp_path, content, mark, expected):
    """Three states from fake credential files; nothing is started."""
    directory = tmp_path / "chatgpt"
    if content is not None:
        directory.mkdir()
        (directory / "auth.json").write_text(content, encoding="utf-8")
    if mark:
        (directory / "sign-in-again").write_text("", encoding="utf-8")
    assert chatgpt.status(directory) == expected


@pytest.mark.parametrize("content", [
    None, "{broken", "[]", "{}", '{"openai-codex": 5}', '{"openai-codex": {"access": 5}}'])
def test_the_stored_tokens_are_known_for_masking(tmp_path, content):
    """Both values of a sign-in; a missing or damaged file has none."""
    directory = tmp_path / "chatgpt"
    signed_in(directory)
    assert chatgpt.stored_tokens(directory) == {"fake-access-token-1", "fake-refresh-1"}
    (directory / "auth.json").unlink()
    if content is not None:
        (directory / "auth.json").write_text(content, encoding="utf-8")
    assert chatgpt.stored_tokens(directory) == set()


def test_credential_directory_is_private(tmp_path):
    """prepare() creates the private directory and writes no other file."""
    directory = chatgpt.credential_dir(tmp_path)
    assert directory == tmp_path / "chatgpt"
    chatgpt.prepare(directory)
    chatgpt.prepare(directory)
    assert list(directory.iterdir()) == []
    if os.name == "posix":
        assert directory.stat().st_mode & 0o777 == 0o700


def test_disconnect_deletes_the_credential(tmp_path):
    """Disconnect removes auth.json and the mark."""
    directory = tmp_path / "chatgpt"
    signed_in(directory)
    (directory / "sign-in-again").write_text("", encoding="utf-8")
    chatgpt.disconnect(directory)
    assert chatgpt.status(directory) == "not-signed-in"
    assert not (directory / "auth.json").exists()
    assert not (directory / "sign-in-again").exists()
    chatgpt.disconnect(directory)
    chatgpt.disconnect(tmp_path / "absent")


def test_stage_token_runs_one_server_helper_operation(tmp_path):
    """One helper operation on the credential directory, token on stdout only."""
    directory = tmp_path / "chatgpt"
    signed_in(directory)
    runtime = FakeRuntime()
    token = chatgpt.bearer_token(manager(runtime), directory, 2100)
    assert token == "fake-access-token-1"
    assert len(runtime.calls) == 1
    run = runtime.calls[0]
    assert run[-3:] == ["token", "--min-validity-seconds", "2100"]
    assert "fake-access" not in " ".join(run)


@pytest.mark.parametrize(("setup", "options", "code", "started"), [
    ("none", [], "not-signed-in", False),
    ("marked", [], "sign-in-again", False),
    ("corrupt", [], "sign-in-again", False),
    ("expiring", ["--refuse"], "sign-in-again", True),
    ("valid", ["--answer", "not-eligible"], "not-eligible", True),
    ("valid", ["--answer", "unavailable"], "unavailable", True),
    ("valid", ["--answer", "garbage"], "helper-failed", True),
])
def test_stage_token_failures_are_typed(tmp_path, setup, options, code, started):
    """Missing, refused and unreadable answers fail closed with their code."""
    directory = tmp_path / "chatgpt"
    if setup in {"valid", "marked", "expiring"}:
        signed_in(directory, expires_in_ms=60_000 if setup == "expiring" else 3_600_000)
    if setup == "marked":
        (directory / "sign-in-again").write_text("", encoding="utf-8")
    if setup == "corrupt":
        chatgpt.prepare(directory)
        (directory / "auth.json").write_text("{broken", encoding="utf-8")
    runtime = FakeRuntime(*options)
    with pytest.raises(ChatGptError) as caught:
        chatgpt.bearer_token(manager(runtime), directory, 2100)
    assert caught.value.code == code
    assert caught.value.sentence()
    assert bool(runtime.calls) is started
    if setup == "expiring":
        assert chatgpt.status(directory) == "sign-in-again"


def test_a_successful_refresh_clears_the_sign_in_again_mark(tmp_path):
    """The mark is ADORE's memory of a refused refresh; a good token clears it."""
    directory = tmp_path / "chatgpt"
    signed_in(directory, expires_in_ms=60_000)
    assert chatgpt.bearer_token(manager(FakeRuntime()), directory, 2100) == "fake-access-token-2"
    assert chatgpt.status(directory) == "signed-in"


def test_a_helper_timeout_is_unavailable(tmp_path):
    """A wedged helper, stopped by the runner's bound, is reported unavailable."""
    directory = tmp_path / "chatgpt"
    signed_in(directory)
    runtime = FakeRuntime(timeout=True)
    with pytest.raises(ChatGptError) as caught:
        chatgpt.bearer_token(manager(runtime), directory, 2100)
    assert caught.value.code == "unavailable"
    assert len(runtime.calls) == 1


def test_concurrent_token_requests_share_the_credential_lock(tmp_path):
    """Two stages at once: one rotation, one valid credential, the same token."""
    directory = tmp_path / "chatgpt"
    signed_in(directory, expires_in_ms=60_000)
    tokens: list[str] = []
    threads = [Thread(target=lambda: tokens.append(
        chatgpt.bearer_token(manager(FakeRuntime()), directory, 2100))) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    stored = json.loads((directory / "auth.json").read_text(encoding="utf-8"))["openai-codex"]
    assert tokens == ["fake-access-token-2", "fake-access-token-2"]
    assert stored["refresh"] == "fake-refresh-2"
    assert not (directory / "auth.json.lock").exists()


def start(tmp_path, *options: str, method: str = "browser",
          ) -> tuple[chatgpt.SignIn, FakeRuntime, Path, Path]:
    """Start a fake sign-in that records the pasted line."""
    directory = tmp_path / "chatgpt"
    record = tmp_path / "pasted.txt"
    runtime = FakeRuntime("--record", str(record), *options)
    session = chatgpt.SignIn(manager(runtime), directory, method=method, popen=runtime.popen)
    return session, runtime, directory, record


def test_sign_in_returns_the_link_and_stores_the_credential(tmp_path):
    """Link out, matching redirect address in, credential stored, mark cleared."""
    session, runtime, directory, record = start(tmp_path)
    started = session.start()
    url = started["authorize_url"]
    assert started == {"method": "browser", "authorize_url": url,
                       "expires_in": chatgpt.SIGN_IN_SECONDS}
    assert url.startswith("https://auth.openai.com/") and "state=fake-state" in url
    login = runtime.calls[0]
    assert login[login.index("--dir") + 1] == str(directory.resolve())
    assert login[-3:] == ["login", "--method", "browser"]
    (directory / "sign-in-again").write_text("", encoding="utf-8")
    redirect = f"{CALLBACK}?code=fake-code&state=fake-state-0123456789&client_id=x"
    session.submit(redirect)
    assert record.read_text(encoding="utf-8") == redirect + "\n"
    assert chatgpt.status(directory) == "signed-in"
    assert session.finished


@pytest.mark.parametrize(("address", "code"), [
    ("https://example.com/auth/callback?code=c&state=fake-state-0123456789", "redirect-invalid"),
    ("http://localhost:1455/other?code=c&state=fake-state-0123456789", "redirect-invalid"),
    ("http://127.0.0.1:1455/auth/callback?code=c&state=fake-state-0123456789",
     "redirect-invalid"),
    (f"{CALLBACK}?state=fake-state-0123456789", "redirect-invalid"),
    ("not a url", "redirect-invalid"),
    (f"{CALLBACK}?code=c&state=another-state", "state-mismatch"),
    (f"{CALLBACK}?code=c", "state-mismatch"),
])
def test_a_wrong_address_is_refused_and_the_sign_in_stays_pending(tmp_path, address, code):
    """Nothing reaches the helper; a correct paste afterwards still signs in."""
    session, _, directory, record = start(tmp_path)
    session.start()
    with pytest.raises(ChatGptError) as caught:
        session.submit(address)
    assert caught.value.code == code
    assert not record.exists() and not session.finished
    session.submit(f"{CALLBACK}?code=c&state=fake-state-0123456789")
    assert chatgpt.status(directory) == "signed-in"


@pytest.mark.parametrize(("address", "options", "code"), [
    (f"{CALLBACK}?error=access_denied&state=fake-state-0123456789", [], "denied"),
    (f"{CALLBACK}?error=subscription_sharing_user_not_eligible&state=fake-state-0123456789",
     [], "not-eligible"),
    (f"{CALLBACK}?error=server_error&state=fake-state-0123456789", [], "refused"),
    (f"{CALLBACK}?code=c&state=fake-state-0123456789", ["--answer", "not-eligible"],
     "not-eligible"),
    (f"{CALLBACK}?code=c&state=fake-state-0123456789", ["--answer", "code-rejected"],
     "code-rejected"),
    (f"{CALLBACK}?code=c&state=fake-state-0123456789", ["--answer", "unavailable"],
     "unavailable"),
])
def test_an_openai_refusal_ends_the_sign_in(tmp_path, address, options, code):
    """A refusal ends the pending sign-in and keeps the stored credential."""
    session, _, directory, _ = start(tmp_path, *options)
    signed_in(directory)
    before = (directory / "auth.json").read_bytes()
    session.start()
    with pytest.raises(ChatGptError) as caught:
        session.submit(address)
    assert caught.value.code == code and session.finished
    assert (directory / "auth.json").read_bytes() == before
    with pytest.raises(ChatGptError) as again:
        session.submit(f"{CALLBACK}?code=c&state=fake-state-0123456789")
    assert again.value.code == "not-pending"


def test_cancel_and_expiry_end_the_helper(tmp_path):
    """Cancel stops the waiting helper; an expired sign-in is not pending."""
    session, runtime, _, _ = start(tmp_path)
    session.start()
    session.cancel()
    assert session.finished and ended(runtime)
    clock = [0.0]
    session, _, _, _ = start(tmp_path)
    session.clock = lambda: clock[0]
    session.start()
    clock[0] = chatgpt.SIGN_IN_SECONDS + 1
    assert session.expired
    with pytest.raises(ChatGptError) as caught:
        session.submit(f"{CALLBACK}?code=c&state=fake-state-0123456789")
    assert caught.value.code == "not-pending"


def test_a_helper_that_never_shows_a_link_is_unavailable(tmp_path):
    """A start that produces no link in time fails and cleans up."""
    session, runtime, _, _ = start(tmp_path, "--hang")
    with pytest.raises(ChatGptError) as caught:
        session.start(timeout=1)
    assert caught.value.code == "unavailable" and session.finished
    assert ended(runtime)


def test_a_helper_silent_after_the_address_is_ended_without_blocking(tmp_path):
    """A helper that never answers is killed and removed; the call returns."""
    session, runtime, _, _ = start(tmp_path, "--hang-after")
    session.start()
    started = time.monotonic()
    with pytest.raises(ChatGptError) as caught:
        session.submit(f"{CALLBACK}?code=c&state=fake-state-0123456789", timeout=1)
    assert caught.value.code == "unavailable" and session.finished
    assert time.monotonic() - started < 10
    assert ended(runtime)


def test_a_bounded_runner_timeout_is_unavailable(tmp_path):
    """A runner that raises TimeoutError (the web probe's bound) is a typed failure."""
    directory = tmp_path / "chatgpt"
    signed_in(directory)
    runtime = FakeRuntime()

    def bounded(argv, **kwargs):
        runtime.calls.append([str(part) for part in argv])
        raise TimeoutError()

    runtime.runner = bounded
    with pytest.raises(ChatGptError) as caught:
        chatgpt.bearer_token(manager(runtime), directory, 2100)
    assert caught.value.code == "unavailable"
    assert len(runtime.calls) == 1


def test_an_abandoned_sign_in_ends_itself(tmp_path, monkeypatch):
    """After SIGN_IN_SECONDS the helper is stopped without another request."""
    monkeypatch.setattr(chatgpt, "SIGN_IN_SECONDS", 0.5)
    session, runtime, _, _ = start(tmp_path)
    session.start()
    deadline = time.monotonic() + 10
    # The session is marked finished just before its helper is stopped.
    while not (session.finished and ended(runtime)) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert session.finished
    assert ended(runtime)


def wait_finished(session: chatgpt.SignIn) -> bool:
    """Poll a device-code sign-in until the helper answers (bounded)."""
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if session.poll():
            return True
        time.sleep(0.05)
    return False


def test_device_code_sign_in_needs_no_paste(tmp_path):
    """The code and address are returned; an approval is observed by poll()."""
    session, runtime, directory, record = start(tmp_path, method="device_code")
    started = session.start()
    assert started == {"method": "device_code", "user_code": "ABCD-1234",
                       "verification_uri": "https://auth.openai.com/codex/device",
                       "expires_in": 900}
    login = runtime.calls[0]
    assert login[-3:] == ["login", "--method", "device_code"]
    assert session.pending and session.device == {
        "user_code": "ABCD-1234", "verification_uri": "https://auth.openai.com/codex/device",
        "expires_in": 900}
    with pytest.raises(ChatGptError) as caught:
        session.submit(f"{CALLBACK}?code=c&state=fake-state-0123456789")
    assert caught.value.code == "not-pending"
    assert wait_finished(session)
    assert chatgpt.status(directory) == "signed-in" and session.finished
    assert not record.exists()


@pytest.mark.parametrize("answer", ["device-code-expired", "denied", "refused"])
def test_a_device_code_that_is_not_approved_ends_the_sign_in(tmp_path, answer):
    """Expiry and refusals surface on the next poll and keep the stored credential."""
    session, _, directory, _ = start(tmp_path, "--answer", answer, method="device_code")
    signed_in(directory)
    before = (directory / "auth.json").read_bytes()
    session.start()
    with pytest.raises(ChatGptError) as caught:
        wait_finished(session)
    assert caught.value.code == answer and session.finished
    assert (directory / "auth.json").read_bytes() == before


def test_device_code_login_that_openai_does_not_offer_fails_at_start(tmp_path):
    """No device code from OpenAI: start fails with its own cause and nothing waits."""
    session, _, _, _ = start(tmp_path, "--answer", "device-code-unavailable",
                             method="device_code")
    with pytest.raises(ChatGptError) as caught:
        session.start()
    assert caught.value.code == "device-code-unavailable" and session.finished
    assert caught.value.sentence()


_DEVICE = "https://auth.openai.com/codex/device"


@pytest.mark.parametrize("bad", [
    {"event": "device_code", "user_code": "x y", "verification_uri": _DEVICE, "expires_in": 900},
    {"event": "device_code", "user_code": "ABCD-1234",
     "verification_uri": "https://evil.example/codex/device", "expires_in": 900},
    {"event": "device_code", "user_code": "ABCD-1234", "verification_uri": _DEVICE,
     "expires_in": 0},
    {"event": "auth_url",
     "url": "https://auth.openai.com/oauth/authorize?state=fake-state-0123456789"},
])
def test_a_device_code_start_refuses_an_unexpected_first_answer(tmp_path, bad):
    """Only a well-formed device code on OpenAI's own page starts a device sign-in."""
    script = tmp_path / "helper.py"
    script.write_text("import json,sys,time\nprint(json.dumps(" + repr(bad) + "),flush=True)\n"
                      "time.sleep(30)\n", encoding="utf-8")

    def popen(argv, **kwargs):
        return subprocess.Popen([sys.executable, "-I", str(script)],  # noqa: S603
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL)

    session = chatgpt.SignIn(manager(FakeRuntime()), tmp_path / "chatgpt",
                             method="device_code", popen=popen)
    with pytest.raises(ChatGptError) as caught:
        session.start(timeout=10)
    assert caught.value.code == "helper-failed" and session.finished
