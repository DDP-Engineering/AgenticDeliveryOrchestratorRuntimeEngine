"""Tests for the local authoritative run-state store."""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import threading

import adore.state as state_module
from adore.state import (
    STATE_SCHEMA_VERSION,
    RunState,
    StateError,
    StateStore,
    content_hash,
    derive_run_id,
)
import pytest

from tests.execution_records import execution_record


def _store(tmp_path: Path) -> StateStore:
    """
    A store rooted in the test tmp dir.
    tmp_path: pytest tmp dir.
    Returns: The StateStore.
    """
    return StateStore(tmp_path / ".adore", slug="adore")


# PUBLIC API / TESTS


@pytest.mark.parametrize("corrupt", [False, True])
def test_ticket_execution_generations_preserve_history_and_refuse_corruption(
    tmp_path, corrupt, monkeypatch,
):
    """Latest-generation lookup preserves history and refuses corrupt current evidence."""
    store = _store(tmp_path)
    base = derive_run_id("gitea", "owner/repo", 25)
    assert store.latest_run_id(base) == base
    for identity in (base, base + "-r1", base + "-r2"):
        store.save(RunState(run_id=identity, ticket_iid=25, lifecycle="cancelled",
                            execution=execution_record()))
    original = (store.run_dir(base) / "state.json").read_bytes()
    other = derive_run_id("gitea", "owner/repo", 26)
    calls = []
    iterdir = Path.iterdir

    def counted(path):
        if path == store.runs_root:
            calls.append(path)
        return iterdir(path)

    monkeypatch.setattr(Path, "iterdir", counted)
    assert store.latest_run_ids([base, other]) == {base: base + "-r2", other: other}
    assert len(calls) == 1
    if corrupt:
        (store.run_dir(base + "-r2") / "state.json").write_text("broken", encoding="utf-8")
        with pytest.raises(StateError):
            store.latest_run_id(base)
    else:
        assert store.latest_run_id(base) == base + "-r2"
        assert state_module.run_id_pattern("gitea", "owner/repo").fullmatch(base + "-r2")
    assert (store.run_dir(base) / "state.json").read_bytes() == original


def test_execution_state_is_required_and_closed() -> None:
    """Empty and incomplete execution records are refused without repair."""
    state = RunState(run_id="owned-1", ticket_iid=1)
    assert hasattr(state, "execution"), "state has no durable execution record"
    with pytest.raises(StateError, match="unsupported empty execution record"):
        RunState.from_dict(state.to_dict())
    data = state.to_dict()
    data["execution"] = {"status": "success"}
    with pytest.raises(StateError, match="execution"):
        RunState.from_dict(data)


def test_derive_run_id_is_stable_and_safe() -> None:
    """Run-id is deterministic and filesystem-safe (design doc 8a)."""
    a = derive_run_id("gitlab", "group/sub/runtime-project", 14)
    b = derive_run_id("gitlab", "group/sub/runtime-project", 14)
    assert a == b == "gitlab-group-sub-runtime-project-14"
    assert "/" not in a


def test_run_id_pattern_matches_only_one_projects_run_ids() -> None:
    """
    The run-ID pattern accepts exactly the run IDs derived for one
             project: a look-alike repository, another platform, a non-numeric
             ticket part or an unrelated name never matches.
    """
    pattern = state_module.run_id_pattern("gitea", "dpasare/alpha")
    assert pattern.fullmatch(derive_run_id("gitea", "dpasare/alpha", 9))
    for other in ("gitea-dpasare-alpha-tools-4", "gitea-dpasare-alpha-",
                  "gitea-dpasare-alpha-9x", "gitlab-dpasare-alpha-9",
                  "gitea-dpasare-beta-3", "notes"):
        assert not pattern.fullmatch(other), other
    dotted = state_module.run_id_pattern("github", "owner/a.b")
    assert dotted.fullmatch(derive_run_id("github", "owner/a.b", 2))
    assert not dotted.fullmatch("github-owner-aXb-2")
    spaced = state_module.run_id_pattern("gitlab", "group/My Project")
    assert spaced.fullmatch(derive_run_id("gitlab", "group/My Project", 3))
    assert pattern.match("gitea-dpasare-alpha-9abc") is None  # anchored on its own


def test_content_hash_detects_drift() -> None:
    """Same content hashes equal; changed content hashes differ."""
    assert content_hash("Title", "Body") == content_hash("Title", "Body")
    assert content_hash("Title", "Body") != content_hash("Title", "Body changed")
    assert content_hash("  Title  ", "Body\n") == content_hash("Title", "Body")


def test_save_load_round_trip(tmp_path: Path) -> None:
    """RunState persists and reloads with timestamps stamped."""
    store = _store(tmp_path)
    state = RunState(
        run_id="gitlab-g-p-14", ticket_iid=14, stage="validate", lifecycle="working",
        execution=execution_record()
    )
    store.save(state)
    assert state.created_at and state.updated_at
    loaded = store.load("gitlab-g-p-14")
    assert loaded.run_id == "gitlab-g-p-14"
    assert loaded.ticket_iid == 14
    assert loaded.stage == "validate"
    assert loaded.created_at == state.created_at


@pytest.mark.parametrize("workflow", ["aegis", "direct"])
@pytest.mark.parametrize("stage", ["build", "validate", "done", "publishing"])
def test_workflow_round_trip(tmp_path: Path, workflow: str, stage: str) -> None:
    """Both workflow identities survive current-format save and reload."""
    store = _store(tmp_path)
    run = RunState(run_id="workflow-1", ticket_iid=1, stage=stage, execution=execution_record())
    assert run.to_dict().get("workflow") == "aegis"
    run.workflow = workflow
    store.save(run)
    loaded = store.load(run.run_id)
    assert loaded.workflow == workflow
    assert loaded.stage == stage
    assert loaded.active_task_id is None
    assert loaded.task_ids == []
    assert loaded.to_dict() == run.to_dict()


