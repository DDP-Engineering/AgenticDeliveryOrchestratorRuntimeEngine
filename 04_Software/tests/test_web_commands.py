"""Durable web operation execution tests."""

from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from threading import Event, Thread
import time

from adore.config import PollingConfig, default_config, load_config, validate_config
from adore.polling import PollCadence
from adore.preparation import resolve_plan
from adore.profiles import ProfileStore
from adore.state import RunState, StateStore
from adore.util import in_quiet_hours
from adore.web.app import create_app
from adore.web.commands import CommandOutcome, CommandWorker, _run
from adore.web.ownership import WorkerOwner
from adore.web.store import WebStore, WebStoreError
from fastapi.testclient import TestClient
import pytest

from tests.execution_records import execution_record


def admit_start(profiles, web, env, run_id="run-42"):
    """Persist the fake engine's admission before acknowledging its exact claim."""
    context = json.loads(env["ADORE_WORKER_CONTEXT"])
    owner = WorkerOwner(context["owner_id"], context["owner_generation"], context["role"],
                        context["project_id"], context["run_id"])
    state = StateStore(profiles.default_store_root("alpha"))
    operation = web.operation(context["operation_id"])
    execution = {"plan": resolve_plan(default_config()),
                 "resource": {}, "status": "not-required", "attempts": 0,
                 "steps": [], "history": [], "reprepare": False}
    state.save(RunState(run_id, 42, lifecycle="working", execution=execution,
                        workflow=operation["workflow"] or "aegis",
                        stage="build" if operation["workflow"] == "direct" else "frame"))
    state.save_ticket(run_id, {"iid": 42})
    state.journal(run_id, "picked", ticket=42)
    run_owner = web.register_worker("run", project_id=owner.project_id, run_id=run_id)
    web.acknowledge_start(context["operation_id"], owner=owner,
                          generation=context["generation"], run_id=run_id, run_owner=run_owner)



def _supervisor_ready(web) -> bool:
    """A recent ready supervisor heartbeat, as `/api/v1/ready` reads it."""
    return any(row["ready"] for row in web.worker_heartbeats(role="supervisor"))


def _supervisor_activity(web) -> str:
    """The recorded activity of the ready supervisors."""
    rows = [row for row in web.worker_heartbeats(role="supervisor") if row["ready"]]
    return "busy" if any(row["activity"] == "busy" for row in rows) else "idle"

def test_authorized_start_uses_explicit_ticket_and_deduplicates(tmp_path):
    """One authorized command executes once with a fixed CLI argv."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    web = WebStore(profiles.home / "web.db")
    user = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(user["id"], ["alpha"])
    first = web.enqueue(user["id"], "alpha", "start", "42", "one-request", workflow="direct")
    again = web.enqueue(user["id"], "alpha", "start", "42", "one-request", workflow="direct")
    calls = []
    def runner(argv, env):
        """Admit one job with fixed argv and durably recorded evidence."""
        calls.append(argv)
        admit_start(profiles, web, env)
        return 0

    for invalid in ("auto", "unknown", 4, {}, []):
        with pytest.raises(WebStoreError, match="workflow"):
            web.enqueue(user["id"], "alpha", "start", "42", "bad-workflow", workflow=invalid)
    web = WebStore(web.path)  # Simulate consumer restart before durable dispatch.
    worker = CommandWorker(profiles, web, runner=runner)
    assert first["id"] == again["id"]
    assert worker.run_pending() == 1
    assert worker.run_pending() == 0
    assert calls[0][-6:] == ["run", "--once", "--ticket", "42", "--workflow", "direct"]
    with pytest.raises(WebStoreError, match="idempotency"):
        web.enqueue(user["id"], "alpha", "start", "42", "one-request", workflow="aegis")
    assert web.operation(first["id"])["status"] == "succeeded"


    with sqlite3.connect(web.path) as connection:
        connection.execute("PRAGMA ignore_check_constraints=ON")
        connection.execute("UPDATE operations SET workflow='auto' WHERE id=?", (first["id"],))
    with pytest.raises(WebStoreError, match="workflow is corrupt"):
        web.operation(first["id"])


def test_worker_heartbeats_while_idle_and_clears_on_graceful_stop(tmp_path):
    """Readiness follows the single worker lifecycle."""
    profiles = ProfileStore(tmp_path / "home")
    web = WebStore(profiles.home / "web.db")
    stop = Event()
    worker = CommandWorker(profiles, web, runner=lambda _argv, _env: 0)
    thread = Thread(target=lambda: worker.run_forever(
        interval=0.02, heartbeat_interval=0.02, stop=stop))
    thread.start()
    try:
        for _ in range(100):
            if _supervisor_ready(web):
                break
            time.sleep(0.02)
        assert _supervisor_ready(web)
        assert _supervisor_activity(web) == "idle"
    finally:
        stop.set()
        thread.join(timeout=3)
    assert not thread.is_alive()
    assert not _supervisor_ready(web)


def test_worker_heartbeats_during_blocking_engine_command(tmp_path, monkeypatch):
    """A long project operation does not make a live worker look stale."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    web = WebStore(profiles.home / "web.db")
    admin = web.authenticate("admin", "admin")
    web.enqueue(admin["id"], "alpha", "start", "42", "one-request")
    entered = Event()
    release = Event()
    stop = Event()
    heartbeat_seen = Event()
    original_touch = web.touch_worker

    def touch(owner):
        """Observe a committed heartbeat after the engine enters its bounded wait."""
        original_touch(owner)
        if entered.is_set():
            heartbeat_seen.set()

    monkeypatch.setattr(web, "touch_worker", touch)

    def runner(_argv, _env):
        """Hold the fake engine command until readiness is inspected."""
        entered.set()
        assert release.wait(timeout=15)
        return 0

    worker = CommandWorker(profiles, web, runner=runner)
    thread = Thread(target=lambda: worker.run_forever(
        interval=0.05, heartbeat_interval=0.1, stop=stop))
    thread.start()
    try:
        assert entered.wait(timeout=10)
        assert heartbeat_seen.wait(timeout=10)
        assert _supervisor_ready(web)
        assert _supervisor_activity(web) == "busy"
    finally:
        stop.set()
        release.set()
        thread.join(timeout=10)
    assert not thread.is_alive()
    assert not _supervisor_ready(web)


