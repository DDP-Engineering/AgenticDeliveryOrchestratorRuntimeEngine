"""Authorized global persisted job read contracts."""

import json
from pathlib import Path
import subprocess
import time
from unittest.mock import patch

from adore.executor.base import GateRun
from adore.executor.diagnostics import record_diagnostics
from adore.profiles import ProfileStore
from adore.redaction import redact_text
from adore.state import RunState, StateStore
from adore.web.app import create_app
from adore.web.jobs import JobReadError, read_jobs, read_overview_jobs
from fastapi.testclient import TestClient
import pytest

from tests.execution_records import execution_record
from tests.fixture_data import example_config_text


def _fixture(tmp_path):
    """Create two profiles with colliding run IDs and equal UTC times."""
    profiles = ProfileStore(tmp_path / "home")
    items = [profiles.create(name, store_root=str(tmp_path / name),
                             display_name=f"Project {name}", platform="gitea")
             for name in ("alpha", "beta")]
    stores = [StateStore(item.store_root) for item in items]
    example = example_config_text()
    for item in items:
        profiles.config_path(item.name).write_text(example.replace(
            'store_root = ".adore"', f'store_root = "{Path(item.store_root).as_posix()}"'))
    for index, store in enumerate(stores):
        for run_id, lifecycle in (("same", "working"), ("old", "done")):
            store.save(RunState(run_id=run_id, ticket_iid=1, lifecycle=lifecycle,
                                stage="build", outcome="" if run_id == "same" else "merged",
                execution=execution_record()))
            _state(store, run_id, updated_at="2026-10-05T10:00:00+00:00" if index == 0
                   else "2026-10-05T13:00:00+03:00", created_at="2026-10-05T09:00:00+00:00")
        store.save_ticket("same", {"iid": 1, "title": f"Actual {items[index].name}",
                                   "web_url": "https://forge.example/org/repo/issues/1",
                                   "description": "SECRET_DESCRIPTION"})
    def forbidden(*args, **kwargs):
        """Any attempted external read operation fails the test."""
        pytest.fail("read endpoint called command runner")
    app = create_app(profiles.home, probe_runner=forbidden)
    return profiles, items, stores, app


def _state(store, run_id, **updates):
    path = store.run_dir(run_id) / "state.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    value.update(updates)
    path.write_text(json.dumps(value), encoding="utf-8")


def _login(client, username="admin", credential=None):
    client.post("/api/v1/session", json={"username": username,
                                         "password": credential or username})


def _get(client, query=""):
    response = client.get("/api/v1/jobs-page" + query)
    assert response.status_code == 200, response.text
    return response.json()


# PUBLIC CONTRACT TESTS
@pytest.mark.parametrize("corrupt", [False, True])
def test_restart_history_links_preserve_old_job_and_refuse_unsafe_references(tmp_path, corrupt):
    """Related execution links stay project-local and cannot become unsafe routes."""
    profiles, items, stores, app = _fixture(tmp_path)
    _state(stores[0], "same", lifecycle="cancelled")
    stores[0].save(RunState("same-r1", 1, execution=execution_record()))
    stores[0].journal("same", "restart-admitted", new_run_id="../foreign" if corrupt else "same-r1")
    stores[0].journal("same-r1", "restarted-from", previous_run_id="same")
    with TestClient(app) as client:
        _login(client)
        old = client.get(f"/api/v1/jobs/{items[0].project_id}/same")
        if corrupt:
            assert old.status_code == 503
            assert old.json()["detail"]["code"] == "run_journal_corrupt"
        else:
            assert old.status_code == 200
            assert old.json()["job"]["restarted_run_id"] == "same-r1"
            fresh = client.get(f"/api/v1/jobs/{items[0].project_id}/same-r1")
            assert fresh.json()["job"]["previous_run_id"] == "same"


@pytest.mark.parametrize("role", ["admin", "developer"])
@pytest.mark.parametrize("status,exit_code,timed_out,seconds,output", [
    ("passed", 0, False, 0, ""),
    ("failed", 124, False, 1.25, "  <script>literal</script> password=PRIVATE"),
    ("timed out", 0, True, 2, "🙂" * 6000),
    ("failed", -(2**100), False, 1e100, "\n".join(["line"] * 200)),
    ("failed", 2**100, False, 1, "tail"),
    ("not configured", None, None, None, None),
    ("unavailable", None, None, None, None),
], ids=["passed-empty", "failed-redacted", "timeout-unicode", "large-negative-exit",
        "large-positive-exit", "not-configured", "unavailable"])
def test_direct_saved_evidence_is_authorized_redacted_and_read_only(
        tmp_path, role, status, exit_code, timed_out, seconds, output):
    """Detail projects saved direct evidence, not current config or counters."""
    profiles, items, stores, app = _fixture(tmp_path)
    evidence = {} if status == "unavailable" else {"verification": status}
    result = None
    if exit_code is not None:
        result = {"command": "saved-check && echo password=PRIVATE", "exit_code": exit_code,
                  "seconds": seconds, "timed_out": timed_out, "output": output}
        evidence["verification_result"] = result
    _state(stores[0], "same", workflow="direct", iterations=9, stage_failures=0,
           validation_evidence=evidence)
    stores[0].journal("same", "stage-launch", stage="build", attempt=1)
    stores[0].journal("same", "stage-launch", stage="build", attempt=2,
                      ts="2000-01-01T00:00:00Z")
    # Missing current configuration must not erase retained verification evidence.
    profiles.config_path("alpha").unlink()
    if role == "developer":
        dev = app.state.web_store.create_user("dev", "longer-password", "developer")
        app.state.web_store.set_memberships(dev["id"], ["alpha"])
        _state(stores[1], "same", workflow="corrupt-unauthorized")
    paths = list(stores[0].run_dir("same").iterdir())
    before = {path: path.read_bytes() for path in paths}
    with TestClient(app) as client:
        _login(client) if role == "admin" else _login(client, "dev", "longer-password")
        page = _get(client, f"?project_id={items[0].project_id}")
        assert all("direct" not in row for row in page["items"])
        response = client.get(f"/api/v1/jobs/{items[0].project_id}/same")
        assert response.status_code == 200, response.text
        direct = response.json()["job"]["direct"]
        assert direct == {"attempt": 2}
        assert "PRIVATE" not in response.text
        if role == "developer":
            assert client.get(f"/api/v1/jobs/{items[1].project_id}/same").status_code == 404
    assert {path: path.read_bytes() for path in paths} == before


def test_direct_absent_launch_does_not_guess_from_other_counters(tmp_path):
    """Missing launch evidence is unknown even with consumed budget/failures."""
    _, items, stores, app = _fixture(tmp_path)
    _state(stores[0], "same", workflow="direct", iterations=9, stage_failures=3)
    with TestClient(app) as client:
        _login(client)
        job = client.get(f"/api/v1/jobs/{items[0].project_id}/same").json()["job"]
        assert job["direct"] == {"attempt": None}