@pytest.mark.parametrize("workflow", ["aegis", "direct"])
def test_missing_workflow_refuses_without_repair(tmp_path: Path, workflow: str) -> None:
    """A missing persisted workflow never receives the constructor default."""
    store = _store(tmp_path)
    run = RunState(run_id="workflow-1", ticket_iid=1, stage="build", execution=execution_record())
    store.save(run)
    path = store.run_dir(run.run_id) / "state.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["workflow"] = workflow
    assert RunState.from_dict(data).workflow == workflow
    data.pop("workflow")
    path.write_text(json.dumps(data), encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(StateError, match="workflow") as refused:
        store.load(run.run_id)
    assert "delete " + str(store.run_dir(run.run_id)) in str(refused.value)
    assert path.read_bytes() == before


@pytest.mark.parametrize("workflow", ["other", "", None, True, 1, [], {}])
def test_corrupt_workflow_refuses_without_repair(tmp_path: Path, workflow: object) -> None:
    """Only the two exact workflow strings may enter conductor dispatch."""
    store = _store(tmp_path)
    run = RunState(run_id="workflow-1", ticket_iid=1, stage="build", execution=execution_record())
    store.save(run)
    path = store.run_dir(run.run_id) / "state.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["workflow"] = workflow
    path.write_text(json.dumps(data), encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(StateError, match="^run-state carries unknown workflow") as refused:
        store.load(run.run_id)
    assert "delete " + str(store.run_dir(run.run_id)) in str(refused.value)
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "bindings",
    [
        {"active_task_id": "TASK-aaaaaaaa"},
        {"task_ids": ["TASK-aaaaaaaa"]},
        {"active_task_id": "TASK-aaaaaaaa", "task_ids": ["TASK-aaaaaaaa"]},
    ],
)
def test_direct_task_binding_refuses_without_repair(tmp_path: Path, bindings: dict) -> None:
    """Neither active nor historical AEGIS task ownership is valid for direct."""
    store = _store(tmp_path)
    run = RunState(run_id="workflow-1", ticket_iid=1, stage="build", execution=execution_record())
    store.save(run)
    path = store.run_dir(run.run_id) / "state.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(workflow="direct", **bindings)
    path.write_text(json.dumps(data), encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(StateError, match="^run-state direct.*task") as refused:
        store.load(run.run_id)
    assert "delete " + str(store.run_dir(run.run_id)) in str(refused.value)
    assert path.read_bytes() == before


@pytest.mark.parametrize("stage", ["frame", "specify", "design"])
def test_direct_aegis_stage_refuses_without_repair(tmp_path: Path, stage: str) -> None:
    """AEGIS-only stages cannot be reinterpreted as a direct attempt."""
    store = _store(tmp_path)
    run = RunState(run_id="workflow-1", ticket_iid=1, stage=stage, execution=execution_record())
    store.save(run)
    assert store.load(run.run_id).stage == stage  # valid for AEGIS
    path = store.run_dir(run.run_id) / "state.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["workflow"] = "direct"
    path.write_text(json.dumps(data), encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(StateError, match="^run-state direct.*stage") as refused:
        store.load(run.run_id)
    assert "delete " + str(store.run_dir(run.run_id)) in str(refused.value)
    assert path.read_bytes() == before


def test_run_at_a_stage_this_build_does_not_conduct_is_refused(tmp_path: Path) -> None:
    """
    A run at the removed deliver stage, or an invented one, does not load.
    No migrations while ADORE is in development: the refusal names the
             run directory to delete.
    """
    store = _store(tmp_path)
    store.save(RunState(run_id="gitlab-g-p-15", ticket_iid=15, stage="deliver",
                        lifecycle="in-review", execution=execution_record()))
    with pytest.raises(StateError, match="unknown stage") as refused:
        store.load("gitlab-g-p-15")
    assert str(store.run_dir("gitlab-g-p-15")) in str(refused.value)
    payload = RunState(run_id="run-1", ticket_iid=1, execution=execution_record()).to_dict()
    payload["stage"] = "delivered"
    with pytest.raises(StateError, match="unknown stage"):
        RunState.from_dict(payload)


def test_state_missing_a_current_key_is_refused() -> None:
    """State of another build is never filled in with defaults."""
    payload = RunState(run_id="run-1", ticket_iid=1, execution=execution_record()).to_dict()
    del payload["published_fingerprint"]
    with pytest.raises(StateError, match=r"missing keys.*delete the affected runs/<run-id>"):
        RunState.from_dict(payload)


def test_from_dict_rejects_unknown_keys() -> None:
    """
    Run state is closed so state of another build fails loudly.
    The refusal tells the operator which directory to delete, because
             no migration fills in or drops a field.
    """
    with pytest.raises(StateError, match=r"unknown keys.*delete the affected runs/<run-id>"):
        RunState.from_dict({
            "schema_version": STATE_SCHEMA_VERSION,
            "run_id": "r",
            "ticket_iid": 1,
            "future_field": True,
        })


def test_active_and_historical_aegis_tasks_round_trip(tmp_path: Path) -> None:
    """The active and historical task journals survive restart."""
    store = _store(tmp_path)
    state = RunState(
        run_id="gitlab-g-p-14",
        ticket_iid=14,
        active_task_id="TASK-bbbbbbbb",
        task_ids=["TASK-aaaaaaaa", "TASK-bbbbbbbb"],
        execution=execution_record(),
    )
    store.save(state)
    loaded = store.load("gitlab-g-p-14")
    assert loaded.active_task_id == "TASK-bbbbbbbb"
    assert loaded.task_ids == ["TASK-aaaaaaaa", "TASK-bbbbbbbb"]
    payload = json.loads(
        (store.run_dir("gitlab-g-p-14") / "state.json").read_text(encoding="utf-8")
    )
    assert payload["active_task_id"] == "TASK-bbbbbbbb"


def test_adore_3_state_is_rejected_with_hard_break_diagnostic(
    tmp_path: Path,
) -> None:
    """ADORE 3 state is never silently reinterpreted or migrated."""
    store = _store(tmp_path)
    run_dir = store.run_dir("gitlab-g-p-15")
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "state.json").write_text(
        json.dumps({
            "run_id": "gitlab-g-p-15",
            "ticket_iid": 15,
            "stage": "intake",
            "aegis_run_id": "old-run",
        }),
        encoding="utf-8",
    )
    with pytest.raises(StateError, match="migrates no earlier run state"):
        store.load("gitlab-g-p-15")


@pytest.mark.parametrize(
    "changes",
    [
        {"run_id": "../escape"},
        {"stage": "intake"},
        {"lifecycle": "validated"},
        {"task_ids": ["not-a-task"]},
        {"candidate_fingerprint": "not-hex"},
        {"published_fingerprint": "not-hex"},
        {"notification_outbox": ["bad"]},
    ],
)
def test_schema_4_state_trust_boundary_rejects_corrupt_fields(changes: dict) -> None:
    """Persisted path, vocabulary, ids, digests and outbox fail closed."""
    payload = RunState(run_id="run-1", ticket_iid=1, execution=execution_record()).to_dict()
    payload.update(changes)
    with pytest.raises(StateError):
        RunState.from_dict(payload)


def test_ticket_snapshot_and_journal(tmp_path: Path) -> None:
    """Ticket snapshot round-trips; journal appends in order."""
    store = _store(tmp_path)
    store.save_ticket("r-1", {"iid": 14, "title": "T", "labels": ["agent-ready"]})
    assert store.load_ticket("r-1")["title"] == "T"
    store.journal("r-1", "picked", ticket=14)
    store.journal("r-1", "gate-advanced", stage="requirement")
    events = store.read_journal("r-1")
    assert [event["event"] for event in events] == ["picked", "gate-advanced"]
    assert all("ts" in event for event in events)


def test_list_runs_and_delete(tmp_path: Path) -> None:
    """Runs list sorted; delete_run removes the whole state dir."""
    store = _store(tmp_path)
    assert store.list_runs() == []
    store.save(RunState(run_id="b-run", ticket_iid=2, execution=execution_record()))
    store.save(RunState(run_id="a-run", ticket_iid=1, execution=execution_record()))
    assert [run.run_id for run in store.list_runs()] == ["a-run", "b-run"]
    store.delete_run("a-run")
    assert [run.run_id for run in store.list_runs()] == ["b-run"]
    assert not store.exists("a-run")


@pytest.mark.parametrize("listing", ["list_runs", "invalid_runs"])
@pytest.mark.parametrize("remove_directory", [False, True])
def test_run_listing_tolerates_concurrent_disappearance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listing: str,
    remove_directory: bool,
) -> None:
    """
    Listing skips state deleted after enumeration without hiding corruption.
    Delete at the file-open boundary, after is_file has selected the run;
             no threads, sleeps, retries or private enumeration hooks are needed.
    """
    store = _store(tmp_path)
    for iid, run_id in enumerate(("a-gone", "b-good", "c-corrupt"), start=1):
        store.save(RunState(run_id=run_id, ticket_iid=iid, execution=execution_record()))
    vanished = store.run_dir("a-gone") / "state.json"
    corrupt = store.run_dir("c-corrupt") / "state.json"
    corrupt.write_text("{broken", encoding="utf-8")
    original_open = Path.open
    deleted = False

    def open_after_deletion(path: Path, *args, **kwargs):
        """Inject legitimate deletion immediately before the real open."""
        nonlocal deleted
        if path == vanished and not deleted:
            deleted = True
            if remove_directory:
                store.delete_run("a-gone")
            else:
                vanished.unlink()
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_after_deletion)
    result = getattr(store, listing)()
    assert deleted, "the race must occur after enumeration, at state-file open"
    if listing == "list_runs":
        assert [run.run_id for run in result] == ["b-good"]
    else:
        assert result == ["c-corrupt"]
    assert not vanished.exists()  # no automatic recreation
    assert corrupt.read_bytes() == b"{broken"  # no repair or deletion
    with pytest.raises(StateError):
        store.load("c-corrupt")
    with pytest.raises(FileNotFoundError):
        store.load("a-gone")  # direct loading keeps its missing-run contract