def test_revoked_membership_fails_closed_before_execution(tmp_path):
    """Queued work cannot execute after project access is revoked."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    web = WebStore(profiles.home / "web.db")
    user = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(user["id"], ["alpha"])
    queued = web.enqueue(user["id"], "alpha", "start", "42", "one-request")
    web.set_memberships(user["id"], [])
    calls = []
    worker = CommandWorker(profiles, web, runner=lambda argv, env: calls.append(argv) or 0)
    assert worker.run_pending() == 1
    assert calls == []
    assert web.operation(queued["id"])["status"] == "failed"


def test_queued_cancel_cannot_reclaim_human_handoff(tmp_path):
    """A stale queued cancel never invokes the engine after ownership transfer."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    state = StateStore(profiles.default_store_root("alpha"))
    state.save(RunState("run-1", 1, lifecycle="handed-off", execution=execution_record()))
    web = WebStore(profiles.home / "web.db")
    admin = web.authenticate("admin", "admin")
    queued = web.enqueue(admin["id"], "alpha", "cancel", "run-1", "stale")
    calls = []
    worker = CommandWorker(profiles, web,
                           runner=lambda argv, env: calls.append(argv) or 0)
    assert worker.run_pending() == 1
    assert calls == []
    assert web.operation(queued["id"])["status"] == "failed"


def test_replaced_profile_rejects_queued_developer_command(tmp_path):
    """Reused project labels cannot execute old developer commands."""
    profiles = ProfileStore(tmp_path / "home")
    first = profiles.create("alpha")
    first.created_at = "2026-01-01T00:00:00+00:00"
    profiles.save(first)
    web = WebStore(profiles.home / "web.db")
    user = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(user["id"], ["alpha"])
    queued = web.enqueue(user["id"], "alpha", "start", "42", "one-request")
    profiles.delete("alpha")  # a different project reuses the name
    replacement = profiles.create("alpha")
    replacement.created_at = "2026-02-01T00:00:00+00:00"
    profiles.save(replacement)
    calls = []
    worker = CommandWorker(profiles, web, runner=lambda argv, env: calls.append(argv) or 0)
    assert worker.run_pending() == 1
    assert calls == []
    assert web.operation(queued["id"])["status"] == "failed"


def test_queued_command_follows_project_id_across_rename(tmp_path):
    """A pending command targets the original project after relabel."""
    profiles = ProfileStore(tmp_path / "home")
    original = profiles.create("alpha")
    web = WebStore(profiles.home / "web.db")
    user = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(user["id"], ["alpha"])
    queued = web.enqueue(user["id"], "alpha", "start", "42", "rename-test")
    profiles.rename("alpha", "renamed")
    profiles.create("alpha")
    calls = []
    worker = CommandWorker(profiles, web, runner=lambda argv, env: calls.append(argv) or 0)
    assert worker.run_pending() == 1
    assert calls and calls[0][calls[0].index("--profile") + 1] == "renamed"
    operation = web.operation(queued["id"])
    assert operation["project_id"] == original.project_id
    assert operation["project"] == "renamed"


def test_admin_command_does_not_follow_recycled_name(tmp_path):
    """Administrator authority cannot retarget a queued old identity."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    web = WebStore(profiles.home / "web.db")
    admin = web.authenticate("admin", "admin")
    queued = web.enqueue(admin["id"], "alpha", "start", "42", "replace-test")
    profiles.delete("alpha")  # a different project reuses the name
    profiles.create("alpha")
    calls = []
    worker = CommandWorker(profiles, web, runner=lambda argv, env: calls.append(argv) or 0)
    assert worker.run_pending() == 1
    assert calls == []
    assert web.operation(queued["id"])["status"] == "failed"


def test_pause_is_admin_only_in_api_and_worker(tmp_path):
    """Project pickup control stays with the platform administrator."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    app = create_app(profiles.home)
    web = app.state.web_store
    developer = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(developer["id"], ["alpha"])
    with TestClient(app) as client:
        login = client.post(
            "/api/v1/session", json={"username": "dev", "password": "longer-password"}
        )
        response = client.post(
            "/api/v1/projects/alpha/operations/pause",
            json={"idempotency_key": "developer-pause"},
            headers={"X-CSRF-Token": login.json()["csrf"]},
        )
        assert response.status_code == 403
        client.delete(
            "/api/v1/session", headers={"X-CSRF-Token": login.json()["csrf"]}
        )
        login = client.post(
            "/api/v1/session", json={"username": "admin", "password": "admin"}
        )
        response = client.post(
            "/api/v1/projects/alpha/operations/pause",
            json={"idempotency_key": "admin-pause"},
            headers={"X-CSRF-Token": login.json()["csrf"]},
        )
        assert response.status_code == 200
    calls = []
    worker = CommandWorker(profiles, web, runner=lambda argv, env: calls.append(argv) or 0)
    assert worker.run_pending() == 1
    assert calls[0][-1] == "pause"


