"""The AI review of a job's published version over the web API."""

from hashlib import sha256
from itertools import groupby
import json

from adore import verification
from adore.state import StateStore
from adore.web.job_verification import read_job_verification
from fastapi.testclient import TestClient
import pytest

from tests.test_web_jobs import _fixture, _login, _state
from tests.verification_fakes import FIRST, JOBS, PASSED, REJECTED, RUN_ID, SECOND

MARKUP = '<img src=x onerror=alert(1)> [open](javascript:alert(1))'
SECRET = "planted-content"
VERSION = {"commit": "c" * 40, "fingerprint": "a" * 64, "target": "b" * 40}
PUBLISHED = {"lifecycle": "in-review", "published_fingerprint": VERSION["fingerprint"],
             "candidate_base_ref": VERSION["target"],
             "checkpoint_remote_commit": VERSION["commit"]}
RECORD = {
    "schema": 1, "result": "changes_requested", "reason": "", "summary": "One case is missing.",
    "findings": [
        {"severity": "blocking", "file": "src/app.py", "line": 7, "problem": MARKUP,
         "expected": "The empty list is handled."},
        {"severity": "note", "file": "src/app.py", "line": 9, "problem": "The name is long.",
         "expected": "A shorter name."}],
    "follow_up": "correction", "model": "review-model", "round": 0, **VERSION,
    "at": "2026-12-24T10:00:00+00:00"}
SHOWN = {name: RECORD[name] for name in (
    "result", "reason", "summary", "findings", "follow_up", "model", "round", "at")}
EMPTY = {"summary": "", "findings": [], "follow_up": ""}


def view(status, record=SHOWN, commit=VERSION["commit"]):
    return {"status": status, "commit": commit, "record": record}


class Site:
    """Two projects with a job `same` in review, and the signed-in client of one user."""

    def __init__(self, tmp_path):
        self.profiles, self.items, self.stores, self.app = _fixture(tmp_path)
        self.store = self.stores[0]
        self.client = TestClient(self.app)
        self.state()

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

    def state(self, **changes):
        _state(self.store, "same", **{**PUBLISHED, **changes})

    def enable(self):
        path = self.profiles.config_path("alpha")
        text = path.read_text("utf-8")
        assert text.count("[verifier]\nenabled = false") == 1
        path.write_text(text.replace("[verifier]\nenabled = false",
                                     "[verifier]\nenabled = true"), encoding="utf-8")

    def begin(self, **changes):
        self.store.journal("same", "verification-started", **{**VERSION, **changes})

    def result(self, **changes):
        self.store.journal("same", "verification-result", **{**RECORD, **changes})

    def reviewed(self, **changes):
        self.begin()
        self.result(**changes)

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
    site.enable()
    site.reviewed()
    assert site.login(role).read() == view("current")


@pytest.mark.parametrize("reason", sorted(verification.REASONS))
def test_a_review_without_a_verdict_names_its_reason(site, reason):
    """Each reason that ADORE saves reaches the page."""
    site.reviewed(**EMPTY, result="not_completed", reason=reason, model="")
    shown = site.login().read()
    assert shown["status"] == "current"
    assert (shown["record"]["result"], shown["record"]["reason"]) == ("not_completed", reason)


def test_a_job_without_a_review_has_none(site):
    """Implementation launches and events of other kinds are no review."""
    site.store.journal("same", "stage-launch", stage="build", attempt=1, task=None)
    site.store.journal("same", "usage", context="verify", tokens_in=1, tokens_out=1, cost_usd=0)
    assert site.login().read() is None


def test_a_published_version_waits_for_its_review(site):
    """Only with the option on, while the job is in review, and until the review begins."""
    site.enable()
    site.login()
    waiting = view("waiting", None)
    assert site.read() == waiting
    site.state(lifecycle="done", outcome="merged by human")
    assert site.read() is None
    site.state()
    site.reviewed(fingerprint="d" * 64, commit="d" * 40)
    assert site.read() == waiting  # The last verdict is about an earlier version.
    site.reviewed()
    assert site.read() == view("current")


def test_a_saved_verdict_does_not_depend_on_the_settings(site):
    """Off, it only stops the correction; an unusable configuration hides nothing."""
    site.reviewed()
    site.login()
    assert site.read() == view("switched-off")
    site.profiles.config_path("alpha").write_text("corrupt [", encoding="utf-8")
    assert site.read()["status"] == "current"


def test_a_verdict_about_an_earlier_version_says_so(site):
    """The commit is the one that was reviewed."""
    site.reviewed()
    site.state(published_fingerprint="d" * 64, checkpoint_remote_commit="d" * 40)
    assert site.login().read() == view("earlier")


@pytest.mark.parametrize("workflow", ["direct", "aegis"])
def test_a_correction_shows_the_verdict_that_it_answers(site, workflow):
    """While the agent works; a revision before the review is none of its corrections."""
    site.store.journal("same", "revision-started", trigger="revise-label")
    site.reviewed()
    working = {"workflow": workflow, "lifecycle": "working", "candidate_base_ref": ""}
    site.state(**working)
    assert site.login().read() == view("current")
    site.store.journal("same", "revision-started", trigger="ai-review")
    assert site.read() == view("correcting")
    site.state(**{**working, "lifecycle": "failed", "outcome": "AGENT_CLI_FAILED: stopped"})
    assert site.read() == view("current")