@pytest.mark.parametrize("mutation", [
    "attempt-missing", "attempt-bool", "attempt-zero", "attempt-float", "attempt-unsafe",
    "current-stage", "timeline-stage", "publication-launch", "publication-transition",
])
def test_direct_corrupt_evidence_refuses_lists_and_details_without_repair(tmp_path, mutation):
    """All selected direct sources fail closed before filtering or totals."""
    _, items, stores, app = _fixture(tmp_path)
    result = {"command": "saved-check", "exit_code": 0, "seconds": 1,
              "timed_out": False, "output": "tail"}
    evidence = {"verification": "passed", "verification_result": result}
    updates = {"workflow": "direct", "validation_evidence": evidence}
    code = "run_state_corrupt"
    if mutation.startswith("attempt-"):
        attempt = {"attempt-bool": True, "attempt-zero": 0, "attempt-float": 1.5,
                   "attempt-unsafe": 2**53}.get(mutation)
        fields = {} if mutation == "attempt-missing" else {"attempt": attempt}
        stores[0].journal("same", "stage-launch", stage="build", **fields)
        # A later valid launch must not hide earlier corrupt evidence.
        stores[0].journal("same", "stage-launch", stage="build", attempt=2)
        code = "run_journal_corrupt"
    elif mutation == "current-stage":
        updates["stage"] = "publishing"
    elif mutation == "timeline-stage":
        stores[0].journal("same", "stage-advanced", current="design")
        code = "run_journal_corrupt"
    elif mutation in {"publication-launch", "publication-transition"}:
        stores[0].journal("same", "stage-launch" if mutation == "publication-launch"
                         else "stage-advanced", stage="publishing", attempt=2)
        code = "run_journal_corrupt"
    _state(stores[0], "same", **updates)
    paths = list(stores[0].run_dir("same").iterdir())
    before = {path: path.read_bytes() for path in paths}
    with TestClient(app, raise_server_exceptions=False) as client:
        _login(client)
        for endpoint in ("/api/v1/jobs-page?q=nonmatching&limit=1",
                         f"/api/v1/jobs/{items[0].project_id}/same"):
            response = client.get(endpoint)
            assert response.status_code == 503, response.text
            assert response.json() == {"detail": {"code": code}}
    assert {path: path.read_bytes() for path in paths} == before


@pytest.mark.parametrize("workflow", ["aegis", "direct"])
@pytest.mark.parametrize("role", ["admin", "developer"])
def test_authorized_jobs_serialize_workflow(tmp_path, workflow, role):
    """List and detail expose recorded workflow only after project authorization."""
    _, items, stores, app = _fixture(tmp_path)
    _state(stores[0], "same", workflow=workflow)
    if role == "developer":
        dev = app.state.web_store.create_user("dev", "longer-password", "developer")
        app.state.web_store.set_memberships(dev["id"], ["alpha"])
        _state(stores[1], "same", workflow="corrupt-unauthorized")
    with TestClient(app) as client:
        if role == "admin":
            _login(client)
        else:
            _login(client, "dev", "longer-password")
        page = _get(client, f"?project_id={items[0].project_id}")
        row = next(job for job in page["items"] if job["run_id"] == "same")
        assert row.get("workflow") == workflow
        detail = client.get(f"/api/v1/jobs/{items[0].project_id}/same")
        assert detail.status_code == 200
        assert detail.json()["job"]["workflow"] == workflow
        if role == "developer":
            assert client.get(f"/api/v1/jobs/{items[1].project_id}/same").status_code == 404


@pytest.mark.parametrize("corruption", ["missing", "unknown", "type", "task"])
def test_jobs_refuse_corrupt_workflow_without_repair(tmp_path, corruption):
    """Invalid workflow/task bindings yield typed reads, never guessed workflow."""
    _, items, stores, app = _fixture(tmp_path)
    path = stores[0].run_dir("same") / "state.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if corruption == "missing":
        del data["workflow"]
    elif corruption == "unknown":
        data["workflow"] = "unsupported"
    elif corruption == "type":
        data["workflow"] = []
    else:
        data.update(workflow="direct", task_ids=["TASK-aaaaaaaa"])
    path.write_text(json.dumps(data), encoding="utf-8")
    before = path.read_bytes()
    with TestClient(app, raise_server_exceptions=False) as client:
        _login(client)
        for endpoint in ("/api/v1/jobs-page", f"/api/v1/jobs/{items[0].project_id}/same"):
            response = client.get(endpoint)
            assert response.status_code == 503, response.text
            assert response.json() == {"detail": {"code": "run_state_corrupt"}}
    assert path.read_bytes() == before


@pytest.mark.parametrize(("later", "lifecycle", "shown"), [
    ([], "in-review", True), ([("comment-settled", {"kind": "ai-review"})], "in-review", False),
    ([("comment-settled", {"kind": "revision-limit"})], "in-review", True),
    ([], "done", False)], ids=["open", "settled", "another", "left"])
def test_detail_tells_which_comment_the_forge_refuses(tmp_path, later, lifecycle, shown):
    """Only while a job in review waits for it, with the first time and a masked reason."""
    _, items, stores, app = _fixture(tmp_path)
    _state(stores[0], "same", lifecycle=lifecycle, stage="done")
    stores[0].journal("same", "comment-refused", kind="ai-review", ts="2026-12-25T10:00:00Z",
                      reason="HTTP 403 password=PRIVATE")
    for name, fields in later:
        stores[0].journal("same", name, **fields)
    with TestClient(app) as client:
        _login(client)
        response = client.get(f"/api/v1/jobs/{items[0].project_id}/same")
        problem = response.json()["job"]["comment_problem"]
        assert "PRIVATE" not in response.text
        assert "comment_problem" not in _get(client)["items"][0]
    if shown:
        assert problem["since"].startswith("2026-12-25T10:00:00")
        assert problem["reason"].startswith("HTTP 403")
    else:
        assert problem is None


def test_job_list_has_no_advanced_filters_and_detail_keeps_safe_timeline(tmp_path):
    """Removed advanced filter parameters are ignored; detail keeps safe event evidence."""
    _, items, stores, app = _fixture(tmp_path)
    stores[1].journal("same", "gate-started", stage="build", executor="pi",
                           model="SECRET_MODEL", password="SECRET_PASSWORD")
    stores[1].journal("same", "gate-passed", stage="validate")
    with TestClient(app) as client:
        _login(client)
        everything = _get(client)
        for query in ("?executor=pi&stage=build&updated_from=2026-10-05&updated_to=2026-10-05",
                      "?executor=%20", "?outcome=MERGED", "?lifecycle=working",
                      "?updated_from=wrong", "?updated_from=2026-10-06&updated_to=2026-10-05"):
            page = _get(client, query)
            assert page["total"] == everything["total"], query
        assert "timeline" not in everything["items"][0]
        assert "observed_executors" not in everything["items"][0]
        assert _get(client, "?attention=true")["total"] == 0
        detail = client.get(f"/api/v1/jobs/{items[1].project_id}/same").json()["job"]
        assert [row["stage"] for row in detail["timeline"]] == ["build", "validate"]
        assert all(set(row) == {"ts", "event", "stage", "attempt"} for row in detail["timeline"])
        assert "SECRET_" not in str(detail)
        assert "observed_executors" not in detail


@pytest.mark.parametrize("field,value", [("executor", 12), ("executor", ""),
                                         ("stage", "unknown-stage")])
def test_global_projected_timeline_corruption_fails_closed(tmp_path, field, value):
    """Invalid observed filter/timeline evidence never yields partial totals."""
    _, _, stores, app = _fixture(tmp_path)
    stores[0].journal("same", "gate-started", **{field: value})
    with TestClient(app) as client:
        _login(client)
        response = client.get("/api/v1/jobs-page")
        assert response.status_code == 503
        assert response.json() == {"detail": {"code": "run_journal_corrupt"}}


@pytest.mark.parametrize("stamp", ["", "malformed", "2026-10-05T10:00:00"])
def test_project_summary_refuses_a_run_without_an_aware_activity_time(tmp_path, stamp):
    """Every save stamps updated_at in UTC; anything else is corrupt run state."""
    _, items, stores, app = _fixture(tmp_path)
    _state(stores[0], "same", updated_at=stamp)
    with TestClient(app) as client:
        _login(client)
        response = client.get("/api/v1/projects")
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "run_state_corrupt"
        overview = client.get("/api/v1/projects?overview=true")
        assert overview.status_code == 200
        affected, healthy = overview.json()
        assert affected["id"] == items[0].project_id
        assert affected["readiness"] == "invalid-state" and affected["invalid_runs"] == ["same"]
        assert affected["runs"] == 1 and affected["last_activity"] == "2026-10-05T10:00:00+00:00"
        assert healthy["id"] == items[1].project_id and healthy["runs"] == 2