def test_cancel_rechecks_lifecycle_before_worker_execution(tmp_path):
    """A delayed cancel cannot rewrite a run that already completed."""
    profiles = ProfileStore(tmp_path / "home")
    profile = profiles.create("alpha")
    state = StateStore(profile.store_root or profiles.default_store_root("alpha"))
    state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="working",
        execution=execution_record()))
    web = WebStore(profiles.home / "web.db")
    user = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(user["id"], ["alpha"])
    queued = web.enqueue(user["id"], "alpha", "cancel", "run-1", "cancel-one")
    calls = []
    worker = CommandWorker(profiles, web, runner=lambda argv, env: calls.append(argv) or 0)
    assert worker.run_pending() == 1
    assert calls[0][-2:] == ["cancel", "run-1"]

    state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="done",
        execution=execution_record()))
    delayed = web.enqueue(user["id"], "alpha", "cancel", "run-1", "cancel-two")
    assert worker.run_pending() == 1
    assert len(calls) == 1
    assert web.operation(delayed["id"])["status"] == "failed"
    assert state.load("run-1").lifecycle == "done"
    assert web.operation(queued["id"])["status"] == "uncertain"


def test_cancel_submission_rejects_finished_run(tmp_path):
    """A user cannot queue cancellation of terminal evidence."""
    profiles = ProfileStore(tmp_path / "home")
    profile = profiles.create("alpha")
    state = StateStore(profile.store_root or profiles.default_store_root("alpha"))
    state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="done",
        execution=execution_record()))
    app = create_app(profiles.home)
    with TestClient(app) as client:
        csrf = client.post("/api/v1/session", json={
            "username": "admin", "password": "admin"}).json()["csrf"]
        response = client.post("/api/v1/projects/alpha/operations/cancel", json={
            "run_id": "run-1", "confirmed": True, "idempotency_key": "cancel-finished",
        }, headers={"X-CSRF-Token": csrf})
        assert response.status_code == 409
        assert state.load("run-1").lifecycle == "done"


def test_cancel_submission_waits_for_worker_authorization(tmp_path):
    """API enqueue alone cannot preempt a gate before grant recheck."""
    profiles = ProfileStore(tmp_path / "home")
    profile = profiles.create("alpha")
    state = StateStore(profile.store_root or profiles.default_store_root("alpha"))
    state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="working",
        execution=execution_record()))
    app = create_app(profiles.home)
    with TestClient(app) as client:
        csrf = client.post("/api/v1/session", json={
            "username": "admin", "password": "admin"}).json()["csrf"]
        response = client.post("/api/v1/projects/alpha/operations/cancel", json={
            "run_id": "run-1", "confirmed": True, "idempotency_key": "cancel-active",
        }, headers={"X-CSRF-Token": csrf})
        assert response.status_code == 200
        assert not state.cancel_requested("run-1")


def test_worker_reconciles_cancel_completed_by_active_conductor(tmp_path):
    """A preempted gate is a successful queued cancel, not a retry."""
    profiles = ProfileStore(tmp_path / "home")
    profile = profiles.create("alpha")
    state = StateStore(profile.store_root or profiles.default_store_root("alpha"))
    state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="working",
        execution=execution_record()))
    web = WebStore(profiles.home / "web.db")
    user = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(user["id"], ["alpha"])
    queued = web.enqueue(user["id"], "alpha", "cancel", "run-1", "cancel-active")
    state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="cancelled",
        execution=execution_record()))
    calls = []
    worker = CommandWorker(profiles, web, runner=lambda argv, env: calls.append(argv) or 0)
    assert worker.run_pending() == 1
    assert calls == []
    assert web.operation(queued["id"])["status"] == "succeeded"


def test_active_poll_signals_authorized_cancel_after_worker_recheck(tmp_path):
    """A busy worker signals a valid developer cancel promptly."""
    profiles = ProfileStore(tmp_path / "home")
    profile = profiles.create("alpha")
    state = StateStore(profile.store_root or profiles.default_store_root("alpha"))
    state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="working",
        execution=execution_record()))
    web = WebStore(profiles.home / "web.db")
    user = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(user["id"], ["alpha"])
    web.enqueue(user["id"], "alpha", "cancel", "run-1", "cancel-active")

    def poll(argv, env):
        assert argv[-2:] == ["run", "--once"]
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and not state.cancel_requested("run-1"):
            time.sleep(0.01)
        assert state.cancel_requested("run-1")
        return 0

    assert CommandWorker(profiles, web, runner=poll).poll_project("alpha") == 0