def test_a_correction_that_changed_nothing_is_not_announced_again(site):
    """The version stays; the page no longer says that the agent will correct it."""
    site.reviewed()
    site.login()
    site.state(review_rounds=1)
    assert site.read() == view("unchanged")
    site.reviewed(**EMPTY, result="not_completed", reason="timeout")
    assert site.read()["status"] == "current"


@pytest.mark.parametrize("changes", [True, False])
@pytest.mark.parametrize("verdict", [REJECTED, PASSED])
def test_the_page_and_the_comment_agree_about_a_round(tmp_path, monkeypatch, verdict, changes):
    """The page says unchanged exactly when the comment calls the findings open."""
    subject = JOBS["direct"](tmp_path, monkeypatch, verdict, PASSED, approval=False)
    subject.publish()
    subject.poll(1 if verdict is PASSED else 0)
    if changes:
        subject.script_version(SECOND)
    else:
        subject.script_unchanged()
    if verdict is PASSED:
        subject.revise()
    subject.poll(3)
    store = subject.engine.store
    raw = (store.run_dir(RUN_ID) / "state.json").read_bytes()
    shown = read_job_verification(store, RUN_ID, sha256(raw).hexdigest(), enabled=True)
    comments = subject.comments("revision-unchanged")
    assert len(comments) == (not changes)
    told = any("findings of the last AI review are still open" in body for body in comments)
    assert (shown["status"] == "unchanged") is told is (verdict is REJECTED and not changes)


def test_a_review_runs_only_while_a_conductor_owns_the_job(site):
    """One whose conductor was killed is interrupted and does not run for ever."""
    site.begin()
    site.login()
    interrupted = view("interrupted", None)
    assert site.read() == interrupted
    with StateStore(site.items[0].store_root).run_lock("same"):
        assert site.read() == view("running", None)
        site.state(lifecycle="cancelled", outcome="ended")
        assert site.read() == interrupted


def test_a_user_without_the_project_gets_nothing(site):
    """The answer is the same as for a project that does not exist."""
    site.reviewed()
    assert site.client.get(site.path()).status_code == 401
    site.login("developer", projects=("beta",))
    response = site.client.get(site.path())
    assert refusal(response) == (404, "project_not_found")
    assert RECORD["summary"] not in response.text


@pytest.mark.parametrize("damage", [
    {"note": SECRET}, {"schema": 2}, {"result": SECRET}, {"result": [SECRET]},
    {"reason": SECRET}, {"summary": 7}, {"findings": SECRET}, {"round": True}, {"at": SECRET},
    {"findings": [{**RECORD["findings"][0], "command": SECRET}]},
    {"findings": [{**RECORD["findings"][0], "line": SECRET}]}, {"model": f"{SECRET}\x00"},
    {"follow_up": SECRET}, {"follow_up": ""}, {"commit": ""}, {"commit": [SECRET]}])
def test_an_unchecked_record_never_leaves_the_server(site, damage):
    """An error without its content; the job page itself stays readable."""
    site.reviewed(**damage)
    site.login()
    response = site.client.get(site.path())
    assert refusal(response) == (503, "verification_corrupt")
    assert SECRET not in response.text
    assert site.client.get(site.path("")).status_code == 200


def test_a_job_that_changes_while_it_is_read_is_asked_again(site, monkeypatch):
    """State and journal must be of one moment; the page repeats the request."""
    site.reviewed()
    read = StateStore.read_journal

    def changed(store, run_id):
        site.state(stage="done")
        return read(store, run_id)
    monkeypatch.setattr(StateStore, "read_journal", changed)
    assert refusal(site.login().client.get(site.path())) == (409, "job_snapshot_changed")


def test_the_job_list_and_detail_hold_no_verdict(site):
    """The texts of the model leave the server only through the checked view."""
    site.reviewed()
    site.login()
    for path in (site.path(""), "/api/v1/jobs-page"):
        assert RECORD["summary"] not in json.dumps(site.client.get(path).json())


@pytest.mark.parametrize("approval", [True, False])
@pytest.mark.parametrize("kind", ["direct", "aegis"])
def test_the_page_is_true_after_every_write_of_the_conductor(
        kind, approval, tmp_path, monkeypatch):
    """What people see from the first publication until the corrected version passed."""
    subject = JOBS[kind](tmp_path, monkeypatch, REJECTED, PASSED, approval=approval, versions=2)
    store, seen = subject.engine.store, []

    def watch(write):
        def written(*args, **kwargs):
            write(*args, **kwargs)
            if not (store.run_dir(RUN_ID) / "state.json").exists():
                return
            # Another store, as the web process has its own: it sees who holds the job's lock.
            own = StateStore(store.root)
            raw = (own.run_dir(RUN_ID) / "state.json").read_bytes()
            shown = read_job_verification(own, RUN_ID, sha256(raw).hexdigest(), enabled=True)
            seen.append(shown and (shown["status"], shown["commit"], shown["record"] and
                                   shown["record"]["result"]))
        return written
    store.save, store.journal = watch(store.save), watch(store.journal)
    subject.publish()
    subject.poll()
    if approval:
        subject.approve()
    subject.poll()
    first, second = subject.commit(FIRST), subject.commit(SECOND)
    assert [state for state, _ in groupby(seen)] == [
        None, ("waiting", first, None), ("running", first, None),
        ("current", first, "changes_requested"), ("correcting", first, "changes_requested"),
        ("current", first, "changes_requested"),  # The next version is not published yet.
        ("waiting", second, None), ("running", second, None), ("current", second, "pass")]
