"""Web listener exposure boundary."""

from contextlib import closing, contextmanager
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import time
from types import SimpleNamespace

from adore.web import server
from adore.web.app import create_app
from adore.web.server import main
from adore.web.store import WebStoreError
from fastapi.testclient import TestClient
import httpx
import pytest

#: Not one of the addresses that plain HTTP may use, and still inside the machine.
OTHER_LOOPBACK = "127.0.0.2"
posix_only = pytest.mark.skipif(os.name == "nt", reason="Windows has no POSIX file modes")


def _network_address() -> str | None:
    """This host's own address on its default network, found without sending anything."""
    with closing(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
        except OSError:
            return None
        address = probe.getsockname()[0]
    return None if address.startswith(("127.", "0.")) else address


@pytest.fixture(scope="session")
def tls_files(tmp_path_factory):
    """Certificates and keys made for this run by the openssl program."""
    git = shutil.which("git")
    beside_git = Path(git).resolve().parents[1] / "usr/bin" if git else None
    openssl = shutil.which("openssl") or shutil.which("openssl", path=beside_git)
    if openssl is None:
        pytest.skip("the openssl program is needed to make a test certificate")
    folder = tmp_path_factory.mktemp("tls")

    def run(*arguments: str) -> None:
        subprocess.run([openssl, *arguments], check=True, capture_output=True,
                       stdin=subprocess.DEVNULL, timeout=60)

    def pair(name: str, *algorithm: str) -> None:
        run("req", "-x509", "-nodes", "-newkey", *algorithm, "-days", "2",
            "-subj", "/CN=adore-test", "-addext",
            f"subjectAltName=IP:{OTHER_LOOPBACK},IP:{_network_address() or OTHER_LOOPBACK}",
            "-keyout", str(folder / f"{name}.key"), "-out", str(folder / f"{name}.crt"))

    curve = ("ec", "-pkeyopt", "ec_paramgen_curve:P-256")
    pair("server", *curve)
    pair("other", *curve)
    pair("rsa", "rsa:2048")
    run("pkey", "-in", str(folder / "server.key"), "-aes256", "-passout", "pass:test",
        "-out", str(folder / "encrypted.key"))
    run("ec", "-in", str(folder / "server.key"), "-aes256", "-passout", "pass:test",
        "-out", str(folder / "encrypted-old.key"))
    (folder / "text.pem").write_text("not a certificate\n", encoding="utf-8")
    for item in folder.iterdir():
        item.chmod(0o600)
    return folder


@pytest.fixture
def tls(tls_files, tmp_path):
    """A private copy of the server's certificate and key, with the start options for it."""
    cert, key = tmp_path / "server.crt", tmp_path / "server.key"
    shutil.copy(tls_files / "server.crt", cert)
    shutil.copy(tls_files / "server.key", key)
    key.chmod(0o600)
    return SimpleNamespace(cert=cert, key=key, options=[
        "--home", str(tmp_path / "home"), "--host", OTHER_LOOPBACK, "--port", "0",
        "--tls-cert", str(cert), "--tls-key", str(key)])


@pytest.fixture
def started(monkeypatch):
    """The arguments of each start that got as far as Uvicorn."""
    calls = []
    monkeypatch.setattr("adore.web.server.uvicorn.run", lambda app, **kwargs: calls.append(kwargs))
    return calls


def _key_lines(folder: Path) -> list[str]:
    return [line for path in folder.glob("*.key")
            for line in path.read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("-----")]


def _refusal(capsys, options: list[str], keys: Path | None = None) -> str:
    """The one error line of a start that must be refused with exit code 2."""
    with pytest.raises(SystemExit) as exit_info:
        main(options)
    output = capsys.readouterr()
    assert exit_info.value.code == 2
    assert output.out == ""
    lines = output.err.splitlines()
    assert len(lines) == 1 and lines[0].startswith("adore-web: error: ")
    if keys is not None:
        assert not [line for line in _key_lines(keys) if line in output.err]
    return lines[0]


@contextmanager
def _running(options: list[str], log: Path):
    """Run the real command and yield its address; `log` holds its whole output."""
    with log.open("wb") as output:
        process = subprocess.Popen(
            [sys.executable, "-m", "adore.web.server", *options], stdin=subprocess.DEVNULL,
            stdout=output, stderr=subprocess.STDOUT, cwd=Path(__file__).parents[1])
        try:
            deadline = time.monotonic() + 60
            while not (found := re.search(
                    r"running on (https?://\S+)", log.read_text(encoding="utf-8"))):
                assert process.poll() is None and time.monotonic() < deadline, log.read_text()
                time.sleep(0.05)
            yield found[1]
        finally:
            process.terminate()
            process.wait(timeout=30)


def _https_client(address: str, cert: Path, source: str) -> httpx.Client:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cert)
    return httpx.Client(base_url=address, trust_env=False,
                        transport=httpx.HTTPTransport(verify=context, local_address=source))