def test_active_poll_does_not_signal_revoked_developer_cancel(tmp_path):
    """A grant revoked before worker observation stops the signal."""
    profiles = ProfileStore(tmp_path / "home")
    profile = profiles.create("alpha")
    state = StateStore(profile.store_root or profiles.default_store_root("alpha"))
    state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="working",
        execution=execution_record()))
    web = WebStore(profiles.home / "web.db")
    user = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(user["id"], ["alpha"])
    queued = web.enqueue(user["id"], "alpha", "cancel", "run-1", "cancel-active")
    web.set_memberships(user["id"], [])

    def poll(argv, env):
        time.sleep(0.45)
        assert not state.cancel_requested("run-1")
        return 0

    worker = CommandWorker(profiles, web, runner=poll)
    assert worker.poll_project("alpha") == 0
    assert worker.run_pending() == 0
    assert web.operation(queued["id"])["status"] == "failed"


def test_cancel_is_claimed_before_older_non_cancel_work(tmp_path):
    """Finishing a poll reconciles its cancellation before new starts."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    web = WebStore(profiles.home / "web.db")
    user = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(user["id"], ["alpha"])
    web.enqueue(user["id"], "alpha", "start", "42", "start-older")
    cancel = web.enqueue(user["id"], "alpha", "cancel", "run-1", "cancel-newer")
    owner = web.register_worker("project", project_id=profiles.load("alpha").project_id)
    assert web.claim_next(owner, domain="execution")["id"] == cancel["id"]


def test_web_started_job_watches_for_queued_cancel(tmp_path):
    """A long Start command can receive a later authorized cancel."""
    profiles = ProfileStore(tmp_path / "home")
    profile = profiles.create("alpha")
    state = StateStore(profile.store_root or profiles.default_store_root("alpha"))
    web = WebStore(profiles.home / "web.db")
    user = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(user["id"], ["alpha"])
    started = web.enqueue(user["id"], "alpha", "start", "42", "start-first")

    def start(argv, env):
        assert argv[-4:] == ["run", "--once", "--ticket", "42"]
        admit_start(profiles, web, env, "run-1")
        web.enqueue(user["id"], "alpha", "cancel", "run-1", "cancel-later")
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and not state.cancel_requested("run-1"):
            time.sleep(0.01)
        assert state.cancel_requested("run-1")
        return 0

    worker = CommandWorker(profiles, web, runner=start)
    assert worker.run_pending() == 1
    assert state.cancel_requested("run-1")
    assert web.operation(started["id"])["status"] == "succeeded"


def test_busy_other_project_signals_authorized_cancel(tmp_path):
    """A busy control worker signals a valid cancel in another project."""
    profiles = ProfileStore(tmp_path / "home")
    alpha = profiles.create("alpha")
    profiles.create("beta")
    state = StateStore(alpha.store_root or profiles.default_store_root("alpha"))
    state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="working",
        execution=execution_record()))
    web = WebStore(profiles.home / "web.db")
    user = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(user["id"], ["alpha"])

    def poll(argv, env):
        assert argv[-4:] == ["--profile", "beta", "run", "--once"]
        web.enqueue(user["id"], "alpha", "cancel", "run-1", "cancel-cross-project")
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and not state.cancel_requested("run-1"):
            time.sleep(0.01)
        assert state.cancel_requested("run-1")
        return 0

    worker = CommandWorker(profiles, web, runner=poll)
    assert worker.poll_project("beta") == 0


def test_busy_other_project_does_not_signal_revoked_cancel(tmp_path):
    """Cross-project signaling still requires a current project grant."""
    profiles = ProfileStore(tmp_path / "home")
    alpha = profiles.create("alpha")
    profiles.create("beta")
    state = StateStore(alpha.store_root or profiles.default_store_root("alpha"))
    state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="working",
        execution=execution_record()))
    web = WebStore(profiles.home / "web.db")
    user = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(user["id"], ["alpha"])
    queued = web.enqueue(user["id"], "alpha", "cancel", "run-1", "cancel-revoked")
    web.set_memberships(user["id"], [])

    def poll(argv, env):
        time.sleep(0.45)
        assert not state.cancel_requested("run-1")
        return 0

    worker = CommandWorker(profiles, web, runner=poll)
    assert worker.poll_project("beta") == 0
    assert worker.run_pending() == 0
    assert web.operation(queued["id"])["status"] == "failed"


def test_blocking_retry_watches_other_project_cancel(tmp_path):
    """The cancel watcher also covers non-Start CLI commands."""
    profiles = ProfileStore(tmp_path / "home")
    alpha = profiles.create("alpha")
    profiles.create("beta")
    state = StateStore(alpha.store_root or profiles.default_store_root("alpha"))
    state.save(RunState(run_id="run-1", ticket_iid=42, lifecycle="working",
        execution=execution_record()))
    web = WebStore(profiles.home / "web.db")
    admin = web.authenticate("admin", "admin")
    web.enqueue(admin["id"], "beta", "retry", "old-run", "retry-beta")

    def retry(argv, env):
        assert argv[-4:] == ["--profile", "beta", "retry", "old-run"]
        web.enqueue(admin["id"], "alpha", "cancel", "run-1", "cancel-alpha")
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and not state.cancel_requested("run-1"):
            time.sleep(0.01)
        assert state.cancel_requested("run-1")
        return 0

    assert CommandWorker(profiles, web, runner=retry).run_pending() == 1


@pytest.mark.parametrize("backoff, outcomes, expected", [
    (True, [0, 1, 1, 1, 1, 0, 0], [12, 22, 42, 82, 82, 12]),
    (False, [1, 1, 0], [12, 12]),
    (True, [124, None, True, "0", RuntimeError("transport"), 0], [22, 42, 82, 82, 82]),
])
def test_automatic_polling_uses_loop_wait_after_completion(
    tmp_path, monkeypatch, backoff, outcomes, expected,
):
    """Observe configured waits and failures across actual worker rounds."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    example = Path(__file__).resolve().parents[1] / "config.example.toml"
    source = example.read_text(encoding="utf-8")
    source = source.replace('mode = "loop"', 'mode = "once"')
    source = source.replace("poll_interval_seconds = 60", "poll_interval_seconds = 10")
    source = source.replace("poll_jitter_seconds = 5", "poll_jitter_seconds = 2")
    source = source.replace("poll_backoff = true", f"poll_backoff = {str(backoff).lower()}")
    profiles.config_path("alpha").write_text(source, encoding="utf-8")
    load_config(profiles.config_path("alpha"))
    web = WebStore(profiles.home / "web.db")
    clock = [0.0]
    starts = []
    stop = Event()
    # Both implementations draw from Python's shared random module.
    monkeypatch.setattr("random.uniform", lambda low, high: high)
    monkeypatch.setattr("adore.web.commands.time.monotonic", lambda: clock[0])

    def advance(seconds):
        """Advance logical time while keeping heartbeat threading real."""
        clock[0] += seconds
        assert clock[0] < 2000, "worker failed to finish bounded fake rounds"
        return stop.is_set()

    monkeypatch.setattr(stop, "wait", advance)

    def runner(argv, _env):
        """Simulate a seven-second pass and return external outcomes."""
        assert argv[-2:] == ["run", "--once"]
        starts.append(clock[0])
        outcome = outcomes[len(starts) - 1]
        clock[0] += 7
        if len(starts) == len(outcomes):
            stop.set()
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    CommandWorker(profiles, web, runner=runner).run_forever(interval=1, stop=stop)
    waits = [later - earlier - 7 for earlier, later in zip(starts, starts[1:], strict=False)]
    assert waits == expected
    assert not _supervisor_ready(web)


