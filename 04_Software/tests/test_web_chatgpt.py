"""Sign in with ChatGPT from the web interface: routes, roles, audit and readiness."""

from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

from adore import chatgpt
from adore.pi_installation import ManagedPi, PiInstallationError
from adore.util import CommandResult
import pytest

from tests.configuration_client import TestClient
from tests.test_chatgpt import CALLBACK
from tests.test_model_connection import project, set_executor

FAKE = Path(__file__).with_name("fake_chatgpt_helper.py")
STATE = "fake-state-0123456789"
REDIRECT = f"{CALLBACK}?code=fake-code-77&state={STATE}&client_id=x"
DEVICE = {"user_code": "ABCD-1234", "verification_uri": "https://auth.openai.com/codex/device"}
START = "/api/v1/chatgpt-sign-in"


@pytest.fixture(autouse=True)
def managed_pi(tmp_path, monkeypatch):
    """Managed Node/Pi paths for the native sign-in helper."""
    pi = ManagedPi(tmp_path / "node.exe", tmp_path / "managed pi")
    monkeypatch.setattr("adore.pi_installation.verify_pi", lambda **_: pi)
    return pi


class NativeFake:
    """Fake native helper: the managed argv runs the fake helper on the credential dir."""

    def __init__(self, *options: str) -> None:
        self.options = list(options)
        self.calls: list[list[str]] = []
        self.processes: list[subprocess.Popen] = []

    def popen(self, argv, **kwargs):
        """Start the fake helper with live pipes and the helper's own arguments."""
        argv = [str(part) for part in argv]
        self.calls.append(argv)
        if os.environ.get("FAKE_HELPER_FAIL"):
            # The managed helper's filtered environment drops the test switch.
            kwargs = {**kwargs, "env": {**kwargs["env"], "FAKE_HELPER_FAIL": "1"}}
        process = subprocess.Popen(  # noqa: S603
            [sys.executable, "-I", str(FAKE), "--dir", kwargs["env"]["PI_CODING_AGENT_DIR"],
             *self.options, *argv[2:]], **kwargs)
        self.processes.append(process)
        return process


def app_for(tmp_path, *options: str, with_project: bool = True):
    """A web app with the native fake helper and a probe runner that records calls."""
    calls: list[list[str]] = []

    def runner(argv, **_kwargs):
        calls.append([str(part) for part in argv])
        return CommandResult(list(argv), 127)

    if with_project:
        profiles = project(tmp_path)
        set_executor(profiles, "chatgpt", "gpt-5.6-luna")
        home = profiles.home
    else:
        profiles, home = None, tmp_path / "home"
    fake = NativeFake("--record", str(tmp_path / "pasted.txt"), *options)
    module = importlib.import_module("adore.web.app")
    app = module.create_app(home, probe_runner=runner, chatgpt_popen=fake.popen)
    return app, home, fake, calls


def sign_in(client: TestClient, username: str = "admin", password: str = "admin") -> dict:
    """Start a browser session and return the CSRF header."""
    csrf = client.post("/api/v1/session",
                       json={"username": username, "password": password}).json()["csrf"]
    return {"X-CSRF-Token": csrf}


def audit_text(home: Path) -> str:
    """Every audit row, as text."""
    with sqlite3.connect(home / "web.db") as connection:
        return json.dumps(connection.execute("SELECT * FROM audit").fetchall())


def settle(client: TestClient, limit: float = 20):
    """Read the status until the pending sign-in has ended (bounded)."""
    deadline = time.monotonic() + limit
    while True:
        view = client.get(START)
        if view.status_code != 200 or not view.json()["pending"] or time.monotonic() > deadline:
            return view
        time.sleep(0.05)


def codex_credential(home: Path) -> None:
    """Store a fake openai-codex OAuth credential the way Pi does."""
    directory = chatgpt.prepare(home / "chatgpt")
    (directory / "auth.json").write_text(json.dumps({"openai-codex": {
        "type": "oauth", "access": "a", "refresh": "r", "expires": 1}}), encoding="utf-8")


