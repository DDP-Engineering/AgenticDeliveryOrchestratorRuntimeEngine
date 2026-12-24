"""The verification of a job's candidate over the web API."""

from hashlib import sha256
from itertools import groupby
import json

from adore import verification
import adore.orchestrator as orchestrator_module
from adore.state import StateStore
from adore.web.job_verification import read_job_verification
from fastapi.testclient import TestClient
import pytest

from tests.test_verification import PASSED, REJECTED, RUN_ID
from tests.test_verification import Job as DirectJob
from tests.test_verification_aegis import Job as AegisJob
from tests.test_web_jobs import _fixture, _login, _state

MARKUP = '<img src=x onerror=alert(1)> [open](javascript:alert(1))'
SECRET = "planted-content"
FINGERPRINT, TARGET = "a" * 64, "b" * 40
RECORD = {
    "schema": 1, "result": "changes_requested", "reason": "", "summary": "One case is missing.",
    "findings": [
        {"severity": "blocking", "file": "src/app.py", "line": 7, "problem": MARKUP,
         "expected": "The empty list is handled."},
        {"severity": "note", "file": "src/app.py", "line": 9, "problem": "The name is long.",
         "expected": "A shorter name."}],
    "model": "review-model", "round": 0, "fingerprint": FINGERPRINT, "target": TARGET,
    "at": "2026-12-24T10:00:00+00:00"}
SHOWN = {name: RECORD[name] for name in (
    "result", "reason", "summary", "findings", "model", "round", "at")}
EMPTY = {"summary": "", "findings": []}


class Site:
    """Two projects with a job `same`, and the signed-in client of one user."""

    def __init__(self, tmp_path):
        self.profiles, self.items, self.stores, self.app = _fixture(tmp_path)
        self.store = self.stores[0]
        self.client = TestClient(self.app)
        self.state(stage="validate")

    def login(self, role="admin", projects=("alpha",)):
        if role == "developer":
            user = self.app.state.web_store.create_user("dev", "longer-password", "developer")
            self.app.state.web_store.set_memberships(user["id"], list(projects))
            _login(self.client, "dev", "longer-password")
        else:
            _login(self.client)
        return self

    def path(self, suffix="/verification"):
        return f"/api/v1/jobs/{self.items[0].project_id}/same{suffix}"

    def state(self, evidence=None, **changes):
        _state(self.store, "same", validation_evidence=evidence or {}, **{
            "candidate_fingerprint": FINGERPRINT, "candidate_base_ref": TARGET, **changes})

    def launch(self, stage="verify", attempt=1):
        self.store.journal("same", "stage-launch", stage=stage, attempt=attempt, task=None)

    def result(self, event="verification-result", **changes):
        self.store.journal("same", event, **{**RECORD, **changes})

    def correction(self, **state):
        """Journal and state as the conductor leaves them when a correction begins."""
        self.launch()
        self.result()
        evidence = {"verification": RECORD}
        verification.begin_correction(evidence, RECORD)
        self.state(evidence, **state)
        self.store.journal("same", "verification-correction", fingerprint=FINGERPRINT, round=1)
        return evidence

    def read(self):
        response = self.client.get(self.path())
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store"
        body = response.json()
        assert (body.pop("project_id"), body.pop("run_id")) == (self.items[0].project_id, "same")
        assert set(body) == {"verification"}
        return body["verification"]


@pytest.fixture
def site(tmp_path):
    return Site(tmp_path)


def refusal(response):
    return response.status_code, response.json()["detail"]["code"]


@pytest.mark.parametrize("role", ["admin", "developer"])
def test_a_member_reads_the_checked_verdict(site, role):
    """Only the known fields leave the server; markup stays the text it is."""
    site.launch()
    site.state({"verification": RECORD})
    site.result()
    assert site.login(role).read() == {"status": "current", "record": SHOWN}


@pytest.mark.parametrize("reason", sorted(verification.REASONS))
def test_a_verification_without_a_verdict_names_its_reason(site, reason):
    """Each reason that ADORE saves reaches the page."""
    record = {**RECORD, **EMPTY, "result": "not_completed", "reason": reason, "model": ""}
    site.state({"verification": record})
    view = site.login().read()
    assert view["status"] == "current"
    assert (view["record"]["result"], view["record"]["reason"]) == ("not_completed", reason)


def test_a_job_without_a_verification_has_none(site):
    """Implementation launches and events of other kinds are no verification."""
    site.launch("build")
    site.store.journal("same", "usage", context="verify", tokens_in=1, tokens_out=1, cost_usd=0)
    assert site.login().read() is None