@pytest.mark.parametrize("source", [
    "[polling]\npoll_interval_seconds = -1\n",
    "[polling]\npoll_interval_seconds = true\n",
    "[polling]\npoll_backoff = \"yes\"\n",
    "[polling]\npoll_jitter_seconds = -1\n",
    "[polling]\npoll_interval_seconds = \"bad\"\n",
    "[polling",
])
def test_bad_polling_config_skips_invocation_and_rechecks(tmp_path, monkeypatch, source):
    """Corrupt/invalid typed configuration never enters the engine."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    path = profiles.config_path("alpha")
    example = Path(__file__).resolve().parents[1] / "config.example.toml"
    valid = example.read_text(encoding="utf-8")
    path.write_text(valid, encoding="utf-8")
    assert validate_config(load_config(path)) == []
    if source != "[polling":
        assignment = source.splitlines()[1]
        key = assignment.split("=", 1)[0].strip()
        source = re.sub(rf"^{key} = .*?$", assignment, valid, flags=re.MULTILINE)
    path.write_text(source, encoding="utf-8")
    web = WebStore(profiles.home / "web.db")
    clock = [0.0]
    calls = []
    stop = Event()
    monkeypatch.setattr("adore.web.commands.time.monotonic", lambda: clock[0])

    def advance(seconds):
        """Bound the simulation past two invalid configuration checks."""
        clock[0] += seconds
        if clock[0] >= 61:
            stop.set()
        return stop.is_set()

    monkeypatch.setattr(stop, "wait", advance)
    CommandWorker(profiles, web, runner=lambda argv, env: calls.append(argv) or 0).run_forever(
        interval=1, stop=stop,
    )
    assert calls == []


@pytest.mark.parametrize("quiet", [False, True])
@pytest.mark.parametrize("tick", [0.1, 2])
def test_project_polling_is_independent_and_quiet_hours_keep_queue_available(
    tmp_path, monkeypatch, quiet, tick,
):
    """One failing/quiet project cannot suppress healthy rounds or queued pause."""
    profiles = ProfileStore(tmp_path / "home")
    example = Path(__file__).resolve().parents[1] / "config.example.toml"
    source = example.read_text(encoding="utf-8").replace(
        "poll_interval_seconds = 60", "poll_interval_seconds = 10",
    ).replace("poll_jitter_seconds = 5", "poll_jitter_seconds = 0")
    for name in ("alpha", "beta"):
        profiles.create(name)
        text = (source.replace('quiet_hours = []', 'quiet_hours = ["22:00-06:00"]')
                if name == "alpha" else source)
        profiles.config_path(name).write_text(text, encoding="utf-8")
    web = WebStore(profiles.home / "web.db")
    admin = web.authenticate("admin", "admin")
    queued = web.enqueue(admin["id"], "alpha", "pause", "", "pause-while-quiet")
    clock = [0.0]
    stop = Event()
    calls = []
    monkeypatch.setattr("adore.web.commands.time.monotonic", lambda: clock[0])
    monkeypatch.setattr(
        "adore.web.commands.in_quiet_hours", lambda windows: quiet and bool(windows),
    )

    def advance(seconds):
        """Run a bounded hundred-second logical scheduling window."""
        clock[0] += seconds
        if clock[0] >= 100:
            stop.set()
        return stop.is_set()

    monkeypatch.setattr(stop, "wait", advance)

    def runner(argv, _env):
        """Fail alpha automatic rounds while beta and explicit pause succeed."""
        calls.append((argv[4], argv[-1], clock[0]))
        return 1 if argv[4] == "alpha" and argv[-1] == "--once" else 0

    CommandWorker(profiles, web, runner=runner).run_forever(interval=tick, stop=stop)
    alpha = [when for name, action, when in calls if name == "alpha" and action == "--once"]
    beta = [when for name, action, when in calls if name == "beta" and action == "--once"]
    assert len(beta) >= 8  # the shortest allowed interval, 10 s, over a 100 s window
    if quiet:
        assert alpha == []
    else:
        assert len(alpha) == 3
        assert alpha[1] - alpha[0] == pytest.approx(20, abs=0.11)
        assert alpha[2] - alpha[1] == pytest.approx(40, abs=0.11)
    assert web.operation(queued["id"])["status"] == "succeeded"
    assert not _supervisor_ready(web)


@pytest.mark.parametrize("sample", [0, 3])
def test_shared_cadence_retains_errors_through_quiet_rounds_and_resets(sample, monkeypatch):
    """Observe positive jitter endpoints and unchanged quiet-round error wait."""
    monkeypatch.setattr("random.uniform", lambda low, high: sample)
    config = PollingConfig(poll_interval_seconds=10, poll_jitter_seconds=3)
    cadence = PollCadence()
    assert cadence.next_delay(config, failed=True) == 20 + sample
    assert cadence.next_delay(config, failed=None) == 20 + sample
    assert cadence.next_delay(config, failed=False) == 10 + sample
    assert cadence.next_delay(config, failed=True) == 20 + sample
    config.poll_backoff = False
    assert cadence.next_delay(config, failed=None) == 10 + sample
    for hour, expected in [(21, False), (22, True), (0, True), (5, True), (6, False)]:
        assert in_quiet_hours(["22:00-06:00"], datetime(2026, 10, 8, hour)) is expected


def test_worker_resumes_automatic_polling_after_quiet_window(tmp_path, monkeypatch):
    """The worker resumes scheduled rounds after host-local quiet hours end."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    example = Path(__file__).resolve().parents[1] / "config.example.toml"
    source = example.read_text(encoding="utf-8").replace(
        "poll_interval_seconds = 60", "poll_interval_seconds = 10",
    ).replace("poll_jitter_seconds = 5", "poll_jitter_seconds = 0")
    profiles.config_path("alpha").write_text(source, encoding="utf-8")
    web = WebStore(profiles.home / "web.db")
    clock = [0.0]
    stop = Event()
    starts = []
    monkeypatch.setattr("adore.web.commands.time.monotonic", lambda: clock[0])
    monkeypatch.setattr("adore.web.commands.in_quiet_hours", lambda windows: clock[0] < 30)

    def advance(seconds):
        """Advance across a bounded quiet-to-active transition."""
        clock[0] += seconds
        assert clock[0] < 100
        return stop.is_set()

    monkeypatch.setattr(stop, "wait", advance)

    def runner(_argv, _env):
        """Stop after the first post-window automatic pass."""
        starts.append(clock[0])
        stop.set()
        return 0

    CommandWorker(profiles, web, runner=runner).run_forever(interval=1, stop=stop)
    assert starts == [30]