def test_device_code_sign_in_needs_no_project_container_or_paste(tmp_path):
    """Code and page out, approval observed on a status read, no container command."""
    app, home, fake, calls = app_for(tmp_path, "--approve-after", "1.5", with_project=False)
    with TestClient(app) as client:
        headers = sign_in(client)
        assert client.get(START).json() == {"status": "not-signed-in", "pending": False}
        started = client.post(START, headers=headers, json={})
        assert started.status_code == 200, started.text
        assert started.json() == {"method": "device_code", **DEVICE, "expires_in": 900}
        pending = client.get(START).json()
        assert pending["pending"] is True and pending["method"] == "device_code"
        assert {key: pending[key] for key in DEVICE} == DEVICE
        assert 0 < pending["expires_in"] <= 900
        done = settle(client)
        assert done.json() == {"status": "signed-in", "pending": False}
        rows = audit_text(home)
    assert chatgpt.status(home / "chatgpt") == "signed-in"
    assert fake.calls[0][2:] == ["login", "--method", "device_code"]
    assert calls == [] and not (tmp_path / "pasted.txt").exists()
    assert "chatgpt-sign-in-started" in rows and rows.count("chatgpt-sign-in-completed") == 1
    for secret in ("ABCD-1234", "codex/device", "fake-access"):
        assert secret not in rows


def test_browser_fallback_signs_the_server_in_and_out(tmp_path):
    """Link out, wrong state refused, redirect in, signed in, disconnected."""
    app, home, fake, calls = app_for(tmp_path)
    directory = home / "chatgpt"
    with TestClient(app) as client:
        headers = sign_in(client)
        started = client.post(START, headers=headers, json={"method": "browser"})
        assert started.status_code == 200
        assert started.json()["method"] == "browser"
        assert started.json()["authorize_url"].startswith("https://auth.openai.com/")
        assert started.json()["expires_in"] == chatgpt.SIGN_IN_SECONDS
        assert client.get(START).json() == {"status": "not-signed-in", "pending": True,
                                            "method": "browser"}
        wrong = client.put(START, headers=headers,
                           json={"redirect_url": f"{CALLBACK}?code=c&state=other-state-1"})
        assert wrong.status_code == 400
        assert wrong.json()["detail"]["code"] == "chatgpt_state_mismatch"
        done = client.put(START, headers=headers, json={"redirect_url": REDIRECT})
        assert done.status_code == 200
        assert done.json() == {"status": "signed-in", "pending": False}
        assert (tmp_path / "pasted.txt").read_text(encoding="utf-8") == REDIRECT + "\n"
        assert chatgpt.status(directory) == "signed-in"
        gone = client.delete(START, headers=headers)
        assert gone.json() == {"status": "not-signed-in", "pending": False}
        assert not (directory / "auth.json").exists()
        rows = audit_text(home)
    for action in ("chatgpt-sign-in-started", "chatgpt-sign-in-completed",
                   "chatgpt-disconnected"):
        assert action in rows
    for secret in (STATE, "fake-code", "auth.openai.com", "fake-access", "localhost:1455"):
        assert secret not in rows
    assert fake.calls[0][2:] == ["login", "--method", "browser"] and calls == []


@pytest.mark.parametrize(("address", "options", "status", "code"), [
    (f"{CALLBACK}?error=access_denied&state={STATE}", [], 502, "chatgpt_access_denied"),
    (f"{CALLBACK}?error=subscription_sharing_user_not_eligible&state={STATE}", [], 502,
     "chatgpt_not_eligible"),
    (REDIRECT, ["--answer", "code-rejected"], 502, "chatgpt_code_rejected"),
    (REDIRECT, ["--answer", "unavailable"], 503, "chatgpt_sign_in_unavailable"),
    (REDIRECT, ["--answer", "refused"], 502, "chatgpt_sign_in_refused"),
])
def test_an_openai_refusal_ends_the_browser_sign_in_with_its_code(tmp_path, address, options,
                                                                  status, code):
    """Each refusal has one code, ends the sign-in and is audited without values."""
    app, home, _, _ = app_for(tmp_path, *options)
    with TestClient(app) as client:
        headers = sign_in(client)
        client.post(START, headers=headers, json={"method": "browser"})
        result = client.put(START, headers=headers, json={"redirect_url": address})
        assert result.status_code == status and result.json()["detail"]["code"] == code
        assert client.get(START).json() == {"status": "not-signed-in", "pending": False}
        rows = audit_text(home)
    assert "chatgpt-sign-in-failed" in rows and code in rows
    assert STATE not in rows and "fake-code" not in rows