def test_global_pages_search_groups_and_collision_identity(tmp_path):
    """Full global ordering precedes slicing and retains colliding IDs."""
    _, items, _, app = _fixture(tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/v1/jobs-page").status_code == 401
        _login(client)
        first = _get(client, "?limit=1")
        assert first["total"] == 4 and first["complete"] is True
        assert first["counts"] == {"working": 2, "done": 2}
        assert first["groups"] == {"active": 2, "waiting": 0, "review": 0, "terminal": 2}
        assert first["snapshot_semantics"] == "optimistic-source-revision"
        rows = []
        for offset in range(4):
            page = _get(client, f"?limit=1&offset={offset}&snapshot={first['snapshot']}")
            rows.extend(page["items"])
        expected = sorted((item.project_id, run_id) for item in items for run_id in ("old", "same"))
        assert [(row["project_id"], row["run_id"]) for row in rows] == expected
        assert len(set((row["project_id"], row["run_id"]) for row in rows)) == 4
        search = _get(client, "?q=ACTUAL%20BETA&limit=all")
        assert search["total"] == 1 and search["items"][0]["ticket_title"] == "Actual beta"
        assert _get(client, "?q=missing")["total"] == 0
        assert _get(client, "?q=merged&status_group=terminal")["total"] == 2
        assert _get(client, "?status_group=waiting")["total"] == 0
        assert _get(client, "?offset=50")["items"] == []
        assert _get(client, f"?project_id={items[0].project_id}")["total"] == 2
        assert "SECRET_DESCRIPTION" not in str(rows)
        # Existing response fields and project clients keep their contracts.
        assert client.get("/api/v1/projects/alpha/runs-page").json()["total"] == 2


def test_developer_scope_precedes_reads_counts_search_and_details(tmp_path):
    """Unauthorized corrupt sources and matches never affect Dev reads."""
    _, items, stores, app = _fixture(tmp_path)
    dev = app.state.web_store.create_user("dev", "longer-password", "developer")
    app.state.web_store.set_memberships(dev["id"], ["alpha"])
    (stores[1].run_dir("same") / "state.json").write_text("SECRET_CORRUPT", encoding="utf-8")
    with TestClient(app) as client:
        _login(client, "dev", "longer-password")
        page = _get(client)
        assert page["total"] == 2 and page["counts"] == {"working": 1, "done": 1}
        assert _get(client, "?q=beta")["total"] == 0
        assert client.get(f"/api/v1/jobs-page?project_id={items[1].project_id}").status_code == 404
        assert client.get(f"/api/v1/jobs/{items[1].project_id}/same").status_code == 404
        assert client.get(f"/api/v1/jobs/{items[0].project_id}/same").status_code == 200
        assert client.get("/api/v1/projects/beta/runs/same").status_code == 404
        assert "cost_usd" not in str(page)
        before = page["snapshot"]
        app.state.web_store.set_memberships(dev["id"], [])
        changed = client.get(f"/api/v1/jobs-page?snapshot={before}")
        assert changed.status_code == 409
        assert _get(client)["total"] == 0
        assert client.get(f"/api/v1/jobs/{items[0].project_id}/same").status_code == 404


def test_overview_isolates_incompatible_project_state(tmp_path):
    """Isolate only authorized unreadable projects and bind the recovery revision."""
    _, items, stores, app = _fixture(tmp_path)
    alpha, beta = (item.project_id for item in items)
    _state(stores[1], "old", lifecycle="failed")
    path = stores[0].run_dir("same") / "state.json"
    original = path.read_bytes()
    _state(stores[0], "same", approved_product="private legacy value")
    incompatible = path.read_bytes()
    dev = app.state.web_store.create_user("dev", "longer-password", "developer")
    app.state.web_store.set_memberships(dev["id"], ["beta"])
    with TestClient(app) as client:
        assert client.get("/api/v1/jobs-page?overview=true").status_code == 401
        _login(client)
        assert len(client.get("/api/v1/projects").json()) == 2
        attention = _get(client, "?overview=true&attention=true")
        active = _get(client, "?overview=true&status_group=active")
        assert attention["unreadable_projects"] == active["unreadable_projects"] == [alpha]
        assert client.get(f"/api/v1/jobs/{alpha}/old").status_code == 200
        assert attention["active_items"] == active["items"]
        assert attention["snapshot"] == active["snapshot"]
        assert attention["counts"] == {"working": 1, "failed": 1}
        assert [(row["project_id"], row["lifecycle"]) for row in attention["items"]] == [
            (beta, "failed"),
        ]
        assert [(row["project_id"], row["lifecycle"]) for row in active["items"]] == [
            (beta, "working"),
        ]
        assert "private legacy value" not in str(attention)
        affected = _get(client, f"?overview=true&project_id={alpha}")
        assert affected["unreadable_projects"] == [alpha] and not affected["items"]
        healthy = _get(client, f"?overview=true&project_id={beta}")
        assert not healthy.get("unreadable_projects")
        for path_suffix in ("jobs-page", f"jobs/{alpha}/same"):
            response = client.get(f"/api/v1/{path_suffix}")
            assert response.status_code == 503
            assert response.json() == {"detail": {"code": "run_state_corrupt"}}
        assert path.read_bytes() == incompatible
        path.write_bytes(original)
        stale_url = f"/api/v1/jobs-page?overview=true&snapshot={active['snapshot']}"
        assert client.get(stale_url).status_code == 409
        recovered = _get(client, "?overview=true")
        assert recovered["total"] == 4 and not recovered.get("unreadable_projects")
        path.write_bytes(incompatible)
        _login(client, "dev", "longer-password")
        assert _get(client, "?overview=true").get("unreadable_projects", []) == []
        assert client.get(f"/api/v1/jobs-page?overview=true&project_id={alpha}").status_code == 404


def test_persisted_wait_evidence_unknowns_archive_and_last_activity(tmp_path):
    """Actual questions and approval references drive actionable evidence."""
    profiles, items, stores, app = _fixture(tmp_path)
    items[1].archived = True
    profiles.save(items[1])
    _state(stores[0], "same", lifecycle="parked-clarification", question_comment_id=7,
           parked_at="2026-10-05T11:59:00Z")
    stores[0].journal("same", "parked", questions="Which target? token=secret123",
                      ts="2026-10-05T12:00:00Z", private={"token": "HIDDEN"})
    _state(stores[1], "same", lifecycle="awaiting-approval", approval_comment_id=9,
           candidate_fingerprint="a" * 40, candidate_base_ref="b" * 40,
           approval_presented_at="2026-10-05T11:00:00Z")
    _state(stores[0], "old", outcome="", stage="done")
    with TestClient(app) as client:
        _login(client)
        page = _get(client)
        assert page["items"][0]["last_activity_at"] == "2026-10-05T12:00:00+00:00"
        detail = client.get(f"/api/v1/jobs/{items[0].project_id}/same").json()
        row = detail["job"]
        assert row["stage"] == "build" and row["outcome"] == ""
        assert row["waiting"]["reason"].startswith("Which target?")
        assert "secret123" not in str(detail) and "HIDDEN" not in str(detail)
        assert row["waiting"]["next_action"] == "answer_question_on_ticket"
        assert row["waiting"]["responsible_role"] == "human_responder"
        assert row["waiting"]["responsible_person"] is None
        assert row["waiting"]["evidence_url"].endswith("#issuecomment-7")
        assert row["consumption"] == {"availability": "unknown"}
        approval = client.get(f"/api/v1/jobs/{items[1].project_id}/same").json()["job"]
        assert approval["project_archived"] is True
        assert approval["waiting"]["next_action"] == "review_candidate_on_ticket"
        assert approval["waiting"]["evidence_url"].endswith("#issuecomment-9")
        bare = client.get(f"/api/v1/jobs/{items[0].project_id}/old").json()["job"]
        assert bare["ticket_title"] is None and bare["ticket_url"] is None
        assert bare["outcome"] == ""
        assert bare["coverage"]["ticket"] == "missing"
        assert bare["coverage"]["journal"] == "missing"
        assert bare["waiting"]["availability"] == "unknown"
        # A stage alone must never create an action.
        _state(stores[0], "old", lifecycle="awaiting-approval", stage="done")
        assert client.get(f"/api/v1/jobs/{items[0].project_id}/old").json()["job"][
            "waiting"]["next_action"] is None


@pytest.mark.parametrize("change", ["state", "add", "delete", "ticket", "journal", "archive"])
def test_page_revision_rejects_source_changes(tmp_path, change):
    """Continuations detect changing records and profile history metadata."""
    profiles, items, stores, app = _fixture(tmp_path)
    with TestClient(app) as client:
        _login(client)
        first = _get(client, "?limit=1")
        store = stores[0]
        if change == "state":
            _state(store, "same", outcome="changed")
        elif change == "add":
            store.save(RunState("new", 2, execution=execution_record()))
        elif change == "delete":
            (store.run_dir("same") / "ticket.json").unlink()
        elif change == "ticket":
            store.save_ticket("same", {"title": "Changed title"})
        elif change == "journal":
            store.journal("same", "observed")
        else:
            items[0].archived = True
            profiles.save(items[0])
        response = client.get(f"/api/v1/jobs-page?offset=1&snapshot={first['snapshot']}")
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "job_snapshot_changed"
        assert _get(client)["snapshot"] != first["snapshot"]


def test_job_list_sorts_by_requested_column_before_paging(tmp_path):
    """The server orders every matched job by the chosen column, then pages."""
    _, _, stores, app = _fixture(tmp_path)
    _state(stores[1], "old", updated_at="2026-10-06T09:00:00+00:00")
    with TestClient(app) as client:
        _login(client)
        first = _get(client)["items"][0]
        assert (first["project_name"], first["run_id"]) == ("beta", "old")
        ascending = _get(client, "?sort=project&order=asc&limit=2")
        assert [row["project_name"] for row in ascending["items"]] == ["alpha", "alpha"]
        assert ascending["total"] == 4
        second = _get(client, "?sort=project&order=asc&limit=2&offset=2"
                      f"&snapshot={ascending['snapshot']}")
        assert [row["project_name"] for row in second["items"]] == ["beta", "beta"]
        descending = _get(client, "?sort=project&order=desc")["items"]
        assert [row["project_name"] for row in descending[:2]] == ["beta", "beta"]
        groups = [row["status_group"] for row in _get(client, "?sort=status")["items"]]
        assert groups == sorted(groups, key=["active", "waiting", "review", "terminal"].index)
        reverse = _get(client, "?sort=status&order=desc")["items"]
        assert [row["status_group"] for row in reverse] == groups[::-1]
        tickets = _get(client, "?sort=ticket")["items"]
        assert [(row["project_name"], row["run_id"]) for row in tickets[:2]] == [
            ("alpha", "same"), ("beta", "same")]
        assert _get(client, "?sort=activity&order=asc")["items"][-1]["run_id"] == "old"


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "limit=abc", "offset=-1",
                                    "q=%20", "q=" + "x" * 81,
                                    "status_group=bogus", "snapshot=no", "sort=bogus", "order=up"])
