"""Project archive and restore contract tests."""

import json
from pathlib import Path

from adore.cli import EXIT_ERROR, main
from adore.profiles import ProfileError, ProfileStore
from adore.state import RunState, StateStore
from adore.web.app import create_app
from adore.web.commands import CommandWorker
from adore.web.store import WebStore
from fastapi.testclient import TestClient
import pytest

from tests.execution_records import execution_record


def _login(client):
    """Return the administrator's CSRF token."""
    return client.post("/api/v1/session", json={
        "username": "admin", "password": "admin"}).json()["csrf"]


def test_archive_retains_history_and_restore_reenables_operations(tmp_path):
    """Archived history remains readable and restore permits pickup."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    state = StateStore(profiles.default_store_root("alpha"))
    state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="done",
        execution=execution_record()))
    with TestClient(create_app(profiles.home)) as client:
        csrf = _login(client)
        headers = {"X-CSRF-Token": csrf}
        response = client.post("/api/v1/projects/alpha/archive", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["archived"] is True
        assert client.get("/api/v1/projects/alpha").json()["runs"] == 1
        assert client.get("/api/v1/projects/alpha/runs").status_code == 200
        blocked = client.post("/api/v1/projects/alpha/operations/start", headers=headers,
                              json={"ticket_iid": 43, "idempotency_key": "new-start"})
        assert blocked.status_code == 409
        response = client.post("/api/v1/projects/alpha/restore", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["archived"] is False
        queued = client.post("/api/v1/projects/alpha/operations/start", headers=headers,
                             json={"ticket_iid": 43, "idempotency_key": "new-start"})
        assert queued.status_code == 200


def test_archive_rejects_nonterminal_runs_and_queued_operations(tmp_path):
    """Archive never strands an active run or already queued work."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    state = StateStore(profiles.default_store_root("alpha"))
    state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="working",
        execution=execution_record()))
    with TestClient(create_app(profiles.home)) as client:
        csrf = _login(client)
        headers = {"X-CSRF-Token": csrf}
        assert client.post("/api/v1/projects/alpha/archive", headers=headers).status_code == 409
        state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="done",
            execution=execution_record()))
        web = WebStore(profiles.home / "web.db")
        admin = web.authenticate("admin", "admin")
        web.enqueue(admin["id"], "alpha", "start", "43", "queued")
        assert client.post("/api/v1/projects/alpha/archive", headers=headers).status_code == 409
        assert profiles.load("alpha").archived is False


def test_human_handoff_is_visible_and_preserves_web_ownership(tmp_path):
    """A pending transfer blocks writes; completed handoff is terminal history."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    state = StateStore(profiles.default_store_root("alpha"))
    state.save(RunState(run_id="run-1", ticket_iid=42,
                        lifecycle="handoff-pending", execution=execution_record()))
    with TestClient(create_app(profiles.home)) as client:
        headers = {"X-CSRF-Token": _login(client)}
        cancel = "/api/v1/projects/alpha/operations/cancel"
        body = {"run_id": "run-1", "idempotency_key": "pending-cancel", "confirmed": True}
        response = client.post(cancel, headers=headers, json=body)
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "run_already_finished"
        assert client.post("/api/v1/projects/alpha/archive",
                           headers=headers).status_code == 409
        state.save(RunState(run_id="run-1", ticket_iid=42,
                            lifecycle="handed-off", execution=execution_record()))
        page = client.get("/api/v1/projects/alpha/runs-page?lifecycle=handed-off")
        assert page.status_code == 200, page.text
        assert [row["run_id"] for row in page.json()["items"]] == ["run-1"]
        body["idempotency_key"] = "terminal-cancel"
        response = client.post(cancel, headers=headers, json=body)
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "run_already_finished"
        assert client.post("/api/v1/projects/alpha/archive",
                           headers=headers).status_code == 200


def test_archive_rejects_active_conductor_lock(tmp_path):
    """An idle-looking project with a running poll cannot archive."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    state = StateStore(profiles.default_store_root("alpha"))
    assert state.acquire_lock()
    try:
        with TestClient(create_app(profiles.home)) as client:
            csrf = _login(client)
            response = client.post("/api/v1/projects/alpha/archive",
                                   headers={"X-CSRF-Token": csrf})
            assert response.status_code == 409
    finally:
        state.release_lock()
    assert profiles.load("alpha").archived is False