@pytest.mark.parametrize("evidence,code,status,reason", [
    ('{"schema":1,"ticket":42,"exit_code":1,"reason":"at_capacity"}', 1, "failed", "at_capacity"),
    ('{"schema":1,"ticket":42,"exit_code":0,"reason":"started"}',
     0, "uncertain", "invalid_result"),
    ('{"schema":1,"ticket":43,"exit_code":1,"reason":"held"}', 1, "failed", "invalid_result"),
    ('{"schema":1,"ticket":42,"exit_code":0,"reason":"held"}', 1, "failed", "invalid_result"),
    ('{"schema":1,"ticket":42,"exit_code":1,"reason":"PRIVATE"}', 1, "failed", "invalid_result"),
    ('{"schema":1,"schema":1,"ticket":42,"exit_code":1,"reason":"held"}',
     1, "failed", "invalid_result"),
    ('{}', 0, "uncertain", "invalid_result"),
    ('x' * 2049, 1, "failed", "invalid_result"),
], ids=lambda value: 'oversized' if isinstance(value, str) and len(value) > 200 else None)
def test_worker_reports_bound_manual_start_reason(tmp_path, evidence, code, status, reason):
    """Corrupt/secret-bearing CLI output cannot become a user-facing reason."""
    from adore.util import CommandResult
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    web = WebStore(profiles.home / "web.db")
    actor = web.authenticate("admin", "admin")
    op = web.enqueue(actor["id"], "alpha", "start", "42", "manual-reason")
    def runner(argv, env):
        return CommandResult(argv=argv, exit_code=code,
            stdout="PRIVATE raw log\nADORE_START_RESULT " + evidence + "\n",
            stderr="PRIVATE stderr")
    assert CommandWorker(profiles, web, runner=runner).run_pending() == 1
    result = web.operation(op["id"])
    assert result["status"] == status
    assert result["result"] == ("completed" if reason == "started" else "start:" + reason)
    assert "PRIVATE" not in result["result"]