def test_invalid_job_queries_fail_closed(tmp_path, query):
    """Query trust boundaries reject ambiguous or invalid selection."""
    _, _, _, app = _fixture(tmp_path)
    with TestClient(app) as client:
        _login(client)
        assert client.get(f"/api/v1/jobs-page?{query}").status_code == 422
        assert client.get("/api/v1/jobs/not-an-id/same").status_code == 404


@pytest.mark.parametrize("file,content,code", [
    ("state.json", "SECRET_CORRUPT", "run_state_corrupt"),
    ("ticket.json", "{SECRET_CORRUPT", "job_evidence_corrupt"),
    ("ticket.json", '{"iid":2}', "job_evidence_corrupt"),
    ("ticket.json", '{"title":[]}', "job_evidence_corrupt"),
    ("ticket.json", '{"title":"a","title":"b"}', "job_evidence_corrupt"),
    ("ticket.json", '{"title":NaN}', "job_evidence_corrupt"),
    ("ticket.json", '{"title":"\\ud800"}', "job_evidence_corrupt"),
    pytest.param("ticket.json", '{"description":' + '[' * 20000 + '0' + ']' * 20000 + '}',
                 "job_evidence_corrupt", id="deep-json"),
    ("journal.jsonl", '{"event":"ok"}\nSECRET_CORRUPT', "run_journal_corrupt"),
    ("journal.jsonl", '[]\n', "run_journal_corrupt"),
    ("journal.jsonl", '{"event":"ok","ts":"invalid"}\n', "run_journal_corrupt"),
])
def test_corrupt_authorized_evidence_has_no_partial_totals_or_secrets(
        tmp_path, file, content, code):
    """Bad persisted sources reject page and detail without changing bytes."""
    _, items, stores, app = _fixture(tmp_path)
    path = stores[0].run_dir("same") / file
    path.write_text(content, encoding="utf-8")
    before = path.read_bytes()
    with TestClient(app, raise_server_exceptions=False) as client:
        _login(client)
        for endpoint in ("/api/v1/jobs-page", f"/api/v1/jobs/{items[0].project_id}/same"):
            response = client.get(endpoint)
            assert response.status_code == 503
            assert response.json() == {"detail": {"code": code}}
            assert "SECRET_CORRUPT" not in response.text and "total" not in response.text
    assert path.read_bytes() == before


@pytest.mark.parametrize("field,value", [("updated_at", "naive"), ("updated_at", 42),
                                        ("outcome", {}), ("mr_url", []),
                                        ("stage", []), ("question_comment_id", -1),
                                        ("schema_version", True), ("foreign_key", 1)])
def test_bad_state_metadata_is_typed(tmp_path, field, value):
    """Additional projected state fields have explicit validated types."""
    _, _, stores, app = _fixture(tmp_path)
    _state(stores[0], "same", **{field: value})
    with TestClient(app) as client:
        _login(client)
        assert client.get("/api/v1/jobs-page").status_code == 503


@pytest.mark.parametrize("url", ["javascript:alert(1)", "https://user:secret@forge/a",
                                 "https://forge:invalid/a", "https://forge/a?token=SECRET",
                                 "https://forge/a#SECRET", "https://forge/a\nSECRET",
                                 "https://forge\\evil/a", "http:///missing", "https://[bad/a"])
@pytest.mark.parametrize("source", ["ticket", "mr"])
def test_unsafe_urls_fail_closed_without_exposure(tmp_path, url, source):
    """Malformed and credential-bearing links never reach the browser."""
    _, _, stores, app = _fixture(tmp_path)
    if source == "ticket":
        stores[0].save_ticket("same", {"web_url": url})
    else:
        _state(stores[0], "same", mr_url=url)
    with TestClient(app) as client:
        _login(client)
        response = client.get("/api/v1/jobs-page")
        assert response.status_code == 503 and "SECRET" not in response.text


def test_source_mutation_during_read_is_rejected(tmp_path, monkeypatch):
    """Reinspection detects a change during the projection scan."""
    _, _, stores, app = _fixture(tmp_path)
    original = Path.read_bytes
    changed = False
    path = stores[0].run_dir("same") / "state.json"
    def mutate(self):
        nonlocal changed
        value = original(self)
        if self == path and not changed:
            changed = True
            data = json.loads(value)
            data["outcome"] = "new evidence"
            self.write_text(json.dumps(data), encoding="utf-8")
        return value
    monkeypatch.setattr(Path, "read_bytes", mutate)
    with TestClient(app) as client:
        _login(client)
        response = client.get("/api/v1/jobs-page")
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "job_snapshot_changed"