def test_loopback_listener_starts(tmp_path, monkeypatch):
    """The supported local listener delegates to Uvicorn."""
    calls = []
    monkeypatch.setattr("adore.web.server.uvicorn.run", lambda app, **kwargs: calls.append(kwargs))
    assert main(["--home", str(tmp_path), "--host", "127.0.0.1", "--port", "0"]) == 0
    assert calls == [{"host": "127.0.0.1", "port": 0,
                      "proxy_headers": True,
                      "forwarded_allow_ips": "127.0.0.1,::1"}]


def test_tls_login_cookie_and_untrusted_forwarded_header(tmp_path):
    """HTTPS gets a Secure cookie; a raw forwarding header is ignored."""
    app = create_app(tmp_path)
    with TestClient(app, base_url="https://adore.internal") as client:
        response = client.post("/api/v1/session", json={
            "username": "admin", "password": "admin"})
        assert response.status_code == 200
        cookie = response.headers["set-cookie"].lower()
        assert "secure" in cookie and "httponly" in cookie and "samesite" in cookie
    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.post("/api/v1/session", json={
            "username": "admin", "password": "admin"},
            headers={"X-Forwarded-Proto": "https"})
        assert response.status_code == 200
        assert "secure" not in response.headers["set-cookie"].lower()


def test_non_loopback_plain_listener_is_rejected(capsys):
    """The CLI refuses a network-facing HTTP bind."""
    with pytest.raises(SystemExit) as exit_info:
        main(["--host", "0.0.0.0"])
    assert exit_info.value.code == 2
    assert "TLS reverse proxy" in capsys.readouterr().err


def test_https_serves_and_ignores_forged_forwarding_headers(tls, tmp_path):
    """Direct HTTPS signs in with a Secure cookie; no header changes scheme or client."""
    log = tmp_path / "server.log"
    with _running(tls.options, log) as address:
        assert address.startswith(f"https://{OTHER_LOOPBACK}:")
        # From 127.0.0.1, the address whose headers count behind a proxy.
        with _https_client(address, tls.cert, "127.0.0.1") as client:
            assert client.get("/api/v1/health").json() == {"status": "alive"}
            signed_in = client.post(
                "/api/v1/session", json={"username": "admin", "password": "admin"},
                headers={"X-Forwarded-Proto": "http", "X-Forwarded-For": "203.0.113.1"})
            assert signed_in.status_code == 200
            assert "secure" in signed_in.headers["set-cookie"].lower()
            answers = [client.post(
                "/api/v1/session", json={"username": "nobody", "password": "wrong-password"},
                headers={"X-Forwarded-For": f"203.0.113.{number}"}).status_code
                for number in range(1, 8)]
            assert answers[0] == 401 and answers[-1] == 429
        with pytest.raises(httpx.HTTPError):
            httpx.get(address.replace("https:", "http:") + "/api/v1/health", trust_env=False)
    output = log.read_text(encoding="utf-8")
    assert "Traceback" not in output and "203.0.113." not in output
    assert not [line for line in _key_lines(tls.key.parent) if line in output]


@pytest.mark.skipif(os.name == "nt", reason="a network listener asks the Windows firewall")
def test_https_serves_on_a_network_address(tls, tmp_path):
    """A browser on the network reaches ADORE without a proxy."""
    host = _network_address()
    if host is None:
        pytest.skip("this host has no network address")
    options = [host if item == OTHER_LOOPBACK else item for item in tls.options]
    with (_running(options, tmp_path / "server.log") as address,
          _https_client(address, tls.cert, host) as client):
        response = client.post("/api/v1/session",
                               json={"username": "admin", "password": "admin"})
    assert response.status_code == 200
    assert "secure" in response.headers["set-cookie"].lower()


def test_https_start_trusts_no_proxy_and_warns_only_on_windows(tls, started, capsys):
    """Uvicorn gets the checked context; Windows says what ADORE does not check."""
    assert main(tls.options) == 0
    (call,) = started
    context = call.pop("ssl_context_factory")(None, None)
    assert context.minimum_version == ssl.TLSVersion.TLSv1_2
    assert call == {"host": OTHER_LOOPBACK, "port": 0, "proxy_headers": False,
                    "timeout_graceful_shutdown": 30}
    warnings = capsys.readouterr().err.splitlines()
    if os.name == "nt":
        assert len(warnings) == 1 and "warning" in warnings[0] and str(tls.key) in warnings[0]
    else:
        assert warnings == []


