"""The diagnosis of a failed job over the web API."""

import json

from adore.diagnosis import begin_diagnosis, close_diagnosis, read_diagnosis
from adore.web.app import _config_from_bytes
from fastapi.testclient import TestClient
import pytest

from tests.diagnosis_fakes import ANSWER, CODE, FAILED_AT, SECRET
from tests.test_web_jobs import _fixture, _login, _state

MARKUP = '<img src=x onerror=alert(1)> [open](javascript:alert(1))'


class Site:
    """Two projects whose job `same` failed, and the signed-in client of one user."""

    def __init__(self, tmp_path, *, enabled=True):
        self.profiles, self.items, self.stores, self.app = _fixture(tmp_path)
        for item, store in zip(self.items, self.stores, strict=True):
            path = self.profiles.config_path(item.name)
            head, section, tail = path.read_text("utf-8").partition("[diagnosis]\nenabled = false")
            assert section
            path.write_text(f"{head}[diagnosis]\nenabled = {str(enabled).lower()}{tail}", "utf-8")
            _state(store, "same", lifecycle="failed", outcome=f"{CODE}: the limit is reached")
            store.journal("same", "immediate-failure", ts=FAILED_AT, code=CODE, evidence="limit")
        self.config = _config_from_bytes(self.profiles.config_path("alpha").read_bytes())
        self.client = TestClient(self.app)

    def login(self, role="admin", projects=("alpha",)):
        """Sign in and send the CSRF token with every later request."""
        if role == "developer":
            user = self.app.state.web_store.create_user("dev", "longer-password", "developer")
            self.app.state.web_store.set_memberships(user["id"], list(projects))
            _login(self.client, "dev", "longer-password")
        else:
            _login(self.client)
        self.client.headers["x-csrf-token"] = self.client.get("/api/v1/me").json()["csrf"]
        return self

    def path(self, index=0, run_id="same"):
        return f"/api/v1/jobs/{self.items[index].project_id}/{run_id}/diagnosis"

    def save(self, **changes):
        """Save a finished diagnosis of the current failure."""
        assert begin_diagnosis(self.config, self.stores[0], "same")
        record = {**read_diagnosis(self.stores[0], "same"), "status": "completed",
                  "answer": ANSWER, **changes}
        assert self.stores[0].save_diagnosis("same", record)
        return record


@pytest.fixture
def site(tmp_path):
    """The two projects with the switch on."""
    return Site(tmp_path)


def refusal(response):
    return response.status_code, response.json()["detail"]["code"]


@pytest.mark.parametrize("role", ["admin", "developer"])
def test_a_member_reads_and_requests_a_diagnosis(site, role):
    """The same users who may use Retry; the request is saved for the worker and audited."""
    site.login(role)
    empty = site.client.get(site.path())
    assert empty.status_code == 200 and empty.headers["cache-control"] == "no-store"
    assert empty.json() == {"project_id": site.items[0].project_id, "run_id": "same",
                            "can_start": True, "diagnosis": None}
    asked = site.client.post(site.path())
    assert asked.status_code == 200, asked.text
    assert asked.headers["cache-control"] == "no-store"
    assert asked.json() == site.client.get(site.path()).json()
    view = asked.json()
    assert view["can_start"] is False
    assert (view["diagnosis"]["status"], view["diagnosis"]["current"]) == ("requested", True)
    assert view["diagnosis"]["failure"] == {"at": FAILED_AT, "code": CODE}
    assert read_diagnosis(site.stores[0], "same")["status"] == "requested"
    [event] = [row for row in site.app.state.web_store.recent_audit()
               if row["action"] == "diagnosis-requested"]
    assert (event["project"], event["resource_type"], event["resource_id"]) == (
        "alpha", "job", "same")


def test_a_result_is_returned_as_checked_text(site):
    """Only the known fields leave the server; markup stays the text it is."""
    record = site.save(answer={**ANSWER, "cause": MARKUP})
    view = site.login().client.get(site.path()).json()
    assert view["can_start"] is True
    assert view["diagnosis"] == {
        **{name: record[name] for name in (
            "status", "reason", "failure", "created_at", "model", "answer")},
        "current": True}
    assert view["diagnosis"]["answer"]["cause"] == MARKUP


@pytest.mark.parametrize("lifecycle", ["working", "failed"])
def test_a_diagnosis_of_an_earlier_failure_says_so(site, lifecycle):
    """After a Retry the old result stays readable and is not taken for a current one."""
    site.save()
    site.stores[0].journal("same", "operator-retry")
    _state(site.stores[0], "same", lifecycle=lifecycle,
           outcome="" if lifecycle == "working" else "VERIFY: tests fail")
    if lifecycle == "failed":
        site.stores[0].journal("same", "stage-failed", ts="2027-01-01T00:00:00Z", code="VERIFY")
    view = site.login().client.get(site.path()).json()
    assert view["diagnosis"]["current"] is False
    assert view["diagnosis"]["status"] == "completed"
    assert view["can_start"] is (lifecycle == "failed")