@pytest.mark.parametrize("timeout", [False, True])
def test_default_worker_runner_carries_manual_outcome(tmp_path, monkeypatch, timeout):
    """Production runner preserves admission evidence and timeout uncertainty."""
    import subprocess
    from types import SimpleNamespace
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    web = WebStore(profiles.home / "web.db")
    actor = web.authenticate("admin", "admin")
    op = web.enqueue(actor["id"], "alpha", "start", "42", "default-start")
    def completed(argv, **kwargs):
        assert kwargs["env"]["GIT_PAGER"] == kwargs["env"]["PAGER"] == "cat"
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert kwargs.get("creationflags", 0) == (0x08000000 if sys.platform == "win32" else 0)
        if timeout:
            raise subprocess.TimeoutExpired(argv, 21600)
        return SimpleNamespace(returncode=1, stderr="PRIVATE", stdout=(
            'ADORE_START_RESULT {"schema":1,"ticket":42,"exit_code":1,"reason":"held"}\n'))
    monkeypatch.setattr("adore.web.commands.subprocess.run", completed)
    assert CommandWorker(profiles, web).run_pending() == 1
    result = web.operation(op["id"])
    assert result["status"] == ("uncertain" if timeout else "failed")
    assert result["result"] == ("outcome uncertain" if timeout else "start:held")
def _queued_start(tmp_path, ticket="42"):
    """One member's start operation for project alpha."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    web = WebStore(profiles.home / "web.db")
    user = web.create_user("dev", "longer-password", "developer")
    web.set_memberships(user["id"], ["alpha"])
    return profiles, web, web.enqueue(user["id"], "alpha", "start", ticket, "start-key")


@pytest.mark.parametrize("case", ["ansi-token", "long", "timeout", "success", "bare-int"])
def test_failed_engine_operation_keeps_bounded_redacted_detail(tmp_path, case):
    """A failed engine command leaves its last output lines, redacted, on the operation."""
    outcome = {
        "ansi-token": CommandOutcome(1, "starting\n\x1b[31mERROR\x1b[0m token=abc123secret\n"
                                        "last line\n"),
        "long": CommandOutcome(1, "\n".join(f"line {index}" for index in range(500))),
        "timeout": CommandOutcome(124, "partial output\n"),
        "success": CommandOutcome(0, 'ADORE_START_RESULT '
                                 '{"schema":1,"ticket":42,"exit_code":0,"reason":"started"}\n'),
        "bare-int": 1,
    }[case]
    profiles, web, queued = _queued_start(tmp_path)

    assert CommandWorker(profiles, web, runner=lambda _argv, _env: outcome).run_pending() == 1

    saved = web.operation(queued["id"])
    detail = saved["detail"]
    assert saved["reason"] == ""
    if case == "ansi-token":
        assert saved["status"] == "failed" and detail.endswith("last line")
        assert "\x1b" not in detail and "abc123secret" not in detail
        assert "token=[REDACTED]" in detail
    elif case == "long":
        assert detail.splitlines() == [f"line {index}" for index in range(480, 500)]
    elif case == "timeout":
        assert saved["status"] == "uncertain" and detail == "partial output"
    elif case == "success":
        assert saved["status"] == "uncertain" and detail == ""
    else:
        assert saved["status"] == "failed" and detail == ""


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        *[(f"error: ticket #42 not started: {code}", code) for code in (
            "pickup_paused", "at_capacity", "aegis_probe_failed", "not_eligible",
            "conductor_busy")],
        ("error: ticket #43 not started: at_capacity", ""),
        ("error: ticket #42 not started: something_else", ""),
        ("error: unexpected fault", ""),
    ],
)
def test_refused_start_records_the_engine_reason(tmp_path, line, reason):
    """A refused start keeps the CLI's stable code for its own ticket only."""
    profiles, web, queued = _queued_start(tmp_path)
    output = '{"picked": null}\n' + line + "\n"

    CommandWorker(profiles, web, runner=lambda _argv, _env: CommandOutcome(1, output)).run_pending()

    saved = web.operation(queued["id"])
    assert saved["status"] == "failed"
    assert saved["reason"] == reason
    assert saved["detail"].endswith(line)