@pytest.mark.parametrize(("answer", "status", "code"), [
    ("device-code-expired", 410, "chatgpt_device_code_expired"),
    ("denied", 502, "chatgpt_access_denied"),
    ("not-eligible", 502, "chatgpt_not_eligible"),
])
def test_a_device_code_that_is_not_approved_is_reported_on_the_next_read(tmp_path, answer,
                                                                         status, code):
    """The cause surfaces once on a status read; the stored credential stays."""
    app, home, _, _ = app_for(tmp_path, "--answer", answer, "--approve-after", "0.1")
    codex_credential(home)
    before = (home / "chatgpt" / "auth.json").read_bytes()
    with TestClient(app) as client:
        headers = sign_in(client)
        assert client.post(START, headers=headers, json={}).status_code == 200
        view = settle(client)
        assert view.status_code == status and view.json()["detail"]["code"] == code
        assert client.get(START).json() == {"status": "signed-in", "pending": False}
        rows = audit_text(home)
    assert (home / "chatgpt" / "auth.json").read_bytes() == before
    assert rows.count("chatgpt-sign-in-failed") == 1 and code in rows


def test_device_code_login_that_openai_does_not_offer_fails_the_start(tmp_path):
    """No device code from OpenAI: a typed 503 and nothing pending."""
    app, home, _, _ = app_for(tmp_path, "--answer", "device-code-unavailable")
    with TestClient(app) as client:
        result = client.post(START, headers=sign_in(client), json={"method": "device_code"})
        assert result.status_code == 503
        assert result.json()["detail"]["code"] == "chatgpt_device_code_unavailable"
        assert client.get(START).json()["pending"] is False
    assert "chatgpt_device_code_unavailable" in audit_text(home)


def test_cancel_and_paste_without_a_pending_browser_sign_in(tmp_path):
    """A paste with nothing or a device code pending is refused; cancel ends the helper."""
    app, _, fake, _ = app_for(tmp_path, "--approve-after", "30")
    with TestClient(app) as client:
        headers = sign_in(client)
        missing = client.put(START, headers=headers, json={"redirect_url": REDIRECT})
        assert missing.status_code == 409
        assert missing.json()["detail"]["code"] == "chatgpt_sign_in_not_pending"
        client.post(START, headers=headers, json={})
        during = client.put(START, headers=headers, json={"redirect_url": REDIRECT})
        assert during.status_code == 409
        assert during.json()["detail"]["code"] == "chatgpt_sign_in_not_pending"
        cancelled = client.delete(f"{START}/pending", headers=headers)
        assert cancelled.json() == {"status": "not-signed-in", "pending": False}
    assert fake.processes[0].wait(timeout=10) is not None


def test_a_second_start_replaces_the_pending_sign_in(tmp_path):
    """Starting again ends the first helper; only the new sign-in waits."""
    app, _, fake, _ = app_for(tmp_path, "--approve-after", "30")
    with TestClient(app) as client:
        headers = sign_in(client)
        client.post(START, headers=headers, json={})
        assert client.post(START, headers=headers,
                           json={"method": "browser"}).status_code == 200
        assert fake.processes[0].wait(timeout=10) is not None
        assert fake.processes[1].poll() is None
        assert client.get(START).json()["method"] == "browser"
        assert client.put(START, headers=headers,
                          json={"redirect_url": REDIRECT}).json()["status"] == "signed-in"


@pytest.mark.parametrize("failure", ["helper-exits", "no-managed-pi"])
def test_a_helper_that_cannot_start_is_unavailable(tmp_path, monkeypatch, failure):
    """A missing or broken managed helper fails the start with a typed code."""
    if failure == "helper-exits":
        monkeypatch.setenv("FAKE_HELPER_FAIL", "1")
    else:
        def missing(**_kwargs):
            raise PiInstallationError("pi-missing", "managed Pi is not installed")
        monkeypatch.setattr("adore.pi_installation.verify_pi", missing)
    app, _, _, _ = app_for(tmp_path)
    with TestClient(app) as client:
        result = client.post(START, headers=sign_in(client), json={})
        assert result.status_code == 503
        assert result.json()["detail"]["code"] == "chatgpt_helper_failed"
        if failure == "no-managed-pi":
            assert result.json()["detail"]["message"] == "Managed Pi is not installed."
        assert client.get(START).json()["pending"] is False


def test_an_unknown_method_is_refused(tmp_path):
    """Only device_code and browser start a sign-in."""
    app, _, fake, _ = app_for(tmp_path)
    with TestClient(app) as client:
        result = client.post(START, headers=sign_in(client), json={"method": "magic"})
        assert result.status_code == 422
    assert fake.calls == []