def test_overview_rejects_mutation_in_a_previously_read_project(tmp_path, monkeypatch):
    """Recheck the full authorized scope after reading every project."""
    _, items, stores, app = _fixture(tmp_path)
    (_, first), (_, second) = sorted(zip(items, stores, strict=True),
                                     key=lambda pair: pair[0].project_id)
    trigger_path = second.run_dir("same") / "state.json"
    read_bytes = Path.read_bytes
    changed = False

    def mutate(self):
        nonlocal changed
        value = read_bytes(self)
        if self == trigger_path and not changed:
            changed = True
            _state(first, "same", outcome="new evidence")
        return value

    monkeypatch.setattr(Path, "read_bytes", mutate)
    with TestClient(app) as client:
        _login(client)
        response = client.get("/api/v1/jobs-page?overview=true")
        assert response.status_code == 409
        assert response.json() == {"detail": {"code": "job_snapshot_changed"}}


@pytest.mark.parametrize("platform,anchor", [("gitlab", "#note_7"),
                                            ("github", "#issuecomment-7"),
                                            ("gitea", "#issuecomment-7"), ("", "issues/1")])
def test_wait_locations_respect_forge_and_reads_launch_no_commands(
        tmp_path, monkeypatch, platform, anchor):
    """Comment locations use forge evidence and all reads avoid subprocesses."""
    profiles, items, stores, app = _fixture(tmp_path)
    items[0].platform = platform
    profiles.save(items[0])
    _state(stores[0], "same", lifecycle="parked-clarification", question_comment_id=7,
           parked_at="2026-10-05T11:59:00Z")
    stores[0].journal("same", "parked", questions="Real persisted question")
    def prohibited(*args, **kwargs):
        pytest.fail("job read attempted an external command")
    monkeypatch.setattr(subprocess, "run", prohibited)
    monkeypatch.setattr(subprocess, "Popen", prohibited)
    with TestClient(app) as client:
        _login(client)
        assert _get(client)["total"] == 4
        row = client.get(f"/api/v1/jobs/{items[0].project_id}/same").json()["job"]
        assert row["waiting"]["evidence_url"].endswith(anchor)
        assert row["waiting"]["source"] == "journal:parked"


def test_all_lifecycle_groups_exact_stage_review_and_redaction(tmp_path):
    """Grouping is lifecycle-based and retains exact state/evidence semantics."""
    _, items, stores, app = _fixture(tmp_path)
    lifecycles = {"working": "active", "publishing": "active", "handoff-pending": "waiting",
                  "parked-clarification": "waiting", "awaiting-approval": "waiting",
                  "in-review": "review", "done": "terminal", "failed": "terminal",
                  "cancelled": "terminal", "stale": "terminal", "handed-off": "terminal"}
    for lifecycle in lifecycles:
        stores[0].save(RunState(lifecycle, 3, lifecycle=lifecycle, stage="publishing",
                                outcome="Authorization: opaque ACCESS_TOKEN=hide Bearer hidden",
            execution=execution_record()))
    _state(stores[0], "in-review", mr_url="https://forge.example/org/repo/pulls/3")
    with TestClient(app) as client:
        _login(client)
        rows = {row["run_id"]: row for row in _get(client, "?limit=all")["items"]}
        for lifecycle, group in lifecycles.items():
            row = rows[lifecycle]
            assert row["lifecycle"] == lifecycle and row["status_group"] == group
            assert row["stage"] == "publishing"
            assert all(secret not in row["outcome"] for secret in ("opaque", "hide", "hidden"))
        assert rows["in-review"]["waiting"]["next_action"] == "review_draft_on_forge"
        assert rows["failed"]["waiting"]["next_action"] is None
        assert client.get(f"/api/v1/jobs/{items[0].project_id}/not-present").status_code == 404


def test_unreadable_source_and_orphan_run_are_not_empty_success(tmp_path, monkeypatch):
    """IO failures and directories without state cannot disappear from totals."""
    _, _, stores, app = _fixture(tmp_path)
    original = Path.read_bytes
    path = stores[0].run_dir("same") / "state.json"
    def denied(self):
        if self == path:
            raise PermissionError("SECRET_HOST_PATH")
        return original(self)
    with TestClient(app) as client:
        _login(client)
        with monkeypatch.context() as patch:
            patch.setattr(Path, "read_bytes", denied)
            response = client.get("/api/v1/jobs-page")
            assert response.status_code == 503 and "SECRET_HOST_PATH" not in response.text
        stores[0].run_dir("orphan").mkdir()
        assert client.get("/api/v1/jobs-page").json() == {
            "detail": {"code": "run_state_corrupt"}}


def test_empty_project_and_absent_default_state_root(tmp_path):
    """No persisted runs is a complete empty collection, including archived history."""
    profiles = ProfileStore(tmp_path / "home")
    item = profiles.create("empty")
    item.archived = True
    profiles.save(item)
    with TestClient(create_app(profiles.home)) as client:
        _login(client)
        page = _get(client)
        assert page["items"] == [] and page["total"] == 0 and page["complete"] is True
        assert page["counts"] == {}
        assert not profiles.default_store_root("empty").exists()


def test_free_text_masks_entire_quoted_and_authorization_credentials(tmp_path):
    """Redaction consumes full credential values before exposing title or outcome."""
    _, items, stores, app = _fixture(tmp_path)
    stores[0].save_ticket("same", {"title": 'Actual title password="two word secret"'})
    _state(stores[0], "same", outcome="Authorization: Bearer opaquevalue; API_KEY='secret phrase'")
    with TestClient(app) as client:
        _login(client)
        response = client.get(f"/api/v1/jobs/{items[0].project_id}/same")
        assert response.status_code == 200
        assert all(secret not in response.text for secret in
                   ("two word secret", "word secret", "opaquevalue", "secret phrase", "phrase"))
        assert response.json()["job"]["ticket_title"].startswith("Actual title")


def test_stale_parked_questions_are_unknown_for_new_wait(tmp_path):
    """A historical question cannot become an action for a newer parked round."""
    _, items, stores, app = _fixture(tmp_path)
    _state(stores[0], "same", lifecycle="parked-clarification", question_comment_id=7,
           parked_at="2026-10-05T12:00:00Z")
    stores[0].journal("same", "parked", ts="2026-10-05T11:00:00Z", questions="Old question")
    with TestClient(app) as client:
        _login(client)
        row = client.get(f"/api/v1/jobs/{items[0].project_id}/same").json()["job"]
        assert row["waiting"]["availability"] == "unknown"
        assert row["waiting"]["reason"] is None and row["waiting"]["next_action"] is None


def test_broken_runs_root_symlink_fails_closed(tmp_path, monkeypatch):
    """A missing symlink target is corrupt evidence, not an empty legacy root."""
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("empty")
    root = profiles.default_store_root("empty") / "runs"
    original = Path.is_symlink
    def linked(self):
        return self == root or original(self)
    monkeypatch.setattr(Path, "is_symlink", linked)
    with TestClient(create_app(profiles.home)) as client:
        _login(client)
        response = client.get("/api/v1/jobs-page")
        assert response.status_code == 503


@pytest.mark.parametrize("payload", [b"\xff", pytest.param(
    b'{"name":"alpha","description":' + b'[' * 20000 + b'0' + b']' * 20000 + b'}',
    id="deep-profile")])
@pytest.mark.parametrize("role", ["admin", "developer"])
def test_corrupt_profile_decoding_is_typed_on_global_project_and_direct_reads(
        tmp_path, payload, role):
    """Every job scope converts malformed profile decoding to a safe typed error."""
    profiles, items, _, app = _fixture(tmp_path)
    if role == "developer":
        dev = app.state.web_store.create_user("dev", "longer-password", "developer")
        app.state.web_store.set_memberships(dev["id"], ["alpha"])
    with TestClient(app, raise_server_exceptions=False) as client:
        _login(client) if role == "admin" else _login(client, "dev", "longer-password")
        path = profiles.profile_dir("alpha") / "profile.json"
        path.write_bytes(payload)
        for endpoint in ("/api/v1/jobs-page",
                         f"/api/v1/jobs-page?project_id={items[0].project_id}",
                         f"/api/v1/jobs/{items[0].project_id}/same"):
            response = client.get(endpoint)
            assert response.status_code == 503
            assert response.json() == {"detail": {"code": "project_corrupt"}}
        assert path.read_bytes() == payload