@pytest.mark.parametrize("host", ["127.0.0.1", "0.0.0.0"])
@pytest.mark.parametrize("option", ["--tls-cert", "--tls-key"])
def test_one_tls_option_alone_is_refused(tls, started, capsys, host, option):
    """Half a TLS setup never starts, neither as HTTPS nor as HTTP."""
    line = _refusal(capsys, ["--host", host, option, str(tls.cert)])
    assert "--tls-cert" in line and "--tls-key" in line
    assert started == []


@pytest.mark.parametrize(("cert", "key", "reason"), [
    ("missing.crt", "server.key", "cannot read the TLS certificate"),
    ("server.crt", "missing.key", "cannot read the TLS key"),
    ("text.pem", "server.key", "has no usable certificate"),
    ("server.key", "server.key", "has no usable certificate"),
    ("server.crt", "text.pem", "has no usable private key"),
    ("server.crt", "server.crt", "has no usable private key"),
    ("server.crt", "other.key", "does not belong to the certificate"),
    ("server.crt", "rsa.key", "does not belong to the certificate"),
    ("server.crt", "encrypted.key", "is encrypted"),
    ("server.crt", "encrypted-old.key", "is encrypted"),
])
def test_unusable_certificate_or_key_is_refused(
        tls_files, tmp_path, started, capsys, cert, key, reason):
    """Each cause has its own line, which names the file and shows nothing of the key."""
    line = _refusal(capsys, [
        "--home", str(tmp_path), "--host", "0.0.0.0", "--port", "0",
        "--tls-cert", str(tls_files / cert), "--tls-key", str(tls_files / key)], tls_files)
    assert reason in line
    assert str(tls_files / (cert if "certificate" in reason.split("belong")[0] else key)) in line
    assert started == []


def test_a_folder_is_no_key_file(tls, tmp_path, started, capsys):
    """Only a regular file is read."""
    line = _refusal(capsys, [*tls.options, "--tls-key", str(tmp_path)])
    assert "TLS key" in line and str(tmp_path) in line
    assert started == []


@posix_only
@pytest.mark.parametrize("linked", [False, True])
@pytest.mark.parametrize("mode", [0o640, 0o604, 0o620, 0o644])
def test_key_open_to_other_accounts_is_refused(tls, started, capsys, mode, linked):
    """The mode of the file itself counts, also behind a symbolic link."""
    tls.key.chmod(mode)
    path = tls.key
    if linked:
        path = tls.key.with_name("link.key")
        path.symlink_to(tls.key)
    line = _refusal(capsys, [*tls.options, "--tls-key", str(path)], tls.key.parent)
    assert str(path) in line and f"{mode:04o}" in line and "0600" in line
    assert started == []


@posix_only
def test_key_of_another_account_is_refused(tls, started, capsys, monkeypatch):
    """A private mode does not help when the owner is somebody else."""
    monkeypatch.setattr(os, "geteuid", lambda: tls.key.stat().st_uid + 1)
    line = _refusal(capsys, tls.options, tls.key.parent)
    assert "another account" in line and str(tls.key) in line and "0600" in line
    assert started == []


@posix_only
@pytest.mark.parametrize("mode", [0o600, 0o400])
def test_private_key_behind_a_link_is_accepted(tls, started, mode):
    """Certificate tools keep a link to the current key."""
    tls.key.chmod(mode)
    link = tls.key.with_name("link.key")
    link.symlink_to(tls.key)
    assert main([*tls.options, "--tls-key", str(link)]) == 0
    assert len(started) == 1


@posix_only
def test_the_checked_key_is_the_loaded_key(tls, tls_files, started, monkeypatch):
    """A key that is exchanged after the check is not picked up."""
    check = server._check_private

    def check_then_exchange(path, info):
        check(path, info)
        path.unlink()
        shutil.copy(tls_files / "other.key", path)

    monkeypatch.setattr(server, "_check_private", check_then_exchange)
    assert main(tls.options) == 0
    assert len(started) == 1


@posix_only
def test_a_pipe_as_key_does_not_block_the_start(tls, started, capsys):
    """A named pipe without a writer is refused at once."""
    pipe = tls.key.with_name("pipe.key")
    os.mkfifo(pipe, 0o600)
    assert "not a regular file" in _refusal(capsys, [*tls.options, "--tls-key", str(pipe)])
    assert started == []


@pytest.mark.parametrize("secure", [False, True])
def test_address_in_use_is_refused(tls, tmp_path, started, capsys, secure):
    """The second server on one address says so before it opens the ADORE home."""
    home = tmp_path / "unopened"
    with closing(socket.create_server(("127.0.0.1", 0))) as other:
        port = other.getsockname()[1]
        options = ["--home", str(home), "--host", "127.0.0.1", "--port", str(port)]
        if secure:
            options += ["--tls-cert", str(tls.cert), "--tls-key", str(tls.key)]
        line = _refusal(capsys, options)
    assert f"127.0.0.1 port {port}" in line and "already in use" in line
    assert started == [] and not home.exists()