def test_a_saved_verdict_does_not_depend_on_the_settings(site):
    """Neither a verifier that is off nor an unusable configuration hides it."""
    site.state({"verification": RECORD})
    site.login()
    assert "[verifier]\nenabled = false" in site.profiles.config_path("alpha").read_text("utf-8")
    assert site.read()["status"] == "current"
    site.profiles.config_path("alpha").write_text("corrupt [", encoding="utf-8")
    assert site.read()["status"] == "current"


@pytest.mark.parametrize("change", [
    {"candidate_fingerprint": "c" * 64}, {"candidate_base_ref": "c" * 40},
    {"candidate_fingerprint": "", "candidate_base_ref": ""}])
@pytest.mark.parametrize("saved", [True, False])
def test_a_verdict_for_another_candidate_says_so(site, change, saved):
    """Whether the verdict is still saved with the job or only stands in its journal."""
    site.launch()
    site.result()
    site.state({"verification": RECORD} if saved else {}, **change)
    assert site.login().read() == {"status": "outdated", "record": SHOWN}


def test_a_void_result_is_for_an_earlier_candidate(site):
    """The candidate changed while it was verified, even when its values are equal again."""
    site.launch()
    site.result("verification-discarded")
    assert site.login().read() == {"status": "outdated", "record": SHOWN}


@pytest.mark.parametrize("state", [
    {"workflow": "direct", "stage": "build"},
    {"workflow": "aegis", "stage": "done", "candidate_fingerprint": "", "candidate_base_ref": ""},
    {"workflow": "aegis", "stage": "validate"}, {"workflow": "aegis", "stage": "build"}])
def test_a_correction_shows_the_verdict_that_it_answers(site, state):
    """At each stage a correction runs through; without the work it has stopped."""
    evidence = site.correction(**state)
    site.launch(state["stage"], 2)
    assert site.login().read() == {"status": "correcting", "record": SHOWN}
    site.state(evidence, **state, lifecycle="failed", outcome="AGENT_CLI_FAILED: stopped")
    assert site.read() == {"status": "correction_stopped", "record": SHOWN}


def test_a_finished_correction_leaves_an_earlier_verdict(site):
    """The Direct job keeps its old fingerprint until the new candidate is stored."""
    evidence = site.correction(workflow="direct")
    site.launch("build", 2)
    verification.close_findings(evidence)
    site.state(evidence)
    assert site.login().read()["status"] == "outdated"


def test_a_verification_runs_only_while_a_conductor_owns_the_job(site):
    """A launch whose conductor was killed ends as interrupted, not as running for ever."""
    site.correction()
    site.state({"verification_round": 1})
    site.launch(attempt=2)
    site.login()
    interrupted = {"status": "interrupted", "record": None}
    assert site.read() == interrupted
    with StateStore(site.items[0].store_root).run_lock("same"):
        assert site.read() == {"status": "running", "record": None}
        # The conductor continues after a Retry, but not with that launch.
        site.store.journal("same", "operator-retry", stage="validate")
        assert site.read() == interrupted
        site.launch(attempt=3)
        assert site.read()["status"] == "running"
        site.launch("build", 3)
        assert site.read() == {"status": "outdated", "record": SHOWN}


@pytest.mark.parametrize("lifecycle", ["failed", "cancelled", "handed-off"])
def test_a_verification_that_the_job_left_is_interrupted(site, lifecycle):
    """Even while the conductor still holds the job for its cleanup."""
    site.launch()
    site.state(lifecycle=lifecycle, outcome="ended")
    site.login()
    with StateStore(site.items[0].store_root).run_lock("same"):
        assert site.read() == {"status": "interrupted", "record": None}


def test_a_user_without_the_project_gets_nothing(site):
    """The answer is the same as for a project that does not exist."""
    site.state({"verification": RECORD})
    assert site.client.get(site.path()).status_code == 401
    site.login("developer", projects=("beta",))
    response = site.client.get(site.path())
    assert refusal(response) == (404, "project_not_found")
    assert RECORD["summary"] not in response.text


@pytest.mark.parametrize("damage", [
    {"note": SECRET}, {"schema": 2}, {"result": SECRET}, {"result": [SECRET]},
    {"reason": SECRET}, {"summary": 7}, {"findings": SECRET}, {"round": True}, {"at": SECRET},
    {"findings": [{**RECORD["findings"][0], "command": SECRET}]},
    {"findings": [{**RECORD["findings"][0], "line": SECRET}]}, {"model": f"{SECRET}\x00"}])
@pytest.mark.parametrize("place", ["state", "journal"])
def test_an_unchecked_record_never_leaves_the_server(site, damage, place):
    """An error without its content; the job page itself stays readable."""
    if place == "state":
        site.state({"verification": {**RECORD, **damage}})
    else:
        site.result(**damage)
    site.login()
    response = site.client.get(site.path())
    assert refusal(response) == (503, "verification_corrupt")
    assert SECRET not in response.text
    assert site.client.get(site.path("")).status_code == 200