def test_engine_runner_keeps_stdout_and_stderr_in_one_output():
    """The real runner returns the exit code and both streams for the detail."""
    script = ("import sys; print('to stdout', flush=True); "
              "print('to stderr', file=sys.stderr); sys.exit(3)")

    outcome = _run([sys.executable, "-c", script], dict(os.environ))

    assert outcome.code == 3
    assert "to stdout" in outcome.output and "to stderr" in outcome.output


def test_engine_runner_can_drop_the_output_of_a_long_job(monkeypatch):
    """A caller that reads the exit code only does not hold hours of output in memory."""
    script = ("import sys; print('x' * 200000, flush=True); "
              "print('to stderr', file=sys.stderr); sys.exit(3)")

    assert _run([sys.executable, "-c", script], dict(os.environ),
                keep_output=False) == CommandOutcome(3, "")

    sinks = []

    def record(argv, **kwargs):
        sinks.append((kwargs["stdout"], kwargs["stderr"]))
        return subprocess.CompletedProcess(argv, 0, stdout=None)

    monkeypatch.setattr("adore.web.commands.subprocess.run", record)
    _run(["adore"], {}, keep_output=False)
    _run(["adore"], {})
    assert sinks == [(subprocess.DEVNULL, subprocess.STDOUT), (subprocess.PIPE, subprocess.STDOUT)]


def test_worker_environment_keeps_engine_output_ordered_and_utf8(tmp_path):
    """The CLI child writes unbuffered UTF-8, so the detail keeps print order and text."""
    profiles = ProfileStore(tmp_path / "home")
    worker = CommandWorker(profiles, WebStore(profiles.home / "web.db"))
    script = ("import sys; print('stdout first'); print('Ștefan ș'); "
              "print('stderr last', file=sys.stderr); sys.exit(3)")

    outcome = _run([sys.executable, "-c", script], worker.environment)

    assert outcome.code == 3
    assert outcome.output.splitlines() == ["stdout first", "Ștefan ș", "stderr last"]


@pytest.mark.parametrize("partial", [b"partial line\n", "partial line\n", None])
def test_engine_runner_timeout_keeps_partial_output(monkeypatch, partial):
    """A timed-out engine command keeps what it printed, as bytes or text."""
    def expire(argv, **_kwargs):
        raise subprocess.TimeoutExpired(argv, 21600, output=partial)

    monkeypatch.setattr("adore.web.commands.subprocess.run", expire)

    assert _run(["adore"], {}) == CommandOutcome(124, "partial line\n" if partial else "")


def test_project_poll_returns_the_exit_code_of_a_full_outcome(tmp_path):
    """Automatic polling still reads only the exit code of a runner outcome."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    worker = CommandWorker(profiles, WebStore(profiles.home / "web.db"),
                           runner=lambda _argv, _env: CommandOutcome(7, "polled"))

    assert worker.poll_project("alpha") == 7


def test_operation_api_returns_reason_and_detail(tmp_path):
    """GET /api/v1/operations/{id} exposes the stored reason and detail."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    app = create_app(profiles.home)
    web = app.state.web_store
    admin = web.authenticate("admin", "admin")
    queued = web.enqueue(admin["id"], "alpha", "start", "42", "api-key")
    output = "error: ticket #42 not started: pickup_paused\n"
    CommandWorker(profiles, web, runner=lambda _argv, _env: CommandOutcome(1, output)).run_pending()

    with TestClient(app) as client:
        client.post("/api/v1/session", json={"username": "admin", "password": "admin"})
        body = client.get(f"/api/v1/operations/{queued['id']}").json()
    assert body["status"] == "failed"
    assert body["reason"] == "pickup_paused"
    assert body["detail"] == "error: ticket #42 not started: pickup_paused"


@pytest.mark.parametrize("version", [0, 2, 14, 16, 17, 18, 19, 20])
def test_web_database_of_another_schema_is_refused_untouched(tmp_path, version):
    """No migration: another schema version stops startup and names what to delete."""
    profiles, web, _queued = _queued_start(tmp_path)
    with sqlite3.connect(web.path) as connection:
        connection.execute(f"PRAGMA user_version={version}")
    before = web.path.read_bytes()

    with pytest.raises(WebStoreError) as refused:
        WebStore(web.path)

    message = str(refused.value)
    assert f"schema {version}" in message and "not supported" in message
    assert str(web.path) in message and "web.db.initialized" in message
    assert web.path.read_bytes() == before


def test_engine_fault_is_failed_in_history(tmp_path):
    """A bound engine failure is not described as an operator refusal."""
    from adore.util import CommandResult

    profiles, web, operation = _queued_start(tmp_path)
    output = 'ADORE_START_RESULT {"schema":1,"ticket":42,"exit_code":1,"reason":"engine_fault"}'
    CommandWorker(
        profiles, web, runner=lambda argv, env: CommandResult(exit_code=1, stdout=output)
    ).run_pending()
    row = next(r for r in web.recent_audit(None) if r["action"] == "operation-finished")
    assert row["operation_id"] == operation["id"] and row["result"] == "failed"