@pytest.mark.parametrize("listing", ["list_runs", "invalid_runs"])
def test_run_listing_propagates_unrelated_io_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listing: str,
) -> None:
    """Permission failures are not mistaken for concurrent deletion."""
    store = _store(tmp_path)
    store.save(RunState(run_id="denied", ticket_iid=1, execution=execution_record()))
    denied = store.run_dir("denied") / "state.json"
    original_open = Path.open

    def denied_open(path: Path, *args, **kwargs):
        """Refuse only the enumerated state-file read."""
        if path == denied:
            raise PermissionError("state read denied")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", denied_open)
    with pytest.raises(PermissionError, match="state read denied"):
        getattr(store, listing)()
    assert denied.exists()


def test_load_missing_run_raises(tmp_path: Path) -> None:
    """Loading an unknown run raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        _store(tmp_path).load("nope")


def test_single_instance_lock(tmp_path: Path) -> None:
    """The lock is exclusive, reports its holder, and releases cleanly."""
    store = _store(tmp_path)
    assert store.lock_info() is None
    assert store.acquire_lock() is True
    assert store.acquire_lock() is False
    info = store.lock_info()
    assert info is not None and "pid" in info
    store.release_lock()
    assert store.lock_info() is None
    assert store.acquire_lock() is True
    store.release_lock()


def test_pause_flag(tmp_path: Path) -> None:
    """pause/resume toggles the global pickup flag."""
    store = _store(tmp_path)
    assert not store.is_paused()
    store.pause()
    assert store.is_paused()
    store.resume()
    assert not store.is_paused()
    store.resume()  # idempotent


def test_corrupt_state_json_fails_closed(tmp_path: Path) -> None:
    """
    Unparseable, wrong-shape, or key-incomplete state.json raises
             StateError (never silently reinitialized).
    """
    store = _store(tmp_path)
    store.save(RunState(run_id="r-1", ticket_iid=1, execution=execution_record()))
    state_file = store.run_dir("r-1") / "state.json"
    for corrupt in ("{not json", '["not", "an", "object"]', '{"stage": "intake"}'):
        state_file.write_text(corrupt, encoding="utf-8")
        with pytest.raises(StateError):
            store.load("r-1")


def test_corrupt_ticket_json_fails_closed(tmp_path: Path) -> None:
    """A corrupt ticket snapshot raises StateError."""
    store = _store(tmp_path)
    store.save_ticket("r-1", {"iid": 14, "title": "T"})
    ticket_file = store.run_dir("r-1") / "ticket.json"
    for corrupt in ("###", "[1, 2]"):
        ticket_file.write_text(corrupt, encoding="utf-8")
        with pytest.raises(StateError):
            store.load_ticket("r-1")


def test_list_runs_skips_corrupt_and_invalid_runs_reports_them(tmp_path: Path) -> None:
    """
    One corrupt run never breaks listing; it stays visible through
             invalid_runs() instead of disappearing.
    """
    store = _store(tmp_path)
    store.save(RunState(run_id="good-run", ticket_iid=1, execution=execution_record()))
    store.save(RunState(run_id="bad-run", ticket_iid=2, execution=execution_record()))
    (store.run_dir("bad-run") / "state.json").write_text("garbage", encoding="utf-8")
    assert [run.run_id for run in store.list_runs()] == ["good-run"]
    assert store.invalid_runs() == ["bad-run"]
    assert store.exists("bad-run")  # never silently deleted


def test_journal_tolerates_torn_tail(tmp_path: Path) -> None:
    """
    A torn trailing journal line (crash mid-append) is skipped; the
             intact records still load.
    """
    store = _store(tmp_path)
    store.journal("r-1", "picked")
    store.journal("r-1", "gate-advanced")
    with (store.run_dir("r-1") / "journal.jsonl").open("a", encoding="utf-8") as handle:
        handle.write('{"ts": "2026-07-02T1')  # power loss mid-write
    events = store.read_journal("r-1")
    assert [event["event"] for event in events] == ["picked", "gate-advanced"]


def test_corrupt_lock_file_still_counts_as_held(tmp_path: Path) -> None:
    """
    A damaged lock file blocks a second poller instead of being
             treated as free.
    """
    store = _store(tmp_path)
    store.root.mkdir(parents=True, exist_ok=True)
    store.lock_path.write_text("###", encoding="utf-8")
    assert store.lock_info() == {}
    assert store.acquire_lock() is False


def _write_lock(root: Path, *, pid: int, host: str) -> None:
    """
    Plant a lock file with a chosen pid + host (crash simulation).
    root: Store root.
    pid: Recorded owner pid.
    host: Recorded owner host.
    """
    root.mkdir(parents=True, exist_ok=True)
    (root / "adore.lock").write_text(
        json.dumps({"pid": pid, "acquired_at": "t", "host": host}),
        encoding="utf-8",
    )


def test_stale_lock_from_this_host_is_reclaimed(tmp_path: Path) -> None:
    """
    A lock whose owner is provably gone on THIS host is reclaimed, so a
             crashed poller does not wedge every future start (systemd restart /
             Task Scheduler) until a manual `adore cleanup`.
    """
    root = tmp_path / ".adore"
    _write_lock(root, pid=424242, host=socket.gethostname())
    store = StateStore(root, slug="adore", process_alive=lambda _pid: False)
    assert store.acquire_lock() is True
    info = store.lock_info()
    assert info is not None and info["pid"] == os.getpid()
    store.release_lock()


def test_reclaim_stale_lock_reports_only_proven_removal(tmp_path: Path) -> None:
    """The public cleanup seam removes stale locks and reports success."""
    root = tmp_path / ".adore"
    _write_lock(root, pid=424242, host=socket.gethostname())
    store = StateStore(root, slug="adore", process_alive=lambda _pid: False)
    assert store.reclaim_stale_lock() is True
    assert store.lock_info() is None
    assert store.reclaim_stale_lock() is False


def test_two_reclaimers_of_one_stale_lock_never_both_own_it(tmp_path: Path) -> None:
    """
    A reclaimer that proved the old owner dead must not delete the lock a
             faster reclaimer has meanwhile re-created (check and unlink are one
             step under a kernel lock).
    """
    root = tmp_path / ".adore"
    _write_lock(root, pid=424242, host=socket.gethostname())
    faster = StateStore(root, slug="adore", process_alive=lambda _pid: False)
    results = {}

    def probe(_pid: int) -> bool:
        # While the slower reclaimer is between its check and its unlink.
        if "faster" not in results:
            results["faster"] = faster.acquire_lock()
        return False

    slower = StateStore(root, slug="adore", process_alive=probe)
    results["slower"] = slower.acquire_lock()
    assert list(results.values()).count(True) == 1, results


def test_live_lock_is_never_reclaimed(tmp_path: Path) -> None:
    """A lock whose owner is still alive is never stolen (no double poller)."""
    root = tmp_path / ".adore"
    _write_lock(root, pid=4242, host=socket.gethostname())
    store = StateStore(root, slug="adore", process_alive=lambda _pid: True)
    assert store.acquire_lock() is False
    assert store.reclaim_stale_lock() is False
    assert store.lock_path.is_file()


def test_lock_from_another_host_is_not_reclaimed(tmp_path: Path) -> None:
    """
    A lock written on a different host is never reclaimed, even if its
             pid looks dead here - a pid is meaningless across hosts.
    """
    root = tmp_path / ".adore"
    _write_lock(root, pid=1, host="some-other-host")
    store = StateStore(root, slug="adore", process_alive=lambda _pid: False)
    assert store.acquire_lock() is False


def test_unreadable_lock_is_not_reclaimed(tmp_path: Path) -> None:
    """
    An unreadable lock record fails closed - never reclaimed on a guess,
             even with a dead-owner probe.
    """
    root = tmp_path / ".adore"
    root.mkdir(parents=True, exist_ok=True)
    (root / "adore.lock").write_text("###", encoding="utf-8")
    store = StateStore(root, slug="adore", process_alive=lambda _pid: False)
    assert store.acquire_lock() is False
    assert store.reclaim_stale_lock() is False
    assert store.lock_path.is_file()


def test_cancel_request_is_durable_and_validated(tmp_path: Path) -> None:
    """A live run can be signalled once; terminal/invalid targets fail closed."""
    store = _store(tmp_path)
    store.save(RunState(run_id="active-1", ticket_iid=1, lifecycle="working",
        execution=execution_record()))
    assert store.request_cancel("active-1")
    assert StateStore(store.root).cancel_requested("active-1")
    assert store.request_cancel("active-1")
    store.clear_cancel_request("active-1")
    assert not store.cancel_requested("active-1")
    with pytest.raises(StateError):
        store.request_cancel("../outside")
    with pytest.raises(FileNotFoundError):
        store.request_cancel("missing")
    store.save(RunState(run_id="active-1", ticket_iid=1, lifecycle="done",
        execution=execution_record()))
    assert not store.request_cancel("active-1")
    for lifecycle in ("handoff-pending", "handed-off"):
        store.save(RunState(run_id="active-1", ticket_iid=1,
                            lifecycle=lifecycle, execution=execution_record()))
        assert not store.request_cancel("active-1")


def test_cancel_request_malformed_marker_fails_closed(tmp_path: Path) -> None:
    """A directory masquerading as a marker cannot signal a run."""
    store = _store(tmp_path)
    store.save(RunState(run_id="active-1", ticket_iid=1, lifecycle="working",
        execution=execution_record()))
    (store.run_dir("active-1") / "cancel.request").mkdir()
    with pytest.raises(StateError):
        store.request_cancel("active-1")
    (store.run_dir("active-1") / "cancel.request").rmdir()
    (store.run_dir("active-1") / "cancel.request").write_text("junk", encoding="utf-8")
    with pytest.raises(StateError):
        store.cancel_requested("active-1")


def test_wrong_shape_lock_is_unknown_and_not_reclaimed(tmp_path: Path) -> None:
    """Valid JSON with the wrong shape is still an unknown held lock."""
    root = tmp_path / ".adore"
    root.mkdir(parents=True, exist_ok=True)
    (root / "adore.lock").write_text("[]", encoding="utf-8")
    store = StateStore(root, slug="adore", process_alive=lambda _pid: False)
    assert store.lock_info() == {}
    assert store.reclaim_stale_lock() is False
    assert store.lock_path.is_file()


def test_active_clock_preserves_consumption_across_wait_and_retry(tmp_path, monkeypatch):
    """Waiting, repeated inactive saves and resume retain accumulated work."""
    store = _store(tmp_path)
    clock = ["2026-11-05T10:00:00+00:00"]
    monkeypatch.setattr(state_module, "utc_now_iso", lambda: clock[0])
    run = RunState(run_id="clock", ticket_iid=1, execution=execution_record())
    store.save(run)
    clock[0] = "2026-11-05T10:01:00+00:00"
    run.lifecycle = "parked-clarification"
    run.parked_at = clock[0]
    store.save(run)
    assert run.active_work_seconds("2026-11-06T10:00:00+00:00") == 60
    clock[0] = "2026-11-05T12:00:00+00:00"
    store.save(run)
    assert store.load(run.run_id).active_work_seconds(clock[0]) == 60
    clock[0] = "2026-11-05T13:00:00+00:00"
    run.lifecycle = "working"
    store.save(run)
    assert run.active_work_seconds("2026-11-05T13:00:30+00:00") == 90
    clock[0] = "2026-11-05T13:01:00+00:00"
    run.lifecycle = "failed"
    store.save(run)
    clock[0] = "2026-11-06T13:01:00+00:00"
    run.lifecycle = "working"
    store.save(run)
    assert run.active_work_seconds(clock[0]) == 120


@pytest.mark.parametrize("value", ["wrong", "2026-11-05T10:00:00", 12, None])
def test_active_clock_rejects_corrupt_saved_timestamp(tmp_path, value):
    """Untrusted clock values cannot silently disable the time budget."""
    store = _store(tmp_path)
    run = RunState(run_id="clock", ticket_iid=1, execution=execution_record())
    store.save(run)
    data = run.to_dict()
    data["active_started_at"] = value
    with pytest.raises(StateError):
        RunState.from_dict(data)


def test_saved_empty_clock_is_refused_without_reinitializing_work(tmp_path):
    """An empty persisted clock cannot become a new active period on save."""
    store = _store(tmp_path)
    run = RunState(run_id="clock", ticket_iid=1, execution=execution_record())
    store.save(run)
    path = store.run_dir(run.run_id) / "state.json"
    value = run.to_dict()
    value.update(active_started_at="", created_at="", updated_at="")
    path.write_text(json.dumps(value), encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(StateError):
        store.load(run.run_id)
    assert path.read_bytes() == before


@pytest.mark.parametrize("value", [True, -1, 1.5, "1", None])
def test_parked_poll_counter_rejects_corrupt_state(tmp_path: Path, value: object) -> None:
    """Invalid parked cleanup evidence fails closed at the persisted state boundary."""
    store = _store(tmp_path)
    run = RunState(run_id="run-1", ticket_iid=1, execution=execution_record())
    store.save(run)
    path = store.run_dir(run.run_id) / "state.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["parked_polls"] = value
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(StateError, match="parked_polls"):
        store.load(run.run_id)


@pytest.mark.parametrize("operation", ["read", "write"])
@pytest.mark.parametrize("refusals", [2, 6])
@pytest.mark.parametrize("transport", ["winerror", "crt"])
def test_state_sharing_contention_is_bounded_and_preserves_evidence(
    tmp_path, monkeypatch, operation, refusals, transport,
):
    """Brief sharing conflicts recover; persistent denial stays typed and atomic."""
    store = _store(tmp_path)
    run = RunState("sharing", 7, execution=execution_record())
    store.save(run)
    path = store.run_dir(run.run_id) / "state.json"
    before = path.read_bytes()
    if transport == "crt":
        from types import SimpleNamespace

        monkeypatch.setattr(state_module, "os", SimpleNamespace(**{**vars(os), "name": "nt"}))
    original = Path.open if operation == "read" else state_module.os.replace
    attempts, delays = [], []

    def conflict(*args, **kwargs):
        """Inject the Windows sharing boundary, not JSON or ownership failures."""
        target = args[0] if operation == "read" else args[1]
        if Path(target) == path:
            attempts.append(target)
            if len(attempts) <= refusals:
                error = PermissionError(13, "sharing violation")
                if transport == "winerror":
                    error.winerror = 32
                raise error
        return original(*args, **kwargs)

    monkeypatch.setattr(Path if operation == "read" else state_module.os,
                        "open" if operation == "read" else "replace", conflict)
    if hasattr(state_module, "time"):
        monkeypatch.setattr(state_module.time, "sleep", delays.append)
    run.outcome = "current evidence"
    action = (lambda: store.load(run.run_id)) if operation == "read" else (lambda: store.save(run))
    if refusals == 6:
        with pytest.raises(StateError, match="storage unavailable"):
            action()
        assert len(attempts) == 6
    else:
        action()
        assert len(attempts) == 3
    monkeypatch.undo()
    assert sum(delays) <= 0.25
    assert path.read_bytes() == before if operation == "read" or refusals == 6 else (
        store.load(run.run_id).outcome == "current evidence")
    assert not list(path.parent.glob(".state.json-*"))


def test_state_sharing_retry_rechecks_writer_authority(tmp_path, monkeypatch):
    """Lost ownership during a retry never publishes a previously valid candidate."""
    store = _store(tmp_path)
    run = RunState("fenced", 7, execution=execution_record())
    store.save(run)
    path = store.run_dir(run.run_id) / "state.json"
    before = path.read_bytes()
    denied = [False]

    def authority():
        if denied[0]:
            raise RuntimeError("ownership lost")

    def conflict(*args):
        denied[0] = True
        error = PermissionError("sharing violation")
        error.winerror = 32
        raise error

    store.before_write = authority
    monkeypatch.setattr(os, "replace", conflict)
    if hasattr(state_module, "time"):
        monkeypatch.setattr(state_module.time, "sleep", lambda _: None)
    run.outcome = "must not publish"
    with pytest.raises(RuntimeError, match="ownership lost"):
        store.save(run)
    assert path.read_bytes() == before
    assert not list(path.parent.glob(".state.json-*"))


@pytest.mark.parametrize("listing", ["list_runs", "invalid_runs"])
def test_state_listing_propagates_exhausted_sharing_denial(tmp_path, monkeypatch, listing):
    """Unavailable storage never becomes an omitted or merely corrupt run."""
    store = _store(tmp_path)
    store.save(RunState("reserved", 7, execution_pending=True, execution=execution_record()))
    path = store.run_dir("reserved") / "state.json"
    original = Path.read_text

    def denied(target, *args, **kwargs):
        if target == path:
            error = PermissionError("sharing violation")
            error.winerror = 32
            raise error
        return original(target, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", denied)
    monkeypatch.setattr(state_module.time, "sleep", lambda _: None)
    with pytest.raises(StateError, match="storage unavailable"):
        getattr(store, listing)()


def test_lock_is_published_whole_and_leaves_no_draft(tmp_path: Path) -> None:
    """A second starter never reads a half-written lock, and no draft file stays behind."""
    store = _store(tmp_path)
    assert store.acquire_lock() is True
    assert store.acquire_lock() is False
    names = sorted(path.name for path in store.lock_path.parent.iterdir()
                   if path.name.startswith(store.lock_path.name))
    assert names == [store.lock_path.name]
    info = store.lock_info()
    assert info is not None and info["pid"] == os.getpid()
    store.release_lock()


@pytest.mark.parametrize("base", ["../escape-7", "nested/run-7", ".", ""])
def test_latest_run_ids_refuses_an_unsafe_family_name(tmp_path: Path, base: str) -> None:
    """A ticket family is a plain run ID; anything that could leave the runs root is refused."""
    store = StateStore(tmp_path / ".adore", slug="adore")
    with pytest.raises(StateError):
        store.latest_run_ids([base])


def _diagnosed_store(tmp_path: Path) -> StateStore:
    """A store with one failed job, `a-run`."""
    store = _store(tmp_path)
    store.save(RunState(run_id="a-run", ticket_iid=1, lifecycle="failed",
                        execution=execution_record()))
    return store


def _leftovers(store: StateStore) -> list[str]:
    """Temporary files a diagnosis left in the store or in its job folders."""
    return [path.name for path in store.root.rglob(".diagnosis*")]


def test_diagnosis_record_is_saved_beside_the_job_state_and_replaced(tmp_path: Path) -> None:
    """Only diagnosis.json changes; the record goes away with the job."""
    store = _diagnosed_store(tmp_path)
    state = (store.run_dir("a-run") / "state.json").read_bytes()
    assert store.load_diagnosis("a-run") is None
    for value in ({"text": "întâi"}, {"text": "second"}):
        assert store.save_diagnosis("a-run", value) is True
        assert store.load_diagnosis("a-run") == value
    assert (store.run_dir("a-run") / "state.json").read_bytes() == state
    assert sorted(path.name for path in store.run_dir("a-run").iterdir()) == [
        "diagnosis.json", "state.json"]
    assert _leftovers(store) == []
    store.delete_run("a-run")
    assert not store.run_dir("a-run").exists()


@pytest.mark.parametrize("remains", [False, True])
def test_diagnosis_never_recreates_a_deleted_job(tmp_path: Path, remains: bool) -> None:
    """Neither a missing folder nor one without job state receives a record."""
    store = _diagnosed_store(tmp_path)
    store.delete_run("a-run")
    if remains:
        store.run_dir("a-run").mkdir()
    assert store.save_diagnosis("a-run", {"text": "late"}) is False
    assert store.run_dir("a-run").exists() is remains
    assert not (store.run_dir("a-run") / "diagnosis.json").exists() and _leftovers(store) == []


def test_deletion_removes_a_diagnosis_saved_while_it_runs(tmp_path: Path, monkeypatch) -> None:
    """A record that arrives between the listing and the removal does not keep the folder."""
    store = _diagnosed_store(tmp_path)
    target, rmtree, calls = store.run_dir("a-run"), state_module.shutil.rmtree, []

    def raced(path):
        """Publish one more file before the first removal of the listed folder ends."""
        calls.append(path)
        if len(calls) == 1:
            (target / "state.json").unlink()
            (target / "diagnosis.json").write_text("{}", encoding="utf-8")
            target.rmdir()  # The real removal ends with this step and refuses.
        rmtree(path)

    monkeypatch.setattr(state_module.shutil, "rmtree", raced)
    store.delete_run("a-run")
    assert len(calls) == 2 and not target.exists()


def test_deletion_still_reports_a_folder_it_cannot_remove(tmp_path: Path, monkeypatch) -> None:
    """The repeated removal is bounded and other errors are not repeated."""
    store = _diagnosed_store(tmp_path)
    calls = []

    def failing(code):
        def rmtree(path):
            calls.append(path)
            raise OSError(code, "refused")
        return rmtree

    for code, attempts in ((state_module.errno.ENOTEMPTY, 3), (state_module.errno.EIO, 1)):
        calls.clear()
        monkeypatch.setattr(state_module.shutil, "rmtree", failing(code))
        with pytest.raises(OSError, match="refused"):
            store.delete_run("a-run")
        assert len(calls) == attempts


@pytest.mark.parametrize("run_id", ["", ".", "..", "../a-run", "a/b", "-x", "a\\b"])
def test_diagnosis_refuses_an_unsafe_job_name(tmp_path: Path, run_id: str) -> None:
    """A job name never leaves the folder of the jobs."""
    store = _diagnosed_store(tmp_path)
    with pytest.raises(StateError):
        store.save_diagnosis(run_id, {})
    with pytest.raises(StateError):
        store.load_diagnosis(run_id)


@pytest.mark.parametrize("content", [
    pytest.param(b"{", id="broken"), pytest.param(b"[]", id="list"),
    pytest.param(b'{"a":1,"a":2}', id="repeated"), pytest.param(b"\xff", id="undecodable"),
    pytest.param(b" " * 200_001, id="oversized"),
])
def test_unreadable_diagnosis_record_is_an_error_not_an_absent_one(
        tmp_path: Path, content: bytes) -> None:
    """Broken, repeated, undecodable or oversized records are reported by name."""
    store = _diagnosed_store(tmp_path)
    (store.run_dir("a-run") / "diagnosis.json").write_bytes(content)
    with pytest.raises(StateError, match="diagnosis"):
        store.load_diagnosis("a-run")


def test_a_diagnosis_can_be_read_while_another_one_replaces_it(tmp_path: Path) -> None:
    """A reader sees one whole record or the other, never an error."""
    store = _diagnosed_store(tmp_path)
    records = [{"text": letter * 20_000} for letter in "ab"]
    store.save_diagnosis("a-run", records[0])
    done = threading.Event()

    def replace() -> None:
        while not done.is_set():
            for record in records:
                store.save_diagnosis("a-run", record)

    writer = threading.Thread(target=replace)
    writer.start()
    try:
        for _ in range(400):
            assert store.load_diagnosis("a-run") in records
    finally:
        done.set()
        writer.join()


def test_a_short_sharing_denial_does_not_lose_a_diagnosis(tmp_path: Path, monkeypatch) -> None:
    """Windows refuses the file for a moment while another process has it open."""
    store = _diagnosed_store(tmp_path)
    refused = []

    def busy_once(name, original):
        def action(*args, **kwargs):
            if name not in refused:
                refused.append(name)
                error = PermissionError(13, "in use")
                error.winerror = 32
                raise error
            return original(*args, **kwargs)
        return action

    monkeypatch.setattr(state_module.os, "replace", busy_once("save", os.replace))
    assert store.save_diagnosis("a-run", {"text": "x"}) is True
    monkeypatch.setattr(state_module.Path, "open", busy_once("load", Path.open))
    assert store.load_diagnosis("a-run") == {"text": "x"} and refused == ["save", "load"]


def test_a_damaged_journal_line_is_skipped(tmp_path: Path) -> None:
    """Also one torn inside a character, a number without end and a deep structure."""
    store = _diagnosed_store(tmp_path)
    store.journal("a-run", "first")
    with (store.run_dir("a-run") / "journal.jsonl").open("ab") as handle:
        handle.write(b'{"event": "torn \xc8\n' + b'{"n": ' + b"9" * 5000 + b"}\n"
                     + b"[" * 200_000 + b"\n\n")
    store.journal("a-run", "last")
    assert [event["event"] for event in store.read_journal("a-run")] == ["first", "last"]


def test_diagnosis_save_follows_the_write_fence(tmp_path: Path) -> None:
    """A worker that lost its authority publishes nothing."""
    store = _diagnosed_store(tmp_path)
    calls = []

    def fence():
        calls.append(True)
        if len(calls) == 2:
            raise RuntimeError("authority lost")

    store.before_write = fence
    with pytest.raises(RuntimeError, match="authority lost"):
        store.save_diagnosis("a-run", {"text": "x"})
    assert store.load_diagnosis("a-run") is None and _leftovers(store) == []


# The answers to the agent's questions


def answered_run(store) -> RunState:
    """A job that asked twice and got both answers; the second is not delivered yet."""
    run = RunState("run-1", 7, execution=execution_record(), last_seen_comment_id=10,
                   clarification_rounds=1)
    store.save_clarification(run, through=12, ticket="a" * 64, edited=False,
                             answers=[{"author": "Ana", "text": "Keep v1"}])
    run.last_seen_comment_id, run.clarification_rounds = 12, 2
    store.save_clarification(run, through=15, ticket="b" * 64, edited=True,
                             answers=[{"author": "", "text": "ț"}, {"author": "Bo", "text": ""}])
    return run


def test_every_accepted_round_of_answers_is_kept(tmp_path):
    """A new round leaves the earlier ones; only the last can still wait for delivery."""
    store = StateStore(tmp_path, "slug")
    run = answered_run(store)
    first, second = StateStore(tmp_path, "slug").clarifications(run)
    assert first == {"round": 1, "after": 10, "through": 12, "ticket": "a" * 64, "edited": False,
                     "answers": [{"author": "Ana", "text": "Keep v1"}]}
    assert (second["after"], second["through"], second["edited"]) == (12, 15, True)
    assert store.pending_clarification(run) == second
    run.last_seen_comment_id = 15
    assert store.pending_clarification(run) is None and len(store.clarifications(run)) == 2
    with pytest.raises(StateError, match="clarification"):
        store.save_clarification(run, through=20, ticket="c" * 64, edited=False,
                                 answers=[{"author": "", "text": "Again"}])
    assert store.clarifications(RunState("run-2", 8, execution=execution_record())) == []


@pytest.mark.parametrize("damage", [
    lambda data: data.update(run_id="run-2"), lambda data: data.update(extra=1),
    lambda data: data.update(rounds={}), lambda data: data.update(rounds=[]),
    lambda data: data["rounds"].reverse(), lambda data: data["rounds"].pop(),
    lambda data: data["rounds"][1].update(after=13),
    lambda data: data["rounds"][0].update(after=12),
    lambda data: data["rounds"][1].pop("ticket"), lambda data: data["rounds"][1].update(round=3),
    lambda data: data["rounds"][1].update(round=True),
    lambda data: data["rounds"][1].update(ticket="b"),
    lambda data: data["rounds"][1].update(edited=1),
    lambda data: data["rounds"][1].update(answers=[]),
    lambda data: data["rounds"][1]["answers"].append("text"),
    lambda data: data["rounds"][1]["answers"][0].update(text=None),
    lambda data: data["rounds"][1]["answers"][0].update(text="\ud800"),
    lambda data: data["rounds"][1]["answers"][0].update(text="x" * 65537),
])
def test_damaged_answers_are_refused_with_their_path(tmp_path, damage):
    """Nothing is repaired: a lost answer would change what the job has to do."""
    store = StateStore(tmp_path, "slug")
    run = answered_run(store)
    run.last_seen_comment_id = 15
    path = store.run_dir(run.run_id) / "clarification.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    damage(data)
    path.write_text(json.dumps(data), encoding="utf-8")
    for read in (store.clarifications, store.pending_clarification):
        with pytest.raises(StateError, match=r"inspect or delete .*clarification\.json"):
            read(run)