@pytest.mark.parametrize("evidence", [
    {"verification": None}, {"verification_round": 0}, {"verification_findings": EMPTY}])
def test_evidence_that_adore_does_not_write_is_an_error(site, evidence):
    """Open findings without the verdict they come from included."""
    site.state(evidence)
    assert refusal(site.login().client.get(site.path())) == (503, "verification_corrupt")


def test_a_job_that_changes_while_it_is_read_is_asked_again(site, monkeypatch):
    """State and journal must be of one moment; the page repeats the request."""
    site.state({"verification": RECORD})
    read = StateStore.read_journal

    def changed(store, run_id):
        _state(site.store, "same", stage="done")
        return read(store, run_id)
    monkeypatch.setattr(StateStore, "read_journal", changed)
    assert refusal(site.login().client.get(site.path())) == (409, "job_snapshot_changed")


def test_the_job_list_and_detail_hold_no_verdict(site):
    """The texts of the model leave the server only through the checked view."""
    site.state({"verification": RECORD})
    site.result()
    site.login()
    for path in (site.path(""), "/api/v1/jobs-page"):
        assert RECORD["summary"] not in json.dumps(site.client.get(path).json())


# What the conductor really writes


class Killed(BaseException):
    """The conductor ends at once, between two writes."""


def conducted(kind, tmp_path, monkeypatch, *verdicts, **options):
    """A job of either workflow that delivers two candidates, and what the page shows of it."""
    subject = (DirectJob(tmp_path, monkeypatch, *verdicts, builds=2, **options)
               if kind == "direct" else
               AegisJob(tmp_path, monkeypatch, *verdicts, closes=2, **options))
    store, seen = subject.engine.store, []

    def read():
        # Another store, as the web process has its own: it sees who holds the job's lock.
        own = StateStore(store.root)
        raw = (own.run_dir(RUN_ID) / "state.json").read_bytes()
        shown = read_job_verification(own, RUN_ID, sha256(raw).hexdigest())
        return shown and (shown["status"], shown["record"] and (
            shown["record"]["result"], shown["record"]["round"]))

    def watch(write, saved):
        def written(*args, **kwargs):
            write(*args, **kwargs)
            if (store.run_dir(RUN_ID) / "state.json").exists():
                seen.append(read())
                saved(*args)
        return written
    return subject, seen, read, watch


CORRECTED = [
    None, ("running", None), ("current", ("changes_requested", 0)),
    ("correcting", ("changes_requested", 0)), ("outdated", ("changes_requested", 0)),
    ("running", None), ("current", ("pass", 1))]


@pytest.mark.parametrize("approval", [True, False])
@pytest.mark.parametrize("kind", ["direct", "aegis"])
def test_the_page_is_true_after_every_write_of_the_conductor(
        kind, approval, tmp_path, monkeypatch):
    subject, seen, _, watch = conducted(
        kind, tmp_path, monkeypatch, REJECTED, PASSED, approval=approval)
    store = subject.engine.store
    store.save, store.journal = (
        watch(store.save, lambda *_: None), watch(store.journal, lambda *_: None))
    subject.start()
    assert [state for state, _ in groupby(seen)] == CORRECTED


@pytest.mark.parametrize("approval", [True, False])
@pytest.mark.parametrize("kind", ["direct", "aegis"])
def test_a_verdict_survives_a_conductor_that_stops_before_it_is_journaled(
        kind, approval, tmp_path, monkeypatch):
    """Its correction still names it, and it costs no second session."""
    subject, seen, read, watch = conducted(
        kind, tmp_path, monkeypatch, REJECTED, PASSED, approval=approval)
    store, save = subject.engine.store, subject.engine.store.save

    def stop(run):
        if "verification" in run.validation_evidence:
            store.save = save
            raise Killed
    store.save = watch(save, stop)
    with pytest.raises(Killed):
        subject.start()
    assert subject.events("verification-result") == []
    assert read() == ("current", ("changes_requested", 0))
    monkeypatch.setattr(orchestrator_module, "_STALE_WORKING_GRACE_SECONDS", 0)
    subject.engine.poll_once()  # It finds the abandoned job.
    seen.clear()
    store.save, store.journal = (
        watch(save, lambda *_: None), watch(store.journal, lambda *_: None))
    subject.retry()
    assert [state for state, _ in groupby(seen)][-4:] == CORRECTED[-4:]
    assert [event["result"] for event in subject.events("verification-result")] == [
        "changes_requested", "pass"]
    assert len(subject.executor.sessions) == 2