def test_job_preparation_projection_is_closed_and_rejects_false_success(tmp_path):
    """Jobs expose authoritative outcomes without source/policy or false success."""
    from adore.preparation import resolve_plan

    from tests.test_preparation import SourceRunner, recipe_config

    _, items, stores, app = _fixture(tmp_path)
    plan = resolve_plan(recipe_config(), runner=SourceRunner())
    execution = {"plan": plan, "resource": {"container_id": "c" * 64,
        "image_id": "sha256:" + "d" * 64}, "status": "running", "attempts": 1,
        "steps": [{"index": 0, "name": plan["steps"][0]["name"],
            "started_at": "2026-10-07T10:00:00Z", "finished_at": "2026-10-07T10:00:01Z",
            "exit_code": 0, "timed_out": False, "cancelled": False}],
        "history": [], "reprepare": False}
    _state(stores[0], "same", execution=execution)
    url = f"/api/v1/jobs/{items[0].project_id}/same"
    with TestClient(app) as client:
        _login(client)
        response = client.get(url)
        assert response.status_code == 200, response.text
        projected = response.json()["job"]["preparation"]
        assert projected["image"] == "project:1" and projected["status"] == "running"
        assert set(projected) == {"status", "attempts", "image", "fingerprint", "steps"}
        assert "uv sync" not in response.text and '"policy"' not in response.text
        execution["status"] = "success"  # Missing the second step cannot claim success.
        _state(stores[0], "same", execution=execution)
        assert client.get(url).status_code == 503


