"""The running build in About: what it names and who may see it."""

import json
import logging
import os
from pathlib import Path
import sys

import adore
from adore.web.app import create_app
from adore.web.store import WebStore
from fastapi.testclient import TestClient
import pytest

COMMIT = "bd10d444256aadc7cdcd59003041ed6e012e80af"
UNREADABLE = {"kind": "unreadable", "commit": None, "dirty": None}


@pytest.fixture
def package(tmp_path, monkeypatch) -> Path:
    """Run ADORE as if from a package folder, with the marker of its interpreter."""
    bundle = tmp_path / "releases" / "adore-package"
    (bundle / "python").mkdir(parents=True)
    monkeypatch.setattr(sys, "prefix", str(bundle / "python"))
    monkeypatch.setattr(sys, "_adore_offline_delivery", True, raising=False)
    return bundle


def write_manifest(bundle: Path, **changes) -> None:
    """Write the manifest of a clean build with the given changes."""
    manifest = {"schema": 1, "version": adore.__version__, "commit": COMMIT, "dirty": False,
                "files": {"payload.txt": "0" * 64}, **changes}
    (bundle / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def signed_in_build(home: Path) -> dict:
    """Return the build that a signed-in user gets from About."""
    with TestClient(create_app(home)) as client:
        sign_in(client)
        response = client.get("/api/v1/about")
    assert response.status_code == 200
    return response.json()["build"]


def sign_in(client: TestClient, name: str = "admin", password: str = "admin") -> None:
    """Open a session for an account."""
    assert client.post("/api/v1/session",
                       json={"username": name, "password": password}).status_code == 200

# PUBLIC API / TESTS

@pytest.mark.parametrize("offline", [True, False])
@pytest.mark.parametrize("dirty", [False, True])
def test_about_names_the_commit_of_its_own_package(tmp_path, monkeypatch, package, dirty, offline):
    """Offline and online packages show their full commit and the dirty mark."""
    monkeypatch.setattr(sys, "_adore_offline_delivery", offline)
    write_manifest(package, dirty=dirty)
    assert signed_in_build(tmp_path / "home") == {
        "kind": "package", "commit": COMMIT, "dirty": dirty}


def test_about_keeps_the_build_that_was_started(tmp_path, package):
    """An update that replaces the files does not rename the running process."""
    write_manifest(package)
    with TestClient(create_app(tmp_path / "home")) as client:
        sign_in(client)
        write_manifest(package, commit="0" * 40)
        assert client.get("/api/v1/about").json()["build"]["commit"] == COMMIT


def test_source_checkout_and_plain_installation_have_no_commit(tmp_path, monkeypatch):
    """Without a package the answer says how ADORE runs; a stray manifest is not used."""
    monkeypatch.delattr(sys, "_adore_offline_delivery", raising=False)
    assert signed_in_build(tmp_path / "one") == {"kind": "checkout", "commit": None, "dirty": None}
    environment = tmp_path / "environment"
    (environment / "lib/adore").mkdir(parents=True)
    monkeypatch.setattr(sys, "prefix", str(environment / "lib"))
    monkeypatch.setattr("adore.build_info._PACKAGE", environment / "lib/adore")
    write_manifest(environment)
    assert signed_in_build(tmp_path / "two") == {
        "kind": "installation", "commit": None, "dirty": None}


@pytest.mark.parametrize("defect", [
    b"", b"{truncated", b"\xff\xfe", b"[]", b"null", pytest.param(b"[" * 200_000, id="deep"),
    {"schema": True}, {"schema": 2}, {"version": "0.0.1"}, {"version": None},
    {"commit": None}, {"commit": ""}, {"commit": 7}, {"commit": COMMIT[:8]},
    {"commit": COMMIT.upper()}, {"commit": COMMIT + "\n"}, {"commit": "g" * 40},
    {"dirty": None}, {"dirty": 0}, {"dirty": "false"}, "missing", "folder", "large"])
def test_a_bad_manifest_never_stops_adore(tmp_path, package, caplog, defect):
    """Each defect gives the unreadable build, a working About and one warning."""
    path = package / "manifest.json"
    if isinstance(defect, bytes):
        path.write_bytes(defect)
    elif isinstance(defect, dict):
        write_manifest(package, **defect)
    elif defect == "folder":
        path.mkdir()
    elif defect == "large":
        write_manifest(package)
        with path.open("ab") as stream:
            stream.write(b" " * (16 * 1024 * 1024))
    with caplog.at_level(logging.WARNING, logger="adore.web"):
        assert signed_in_build(tmp_path / "home") == UNREADABLE
    assert [record.message for record in caplog.records
            if "manifest" in record.message] == ["the package manifest cannot be read; "
                                                 "About shows no commit"]


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need extra rights on Windows")
def test_a_linked_manifest_is_not_read(tmp_path, package):
    """A link cannot lend this package the commit of another one."""
    write_manifest(package)
    (package / "manifest.json").rename(package / "other.json")
    (package / "manifest.json").symlink_to(package / "other.json")
    assert signed_in_build(tmp_path / "home") == UNREADABLE


def test_only_a_signed_in_account_sees_the_commit(tmp_path, package):
    """No answer without sign-in has the commit; the health answer stays as it was."""
    write_manifest(package)
    home = tmp_path / "home"
    with TestClient(create_app(home)) as client:
        assert client.get("/api/v1/health").content == b'{"status":"alive"}'
        about = client.get("/api/v1/about")
        assert set(about.json()) == {"name", "version", "release_notes", "license",
                                     "license_text", "third_party_notices"}
        refused = client.post("/api/v1/session", json={"username": "admin", "password": "wrong"})
        invalid = client.get("/api/v1/about", headers={"Cookie": "adore_session=invalid"})
        assert invalid.status_code == 200 and "build" not in invalid.json()
        answers = [about, refused, invalid, *(client.get(path) for path in (
            "/", "/api/v1/health", "/api/v1/ready", "/api/v1/me", "/api/v1/unknown",
            "/openapi.json", "/manifest.json", "/unknown"))]
        for answer in answers:
            assert COMMIT[:7] not in answer.text + str(answer.headers), answer.url


def test_an_outstanding_password_change_hides_the_commit(tmp_path, package):
    """An account that must change its password first is not admitted to the build."""
    write_manifest(package)
    home = tmp_path / "home"
    with TestClient(create_app(home)) as client:
        store = WebStore(home / "web.db")
        user = store.create_user("dev", "Initial-123", "developer")
        store.reset_password(user["id"], "Recovery-123")
        sign_in(client, "dev", "Recovery-123")
        assert client.get("/api/v1/me").json()["user"]["password_change_required"] is True
        assert "build" not in client.get("/api/v1/about").json()