def test_a_user_without_the_project_can_neither_read_nor_start(site):
    """The answer is the same as for a project that does not exist."""
    site.save()
    site.login("developer", projects=("beta",))
    before = site.stores[0].diagnosis_path("same").read_bytes()
    for call in (site.client.get, site.client.post):
        response = call(site.path())
        assert refusal(response) == (404, "project_not_found")
        assert ANSWER["cause"] not in response.text
    assert site.stores[0].diagnosis_path("same").read_bytes() == before


def test_a_request_needs_a_session_and_its_token(site):
    """Nobody and another site's page start nothing."""
    assert site.client.get(site.path()).status_code == 401
    assert site.client.post(site.path()).status_code == 401
    site.login()
    del site.client.headers["x-csrf-token"]
    assert site.client.post(site.path()).status_code == 403
    assert read_diagnosis(site.stores[0], "same") is None


@pytest.mark.parametrize(("case", "expected"), [
    ("switched-off", (409, "diagnosis_disabled")),
    ("not-failed", (409, "diagnosis_no_failure")),
    ("running", (409, "diagnosis_active")),
    ("requested", (409, "diagnosis_active")),
    ("archived", (409, "project_archived")),
    ("unknown-job", (404, "run_not_found")),
    ("unsafe-job", (404, "run_not_found")),
])
def test_a_request_that_cannot_start_is_refused(tmp_path, case, expected):
    """The refusal has its own code and saves nothing."""
    site = Site(tmp_path, enabled=case != "switched-off")
    path = site.path()
    if case == "not-failed":
        _state(site.stores[0], "same", lifecycle="working", outcome="")
    elif case == "running":
        begin_diagnosis(site.config, site.stores[0], "same")
    elif case == "archived":
        profile = site.profiles.profile_dir("alpha") / "profile.json"
        profile.write_text(json.dumps(json.loads(profile.read_text("utf-8")) | {"archived": True}),
                           encoding="utf-8")
    elif case.endswith("-job"):
        path = site.path(run_id={"unknown-job": "other", "unsafe-job": "a$b"}[case])
    site.login()
    if case == "requested":
        assert site.client.post(path).status_code == 200
    saved = read_diagnosis(site.stores[0], "same")
    assert refusal(site.client.post(path)) == expected
    assert read_diagnosis(site.stores[0], "same") == saved
    if not case.endswith("-job"):
        assert site.client.get(path).json()["can_start"] is False


def test_a_saved_result_stays_readable_with_the_switch_off(tmp_path):
    """`adore diagnose` works without the switch, and the page shows what it saved."""
    site = Site(tmp_path, enabled=False)
    site.save()
    view = site.login().client.get(site.path()).json()
    assert view["diagnosis"]["status"] == "completed" and view["can_start"] is False


def test_an_unusable_configuration_hides_no_saved_result(site):
    """The result does not depend on the settings; only a new request does."""
    site.save()
    site.profiles.config_path("alpha").write_text("corrupt [", encoding="utf-8")
    site.login()
    view = site.client.get(site.path()).json()
    assert view["diagnosis"]["status"] == "completed" and view["can_start"] is False
    assert refusal(site.client.post(site.path())) == (503, "config_corrupt")


@pytest.mark.parametrize("damage", [
    {"answer": {**ANSWER, "command": "rm"}}, {"status": "running", "answer": ANSWER},
    {"note": SECRET}, {"reason": SECRET, "status": "unavailable", "answer": None},
    {"status": [SECRET]}, {"reason": [SECRET], "status": "unavailable", "answer": None},
])
def test_an_unchecked_record_never_leaves_the_server(site, damage):
    """The file is untrusted too: another shape is an error without its content."""
    path = site.stores[0].diagnosis_path("same")
    path.write_text(json.dumps(site.save() | damage), encoding="utf-8")
    site.login()
    for call in (site.client.get, site.client.post):
        response = call(site.path())
        assert refusal(response) == (503, "diagnosis_corrupt")
        assert SECRET not in response.text


def test_a_new_request_replaces_an_unavailable_result(site):
    """Diagnose again starts one more run of the same failure."""
    record = begin_diagnosis(site.config, site.stores[0], "same")
    close_diagnosis(site.stores[0], "same", record, "timeout")
    site.login()
    assert site.client.get(site.path()).json()["diagnosis"]["reason"] == "timeout"
    assert site.client.post(site.path()).json()["diagnosis"]["status"] == "requested"