def test_archive_requires_admin_csrf_and_rejects_corrupt_metadata(tmp_path):
    """Developer writes and malformed stored archive flags fail closed."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    web = WebStore(profiles.home / "web.db")
    developer = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(developer["id"], ["alpha"])
    with TestClient(create_app(profiles.home)) as client:
        csrf = _login(client)
        assert client.post("/api/v1/projects/alpha/archive").status_code == 403
        client.delete("/api/v1/session", headers={"X-CSRF-Token": csrf})
        dev_csrf = client.post("/api/v1/session", json={
            "username": "dev", "password": "longer-password"}).json()["csrf"]
        assert client.post("/api/v1/projects/alpha/archive", headers={
            "X-CSRF-Token": dev_csrf}).status_code == 403
    path = profiles.profile_dir("alpha") / "profile.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["archived"] = "false"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ProfileError):
        profiles.load("alpha")


def test_worker_rejects_queued_work_after_external_archive(tmp_path):
    """A stale queued command cannot execute after archive."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    web = WebStore(profiles.home / "web.db")
    admin = web.authenticate("admin", "admin")
    operation = web.enqueue(admin["id"], "alpha", "start", "42", "queued")
    profile = profiles.load("alpha")
    profile.archived = True
    profiles.save(profile)
    calls = []
    worker = CommandWorker(profiles, web, runner=lambda argv, env: calls.append(argv) or 0)
    assert worker.run_pending() == 1
    assert calls == []
    assert web.operation(operation["id"])["status"] == "failed"


def test_named_cli_profile_cannot_poll_while_archived(tmp_path, monkeypatch, capsys):
    """CLI pickup observes archive, including active-profile resolution."""
    profiles = ProfileStore(tmp_path / "home")
    profile = profiles.create("alpha")
    example = Path(__file__).resolve().parents[1] / "config.example.toml"
    profiles.config_path("alpha").write_bytes(example.read_bytes())
    profile.archived = True
    profiles.save(profile)
    profiles.set_active("alpha")
    monkeypatch.setenv("ADORE_HOME", str(profiles.home))
    assert main(["--profile", "alpha", "run", "--once"]) == EXIT_ERROR
    assert main(["run", "--once"]) == EXIT_ERROR
    assert "archived" in capsys.readouterr().out


@pytest.mark.parametrize("route,method,body", [
    ("archive", "post", None), ("identity", "put", {"display_name": "Alpha project"})])
@pytest.mark.parametrize("failure", [PermissionError(13, "denied"), ProfileError("rejected")])
def test_a_profile_that_cannot_be_saved_is_a_typed_failure(tmp_path, monkeypatch, route,
                                                           method, body, failure):
    """A locked or unwritable profile.json answers 503 with a remediation, not 500."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    with TestClient(create_app(profiles.home)) as client:
        headers = {"X-CSRF-Token": _login(client)}

        def refuse(self, profile):
            raise failure

        monkeypatch.setattr(ProfileStore, "save", refuse)
        response = getattr(client, method)(f"/api/v1/projects/alpha/{route}",
                                           headers=headers, json=body)
        assert response.status_code == 503, response.text
        detail = response.json()["detail"]
        assert detail["code"] == "project_save_failed"
        assert detail["issues"][0]["code"] == "identity_update_failed"
        assert "profile.json" in detail["message"]
        monkeypatch.undo()
        assert client.get("/api/v1/projects/alpha").json()["archived"] is False


def test_restoring_a_profile_that_cannot_be_saved_is_a_typed_failure(tmp_path, monkeypatch):
    """Restore reports the same typed failure and leaves the project archived."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    with TestClient(create_app(profiles.home)) as client:
        headers = {"X-CSRF-Token": _login(client)}
        assert client.post("/api/v1/projects/alpha/archive", headers=headers).status_code == 200

        def refuse(self, profile):
            raise PermissionError(13, "denied")

        monkeypatch.setattr(ProfileStore, "save", refuse)
        response = client.post("/api/v1/projects/alpha/restore", headers=headers)
        assert response.status_code == 503, response.text
        assert response.json()["detail"]["code"] == "project_save_failed"
        monkeypatch.undo()
        assert client.get("/api/v1/projects/alpha").json()["archived"] is True