@pytest.mark.parametrize(("method", "path", "body"), [
    ("GET", START, None),
    ("POST", START, {}),
    ("PUT", START, {"redirect_url": REDIRECT}),
    ("DELETE", f"{START}/pending", None),
    ("DELETE", START, None),
])
def test_routes_are_admin_only_and_changes_need_csrf(tmp_path, method, path, body):
    """Developers get 403 admin_required; a change without CSRF gets 403."""
    app, home, fake, _ = app_for(tmp_path)
    user = app.state.web_store.create_user("dev", "longer-password", "developer")
    app.state.web_store.set_memberships(user["id"], ["alpha"])
    with TestClient(app) as client:
        headers = sign_in(client, "dev", "longer-password")
        result = client.request(method, path, json=body, headers=headers)
        assert result.status_code == 403
        assert result.json()["detail"]["code"] == "admin_required"
    with TestClient(app) as client:
        sign_in(client)
        if method != "GET":
            result = client.request(method, path, json=body)
            assert result.status_code == 403
            assert result.json()["detail"]["code"] == "csrf_required"
    assert fake.calls == []
    assert not (home / "chatgpt" / "auth.json").exists()


def test_readiness_reports_the_sign_in_for_chatgpt_projects_only(tmp_path):
    """executor_sign_in follows the server's status; other providers omit it."""
    def offline(argv, **_kwargs):
        return CommandResult(list(argv), 127)

    profiles = project(tmp_path)
    set_executor(profiles, "chatgpt", "gpt-5.6-luna")
    module = importlib.import_module("adore.web.app")
    app = module.create_app(profiles.home, probe_runner=offline)
    with TestClient(app) as client:
        headers = sign_in(client)
        checks = client.post("/api/v1/projects/alpha/readiness-check",
                             headers=headers).json()["checks"]
        assert checks["executor_sign_in"] is False
        codex_credential(profiles.home)
        checks = client.post("/api/v1/projects/alpha/readiness-check",
                             headers=headers).json()["checks"]
        assert checks["executor_sign_in"] is True
        assert client.get("/api/v1/projects").status_code == 200
        path = profiles.config_path("alpha")
        path.write_text(path.read_text(encoding="utf-8").replace(
            'provider = "chatgpt"', 'provider = "openai"'), encoding="utf-8")
        checks = client.post("/api/v1/projects/alpha/readiness-check",
                             headers=headers).json()["checks"]
        assert "executor_sign_in" not in checks


def test_readiness_reflects_the_internet_switch(tmp_path, monkeypatch):
    """Off adds the proxy image check; On with Brave adds the key check; exa neither."""
    from tests.test_model_connection import set_internet

    proxy_present = {"value": False}

    def runner(argv, **_kwargs):
        if list(argv[-3:]) == ["image", "inspect", "adore-egress-proxy:1.0.0"]:
            return CommandResult(list(argv), 0 if proxy_present["value"] else 1)
        return CommandResult(list(argv), 127)

    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    profiles = project(tmp_path)
    module = importlib.import_module("adore.web.app")
    app = module.create_app(profiles.home, probe_runner=runner)
    path = profiles.config_path("alpha")
    base = path.read_text(encoding="utf-8")
    with TestClient(app) as client:
        headers = sign_in(client)

        def checks() -> dict:
            return client.post("/api/v1/projects/alpha/readiness-check",
                               headers=headers).json()["checks"]

        assert checks()["egress_proxy"] is False
        proxy_present["value"] = True
        result = checks()
        assert result["egress_proxy"] is True and "web_search_key" not in result
        set_internet(profiles, True, "brave")
        result = checks()
        assert "egress_proxy" not in result and result["web_search_key"] is False
        (profiles.profile_dir("alpha") / ".env").write_text("BRAVE_API_KEY=brave-test-key\n",
                                                            encoding="utf-8")
        assert checks()["web_search_key"] is True
        path.write_text(base, encoding="utf-8")
        set_internet(profiles, True)
        result = checks()
        assert "egress_proxy" not in result and "web_search_key" not in result



def test_a_chatgpt_connection_result_holds_only_while_signed_in(tmp_path, monkeypatch):
    """Disconnecting hides the saved Test AI connection result of ChatGPT projects."""
    from adore.state import StateStore

    app, home, _, _ = app_for(tmp_path)
    StateStore(tmp_path / "state").pause()
    codex_credential(home)
    module = importlib.import_module("adore.web.app")
    monkeypatch.setattr(module, "probe_model_connection", lambda config, *_a, **_k: {
        "executor": "pi", "model": config.executor.model, "ready": True, "reason": "ready"})
    with TestClient(app) as client:
        headers = sign_in(client)
        assert client.post("/api/v1/projects/alpha/model-connection-test",
                           headers=headers).json()["ready"] is True
        assert client.get("/api/v1/projects/alpha/config").json()["model_connection"]["ready"]
        client.delete(START, headers=headers)
        assert client.get("/api/v1/projects/alpha/config").json()["model_connection"] is None