@pytest.mark.parametrize(("host", "reason"), [
    ("192.0.2.1", "this host does not have the address"),
    ("x" * 70, "the name cannot be resolved"),
    ("", "--host is empty"),
])
def test_unusable_address_is_refused(tls, started, capsys, host, reason):
    """An address that this host cannot serve is named."""
    line = _refusal(capsys, [*tls.options, "--host", host])
    assert reason in line and host in line
    assert started == []


def test_localhost_on_the_network_is_refused_without_tls(started, capsys, monkeypatch):
    """A hosts file that gives localhost a network address does not expose plain HTTP."""
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_args, **_options: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 0)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.1", 0))])
    assert "plain HTTP" in _refusal(capsys, ["--host", "localhost", "--port", "0"])
    assert started == []


def test_a_line_break_in_an_option_keeps_one_line(started, capsys):
    """An option value cannot add a line to the service log."""
    assert "second" in _refusal(capsys, ["--host", "first\nsecond"])
    assert started == []


@pytest.mark.parametrize("port", ["-1", "65536", "https"])
def test_unusable_port_is_refused(started, capsys, port):
    """The port is checked before anything is opened."""
    assert "--port" in _refusal(capsys, ["--port", port])
    assert started == []


def test_unsupported_home_is_one_line(tmp_path, started, capsys):
    """A store that this build refuses gives its own message, not a traceback."""
    with closing(sqlite3.connect(tmp_path / "web.db")) as connection:
        connection.execute("PRAGMA user_version=99")
    line = _refusal(capsys, ["--home", str(tmp_path), "--port", "0"])
    assert "schema 99 is not supported by this build" in line
    assert started == []


def test_unusable_home_folder_is_one_line(tmp_path, started, capsys):
    """A home that cannot be created is named without a traceback."""
    (tmp_path / "file").touch()
    line = _refusal(capsys, ["--home", str(tmp_path / "file"), "--port", "0"])
    assert "cannot open the ADORE home" in line
    assert started == []


def test_api_health_and_worker_readiness_are_distinct(tmp_path):
    """Live HTTP alone does not claim the control worker is ready."""
    app = create_app(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/v1/health").json() == {"status": "alive"}
        missing = client.get("/api/v1/ready")
        assert missing.status_code == 503
        assert missing.json()["detail"]["code"] == "worker_unavailable"
        web = app.state.web_store
        owner = web.register_worker("supervisor")
        web.register_worker("configuration")
        web.touch_worker(owner)
        ready = client.get("/api/v1/ready").json()
        assert (ready["status"], ready["worker"], ready["activity"]) == ("ready", "ready", "idle")
        assert ready["components"]["supervisor"]["heartbeat"] == "recent"
        assert ready["components"]["configuration"]["heartbeat"] == "recent"
        web.set_worker_activity(owner, "busy")
        assert client.get("/api/v1/ready").json()["activity"] == "busy"
        web.clear_worker(owner)
        assert client.get("/api/v1/ready").status_code == 503
        replacement = web.register_worker("supervisor")
        assert replacement.generation > owner.generation
        with pytest.raises(WebStoreError):
            web.set_worker_activity(owner, "busy")
        assert client.get("/api/v1/ready").json()["activity"] == "idle"
        web.clear_worker(replacement)
        assert client.get("/api/v1/ready").status_code == 503


def test_corrupt_or_stale_worker_heartbeat_fails_readiness(tmp_path):
    """Persisted clock corruption and a stopped worker fail closed."""
    app = create_app(tmp_path)
    web = app.state.web_store
    owner = web.register_worker("supervisor")
    web.touch_worker(owner)
    with closing(sqlite3.connect(web.path)) as connection, connection:
        connection.execute("UPDATE worker_owners SET updated_at=?", (
            "2020-01-01T00:00:00+00:00",))
    with TestClient(app) as client:
        assert client.get("/api/v1/ready").status_code == 503
        with closing(sqlite3.connect(web.path)) as connection, connection:
            connection.execute("UPDATE worker_owners SET updated_at=?", (
                "not-a-timestamp",))
        response = client.get("/api/v1/ready")
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "web_store_corrupt"


def test_about_includes_bundled_third_party_notices(tmp_path):
    """About exposes release/license text and bundled dependency notices."""
    with TestClient(create_app(tmp_path)) as client:
        response = client.get("/api/v1/about")
        assert response.status_code == 200
        value = response.json()
        assert value["version"]
        assert "PolyForm Noncommercial License" in value["license_text"]
        assert "React" in value["third_party_notices"]
        assert "FastAPI" in value["third_party_notices"]