@pytest.mark.parametrize("unit", ["x", "a.", "a-", "a+", "token", "token\\", "eyJabcdefgh-"])
def test_redact_text_stays_linear_on_long_word_runs(unit):
    """Long identifier, dotted or key-like runs are redacted without a quadratic scan."""
    text = unit * (200_000 // len(unit)) + " token=abc123"
    started = time.monotonic()
    redacted = redact_text(text)
    assert time.monotonic() - started < 1.0
    assert redacted.endswith(" token=[REDACTED]")


@pytest.mark.parametrize(
    ("raw", "secret"),
    [
        ("clone https://oauth2:glpat-abcdefghij1234567890@gitlab.example/x.git",
         "glpat-abcdefghij1234567890"),
        ("remote https://user:hunter2@host/repo", "hunter2"),
        ("using ghp_abcdefghijklmnopqrstuvwxyz0123456789 now",
         "ghp_abcdefghijklmnopqrstuvwxyz0123456789"),
        ("found glpat-AbCdEfGhIjKlMnOpQrSt in a log", "glpat-AbCdEfGhIjKlMnOpQrSt"),
        ("github_pat_11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyz", "11ABCDEFG0123456789"),
        ("provider refused sk-example-0000000000000000000000 as invalid",
         "sk-example-0000000000000000000000"),
        ("env: eyJhbGciOiJub25lIn0.eyJzdWIiOiJ0ZXN0In0.c2lnbmF0dXJl", "c2lnbmF0dXJl"),
        ("> Authorization: token 0123456789abcdef4567", "0123456789abcdef4567"),
        ('"X-Authorization": "ApiKey opaque-value"', "opaque-value"),
        ('"Authorization": "Digest opaque-value"', "opaque-value"),
        (r'{\"password\": \"two words\", \"a\": 1}', "words"),
    ],
)
def test_redact_text_masks_url_credentials_and_forge_tokens(raw, secret):
    """Credentials in remote URLs and well-known forge tokens never reach the page."""
    redacted = redact_text(raw)
    assert secret not in redacted and "[REDACTED]" in redacted


def test_job_detail_shows_saved_launches_and_frozen_active_time(tmp_path):
    """Counters and current limits remain available independently of statistics."""
    _, items, stores, app = _fixture(tmp_path)
    _state(stores[0], "same", lifecycle="parked-clarification", iterations=9,
           active_started_at="2026-10-05T09:58:30+00:00", updated_at="2026-10-05T10:00:00+00:00")
    with TestClient(app) as client:
        _login(client)
        response = client.get(f"/api/v1/jobs/{items[0].project_id}/same")
        assert response.status_code == 200, response.text
        budget = response.json()["job"]["budget"]
        assert budget["launches"] == 9 and budget["max_launches"] == 40
        assert budget["active_seconds"] == 90 and budget["max_active_seconds"] == 28800
        assert budget["availability"] == "observed" and budget["reason"] is None
        assert set(budget) == {"launches", "max_launches", "active_seconds",
                               "max_active_seconds", "config_revision", "availability", "reason"}


@pytest.mark.parametrize("corruption", ["counter", "clock"])
def test_job_budget_detail_refuses_corrupt_evidence(tmp_path, corruption):
    """Corrupt saved work never becomes guessed zero consumption."""
    _, items, stores, app = _fixture(tmp_path)
    _state(stores[0], "same", **({"iterations": True} if corruption == "counter"
                                else {"active_started_at": "bad"}))
    with TestClient(app) as client:
        _login(client)
        response = client.get(f"/api/v1/jobs/{items[0].project_id}/same")
        assert response.status_code == 503, response.text


@pytest.mark.parametrize("config_state", [
    "missing", "syntax", "derived-type", "budget-value", "bytes",
])
def test_job_details_preserve_recovery_and_consumption_without_current_limits(
    tmp_path, config_state,
):
    """Unavailable limits never erase valid saved evidence or recovery revision."""
    from hashlib import sha256

    profiles, items, stores, app = _fixture(tmp_path)
    _state(stores[0], "same", lifecycle="failed", iterations=9,
           outcome="BUDGET_EXHAUSTED: iteration budget reached (9/9)",
           active_started_at="2026-10-05T09:58:30+00:00", updated_at="2026-10-05T10:00:00+00:00")
    path = profiles.config_path("alpha")
    if config_state == "missing":
        path.unlink()
    elif config_state == "bytes":
        path.write_bytes(b"\xff\xfe")
    else:
        text = {"syntax": "[broken", "derived-type": "[agent]\nname = 1\n",
                "budget-value": "[budgets]\nmax_iterations = -1\n"}[config_state]
        path.write_text(text, encoding="utf-8")
    state_path = stores[0].run_dir("same") / "state.json"
    original = state_path.read_bytes()
    with TestClient(app, raise_server_exceptions=False) as client:
        _login(client)
        response = client.get(f"/api/v1/jobs/{items[0].project_id}/same")
        assert response.status_code == 200, response.text
        job = response.json()["job"]
        assert job["lifecycle"] == "failed"
        assert job["state_revision"] == sha256(original).hexdigest()
        budget = job["budget"]
        assert budget["launches"] == 9 and budget["active_seconds"] == 90
        assert budget["availability"] == "unavailable"
        expected_reason = "config_missing" if config_state == "missing" else "config_corrupt"
        assert budget["reason"] == expected_reason
        assert budget["max_launches"] is None and budget["max_active_seconds"] is None
        assert budget["config_revision"] is None
    assert state_path.read_bytes() == original


def test_job_budget_configuration_race_refuses_an_unbound_observation(tmp_path, monkeypatch):
    """Config replacement during a detail read remains a 409, not unknown limits."""
    profiles, items, _, app = _fixture(tmp_path)
    selected = profiles.config_path("alpha")
    original = Path.read_bytes
    calls = 0

    def changing(path):
        """Replace only the second selected-config byte read in this isolated fixture."""
        nonlocal calls
        if path == selected:
            calls += 1
            if calls == 2:
                path.write_bytes(original(path) + b"\n# concurrent configuration write\n")
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", changing)
    with TestClient(app) as client:
        _login(client)
        result = client.get(f"/api/v1/jobs/{items[0].project_id}/same")
        assert result.status_code == 409, result.text
        assert result.json()["detail"]["code"] == "job_snapshot_changed"


def _executor_archive(store, run_id="same"):
    """Create a realistic immutable archive with hostile transcript fields."""
    archive = store.run_dir(run_id) / "io" / "archive" / "build-attempt-1-attempt1"
    archive.mkdir(parents=True)
    (archive / "meta.json").write_text(json.dumps({
        "created_at": "2026-11-05T10:12:34+00:00", "archive_stem": "build-attempt-1",
        "exit_code": 1, "timed_out": False, "argv": ["PRIVATE_CONFIG"],
        "timeout": 300, "output_file_present": True, "stderr_file_present": True}))
    records = [{"type": "response", "command": "prompt", "success": False,
                "error": "401 invalid_api_key PRIVATE_KEY"},
               {"type": "message_end", "message": {"role": "assistant",
                "content": [{"type": "thinking", "thinking": "PRIVATE_REASONING"},
                            {"type": "text", "text": "PRIVATE_CONFIG"}],
                "usage": {"cost": 12.34}}},
               {"type": "agent_settled", "aborted": False}]
    (archive / "output.jsonl").write_text("".join(json.dumps(row)+"\n" for row in records))
    (archive / "stderr.log").write_text("Error: ENOENT PRIVATE_PATH\nBearer PRIVATE_KEY\n")
    _state(store, run_id, iterations=1)
    reference = record_diagnostics(store.run_dir(run_id), run_id, 1, "build", GateRun(
        exit_code=1, diagnostics={"stdout": "ModuleNotFoundError: No module named 'yaml'\n"
                                 "pytest: 1 failed, 2 passed\ndiagnostic: credential",
                                 "stderr": "ModuleNotFoundError: No module named 'yaml'"}))
    store.journal(run_id, "executor-artifacts", context="build", artifacts=[str(archive)],
                  diagnostics=reference)
    return archive


def test_executor_output_is_scoped_operational_and_never_a_transcript(tmp_path):
    """Latest archive projects safe facts equally for Admin and scoped Developer."""
    _, items, stores, app = _fixture(tmp_path)
    _executor_archive(stores[0])
    web = app.state.web_store
    developer = web.create_user("reader", "test-password", "developer")
    web.set_memberships(developer["id"], ["alpha"])
    with TestClient(app) as client:
        for user, password in (("admin", "admin"), ("reader", "test-password")):
            _login(client, user, password)
            response = client.get(f"/api/v1/jobs/{items[0].project_id}/same/executor-output")
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["availability"] == "observed"
            assert body["attempt"] == 1 and body["stage"] == "build"
            assert body["recorded_at"] and body["in_progress"] is False
            assert body["exit_code"] == 1 and body["timed_out"] is False
            assert "ModuleNotFoundError: No module named 'yaml'" in body["stdout"]
            assert "pytest: 1 failed, 2 passed" in body["stdout"]
            assert "ModuleNotFoundError" in body["stderr"]
            assert "PRIVATE_" not in response.text and "12.34" not in response.text
        url = f"/api/v1/jobs/{items[1].project_id}/same/executor-output"
        assert client.get(url).status_code == 404
        web.set_memberships(developer["id"], [])
        url = f"/api/v1/jobs/{items[0].project_id}/same/executor-output"
        assert client.get(url).status_code == 404


@pytest.mark.parametrize("mutation", ["path", "json", "utf8", "oversize", "meta", "link",
                                      "identity", "context", "schema", "content", "attempt"])
def test_executor_output_refuses_corrupt_and_foreign_sources(tmp_path, mutation):
    """Untrusted IO cannot select foreign paths or leak malformed source bytes."""
    _, items, stores, app = _fixture(tmp_path)
    archive = _executor_archive(stores[0])
    event = stores[0].read_journal("same")[-1]
    reference = event["diagnostics"]
    path = stores[0].run_dir("same") / "executor-diagnostics" / reference["file"]
    if mutation == "path":
        reference["file"] = "../state.json"
        stores[0].journal("same", "executor-artifacts", context="build", artifacts=[str(archive)],
                          diagnostics=reference)
    elif mutation == "json":
        path.write_text('{"PRIVATE_SECRET":')
    elif mutation == "utf8":
        path.write_bytes(b"\xffPRIVATE_SECRET")
    elif mutation == "oversize":
        path.write_bytes(b"x" * (150 * 1024 + 1))
    elif mutation in {"meta", "identity", "context", "schema", "content", "attempt"}:
        value = json.loads(path.read_text())
        key, invalid = {"meta": ("exit_code", True), "identity": ("run_id", "foreign"),
                        "context": ("context", "frame"), "schema": ("schema", 2),
                        "content": ("stdout", "ModuleNotFoundError: No module named "
                                    "'ghp_ABCDEFGHIJKLMNOPQRST'"),
                        "attempt": ("attempt", 2)}[mutation]
        value[key] = invalid
        path.write_text(json.dumps(value))
        from hashlib import sha256
        reference["sha256"] = sha256(path.read_bytes()).hexdigest()
        stores[0].journal("same", "executor-artifacts", context="build", artifacts=[str(archive)],
                          diagnostics=reference)
    else:
        path.unlink()
        path.hardlink_to(archive / "output.jsonl")
    with TestClient(app) as client:
        _login(client)
        response = client.get(f"/api/v1/jobs/{items[0].project_id}/same/executor-output")
        assert response.status_code == 503
        assert response.json() == {"detail": {"code": "job_evidence_corrupt"}}


def test_executor_output_read_conflict_is_recoverable(tmp_path):
    """Concurrent journal appends refuse a read, then a fresh read succeeds."""
    from adore.web import executor_evidence
    _, items, stores, app = _fixture(tmp_path)
    _executor_archive(stores[0])
    _state(stores[0], "same", iterations=2, stage="validate")
    original = executor_evidence._read
    changed = False

    def append_during_read(path, limit):
        """Append one valid event between the two integrity reads."""
        nonlocal changed
        raw = original(path, limit)
        if path == stores[0].run_dir("same") / "journal.jsonl" and not changed:
            changed = True
            stores[0].journal("same", "stage-launch", stage="validate", attempt=1)
        return raw

    with TestClient(app) as client:
        _login(client)
        url = f"/api/v1/jobs/{items[0].project_id}/same/executor-output"
        with patch.object(executor_evidence, "_read", append_during_read):
            conflict = client.get(url)
        assert conflict.status_code == 409
        assert conflict.json() == {"detail": {"code": "job_snapshot_changed"}}
        response = client.get(url)
        assert response.status_code == 200
        assert response.json()["in_progress"] is True
        assert response.json()["attempt"] == 1
        assert response.json()["stage"] == "build"


def test_executor_output_missing_and_latest_only(tmp_path):
    """No archive is explicit and a missing latest archive never shows an older one."""
    _, items, stores, app = _fixture(tmp_path)
    with TestClient(app) as client:
        _login(client)
        url = f"/api/v1/jobs/{items[0].project_id}/same/executor-output"
        assert client.get(url).json()["availability"] == "missing"
        archive = _executor_archive(stores[0])
        reference = stores[0].read_journal("same")[-1]["diagnostics"]
        snapshot = stores[0].run_dir("same") / "executor-diagnostics" / reference["file"]
        snapshot.unlink()
        assert client.get(url).json()["availability"] == "missing"
        # Old archives do not prove safe capture, even with plausible redacted filenames.
        stores[0].journal("same", "executor-artifacts", context="build", artifacts=[str(archive)])
        assert client.get(url).json()["availability"] == "missing"
        (archive / "output.jsonl").write_bytes(b"PRIVATE_CORRUPT_RAW\xff")
        assert client.get(url).json()["availability"] == "missing"


def test_event_stage_comes_from_recorded_context_and_transition_only(tmp_path):
    """Do not infer historical stage from current job state or unrelated context."""
    _, items, stores, app = _fixture(tmp_path)
    store = stores[0]
    for name, detail in [("usage", {"context": "build"}),
                         ("executor-artifacts", {"context": "validate"}),
                         ("stage-advanced", {"previous": "frame", "current": "build"}),
                         ("ticket-content-refreshed", {"context": "approval"})]:
        store.journal("same", name, **detail)
    with TestClient(app) as client:
        _login(client)
        job = client.get(f"/api/v1/jobs/{items[0].project_id}/same").json()["job"]
        assert [row["stage"] for row in job["timeline"]] == ["build", "validate", "build", None]


@pytest.mark.parametrize("workflow", ["direct", "aegis"])
def test_a_reviewed_job_stays_readable(tmp_path, workflow):
    """The launch of an AI review is its own entry, and no implementation attempt of the job."""
    _, items, stores, app = _fixture(tmp_path)
    store = stores[0]
    archive = _executor_archive(store)
    verifier = archive.with_name("verify-attempt-1-attempt1")
    verifier.mkdir()
    for name in ("output.jsonl", "stderr.log", "meta.json"):
        (verifier / name).write_text((archive / name).read_text().replace(
            "build-attempt-1", "verify-attempt-1"))
    _state(store, "same", workflow=workflow, stage="done", iterations=3)
    store.journal("same", "stage-launch", stage="build", attempt=2, task=None)
    store.journal("same", "stage-launch", stage="verify", attempt=1, task=None)
    store.journal("same", "usage", context="verify", tokens_in=1, tokens_out=1, cost_usd=0)
    store.journal("same", "executor-artifacts", context="verify", artifacts=[str(verifier)],
                  diagnostics=record_diagnostics(store.run_dir("same"), "same", 3, "verify",
                                                 GateRun(exit_code=0, diagnostics={
                                                     "stdout": "RPC completed", "stderr": ""})))
    store.journal("same", "verification-result", result="pass", round=0)
    base = f"/api/v1/jobs/{items[0].project_id}/same"
    with TestClient(app) as client:
        _login(client)
        assert client.get("/api/v1/jobs-page").status_code == 200
        response = client.get(base)
        assert response.status_code == 200, response.text
        job = response.json()["job"]
        assert job.get("direct") == ({"attempt": 2} if workflow == "direct" else None)
        assert [(row["event"], row["stage"], row["attempt"]) for row in job["timeline"]][1:] == [
            ("stage-launch", "build", 2), ("stage-launch", "verify", 1), ("usage", None, None),
            ("executor-artifacts", None, None), ("verification-result", None, None)]
        output = client.get(base + "/executor-output").json()
        assert (output["availability"], output["stage"], output["attempt"]) == (
            "observed", None, 3)
        listed = client.get(base + "/sessions")
        assert listed.status_code == 200, listed.text
        assert {(item["id"], item["stage"]) for item in listed.json()["sessions"]} == {
            (archive.name, "build"), (verifier.name, "verify")}


@pytest.mark.parametrize("name,detail", [
    ("usage", {"context": []}), ("usage", {"context": "invalid-stage"}),
    ("stage-advanced", {"current": {}}),
])
def test_event_stage_context_corruption_fails_closed(tmp_path, name, detail):
    """Stage aliases remain untrusted persisted input with typed refusal."""
    _, _, stores, app = _fixture(tmp_path)
    stores[0].journal("same", name, **detail)
    with TestClient(app) as client:
        _login(client)
        response = client.get("/api/v1/jobs-page")
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "run_journal_corrupt"


@pytest.mark.parametrize("role", ["admin", "developer"])
def test_job_instruction_api_is_authorized_literal_and_no_store(tmp_path, role):
    """Working jobs accept literal instructions even before a live session exists."""
    from adore.instructions import InstructionInbox

    _, items, stores, app = _fixture(tmp_path)
    if role == "developer":
        dev = app.state.web_store.create_user("dev", "longer-password", "developer")
        app.state.web_store.set_memberships(dev["id"], ["alpha"])
    with TestClient(app) as client:
        _login(client) if role == "admin" else _login(client, "dev", "longer-password")
        csrf = client.get("/api/v1/me").json()["csrf"]
        path = f"/api/v1/jobs/{items[0].project_id}/same/instructions"
        text = "  password=SYNTHETIC\n<script>$text🙂</script>\n"
        result = client.post(
            path, json={"text": text, "mode": "now"}, headers={"x-csrf-token": csrf}
        )
        assert result.status_code == 200, result.text
        assert result.headers["cache-control"] == "no-store"
        data = result.json()
        assert (data["project_id"], data["run_id"]) == (items[0].project_id, "same")
        assert data["instruction"]["text"] == text
        assert data["instruction"]["delivery"] is None
        rows = client.get(path)
        assert rows.headers["cache-control"] == "no-store"
        assert rows.json()["instructions"] == [data["instruction"]]
        assert client.post(path, json={"text": "no CSRF", "mode": "now"}).status_code == 403
        if role == "developer":
            other = path.replace(items[0].project_id, items[1].project_id)
            assert (
                client.post(
                    other,
                    json={"text": "no grant", "mode": "after"},
                    headers={"x-csrf-token": csrf},
                ).status_code
                == 404
            )
            assert not InstructionInbox(stores[1].run_dir("same")).read()[0]
        box = InstructionInbox(stores[0].run_dir("same"))
        box.acknowledge(data["instruction"]["id"], "steer")
        assert client.get(path).json()["instructions"][0]["delivery"]["how"] == "steer"


@pytest.mark.parametrize(
    "body",
    [
        {"text": "", "mode": "now"},
        {"text": "x" * 4001, "mode": "now"},
        {"text": "a\0b", "mode": "after"},
        {"text": 3, "mode": "now"},
        {"text": "valid", "mode": "invalid"},
        {"text": "valid", "mode": "now", "extra": 1},
    ],
)
def test_job_instruction_api_refuses_invalid_input_without_writes(tmp_path, body):
    """Strict request boundaries refuse bad instruction text and shape."""
    from adore.instructions import InstructionInbox

    _, items, stores, app = _fixture(tmp_path)
    with TestClient(app) as client:
        _login(client)
        csrf = client.get("/api/v1/me").json()["csrf"]
        response = client.post(
            f"/api/v1/jobs/{items[0].project_id}/same/instructions",
            json=body,
            headers={"x-csrf-token": csrf},
        )
        assert response.status_code == 422, response.text
    assert InstructionInbox(stores[0].run_dir("same")).read() == ([], [])


@pytest.mark.parametrize(
    "lifecycle", ["done", "cancelled", "parked-clarification", "handoff-pending"]
)
def test_job_instruction_api_refuses_nonworking_job(tmp_path, lifecycle):
    """Saved lifecycle decides whether an instruction can enter the inbox."""
    _, items, stores, app = _fixture(tmp_path)
    _state(stores[0], "same", lifecycle=lifecycle)
    with TestClient(app) as client:
        path = f"/api/v1/jobs/{items[0].project_id}/same/instructions"
        assert client.post(path, json={"text": "valid", "mode": "now"}).status_code == 401
        _login(client)
        csrf = client.get("/api/v1/me").json()["csrf"]
        response = client.post(
            path, json={"text": "valid", "mode": "now"}, headers={"x-csrf-token": csrf}
        )
        assert (
            response.status_code == 409 and response.json()["detail"]["code"] == "job_not_working"
        )


def test_summary_journal_validation(tmp_path):
    """Collections validate even hidden events without returning a timeline."""
    profiles, items, stores, _ = _fixture(tmp_path)
    stores[0].journal("same", "usage", context="build")
    summaries, _ = read_jobs(profiles, items)
    overview, _, _ = read_overview_jobs(profiles, items)
    for row in summaries + overview:
        assert "timeline" not in row and "direct" not in row
    detail, _ = read_jobs(profiles, items[:1], run_id="same")
    assert [event["stage"] for event in detail[0]["timeline"]] == ["build"]
    stores[0].journal("same", "usage", context="invalid-stage")
    for reader in (read_jobs, read_overview_jobs):
        with pytest.raises(JobReadError) as error:
            reader(profiles, items)
        assert error.value.code == "run_journal_corrupt"
