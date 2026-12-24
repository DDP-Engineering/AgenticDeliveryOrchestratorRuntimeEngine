"""The project's worker diagnoses a failed job by itself."""

import json
import os
import sys
from threading import Event
import time
from types import SimpleNamespace

from adore import chatgpt
from adore.diagnosis import read_diagnosis, request_diagnosis, time_limit
from adore.executor.base import GateRun
from adore.profiles import ProfileStore
from adore.state import RunState, StateError, StateStore
from adore.web import diagnosis_queue
from adore.web.processes import STOP_TIME, ProcessTree, stop_trees
from adore.web.store import WebStore
from adore.web.supervisor import ProjectWorker
import pytest

from tests.diagnosis_fakes import ANSWER
from tests.execution_records import execution_record
from tests.supervisor_helper import offline_engine
from tests.test_orchestrator import FakeAegis, make_run, task
from tests.test_web_supervisor import eventually, project, reserve


class Child:
    """A started process that ends when the test says so."""

    def __init__(self, argv, environment):
        self.argv, self.environment = argv, environment
        self.code, self.stopped, self.killed = None, False, False

    def poll(self):
        return self.code

    def request_stop(self):
        self.stopped = True

    def kill(self):
        self.killed = True

    def close(self):
        pass

    def tail(self, limit):
        return "error: the last words of the process"[:limit]


class Project:
    """One project with its conductor, its worker and a clock the test moves."""

    def __init__(self, tmp_path, *, enabled=True, limit=1):
        self.profiles = ProfileStore(tmp_path / "home")
        self.profile = project(self.profiles, "alpha", limit)
        self.web = WebStore(self.profiles.home / "web.db")
        self.store = StateStore(self.profile.store_root)
        self.started, self.now, self.worker = [], 1000.0, None
        self.switch(enabled)
        self.new_worker()

    def switch(self, enabled):
        """Save `[diagnosis] enabled` and load a conductor with it."""
        path = self.profiles.config_path("alpha")
        head, section, tail = path.read_text(encoding="utf-8").partition("[diagnosis]\n")
        rest = tail.split("\n", 1)[1]
        path.write_text(f"{head}{section}enabled = {str(enabled).lower()}\n{rest}",
                        encoding="utf-8")
        self.engine, self.forge, *_, self.executor = offline_engine(self.profiles, "alpha")

    def new_worker(self):
        """A worker that knows nothing of an earlier one."""
        def spawn(argv, environment):
            child = Child(argv, environment)
            self.started.append(child)
            return child

        if self.worker is not None:
            self.web.clear_worker(self.worker.owner)
        self.worker = ProjectWorker(self.profiles, self.web, self.profile.project_id,
                                    spawn=spawn, clock=lambda: self.now)
        self.worker.owner = self.web.register_worker(
            "project", project_id=self.profile.project_id)

    def tick(self, seconds=5.0):
        """Let time pass and run the worker once."""
        self.now += seconds
        assert self.worker.tick()

    def job(self, run_id="job-7", **fields):
        """Persist a working job."""
        run = RunState(**{"run_id": run_id, "ticket_iid": 7, "stage": "build",
                          "lifecycle": "working", "execution": execution_record(), **fields})
        self.store.save(run)
        return run

    def fail(self, run_id="job-7", code="BUDGET_EXHAUSTED"):
        """Fail a job the way the conductor does."""
        self.engine._fail_immediately(self.job(run_id), code, "the limit is reached")

    def diagnoses(self):
        """The started diagnosis processes."""
        return [child for child in self.started if "diagnose" in child.argv]

    def record(self, run_id="job-7"):
        return read_diagnosis(self.store, run_id)


def finish(store, run_id="job-7", **changes):
    """Save the result as the diagnosis process does."""
    record = {**read_diagnosis(store, run_id), "status": "completed", "answer": ANSWER, **changes}
    assert store.save_diagnosis(run_id, record)


def test_a_failed_job_is_diagnosed_without_user_action(tmp_path):
    """The worker starts the command of the project and saves that it runs."""
    alpha = Project(tmp_path)
    alpha.fail()
    alpha.tick()
    [child] = alpha.diagnoses()
    assert child.argv == [sys.executable, "-m", "adore", "--profile", "alpha",
                          "diagnose", "job-7"]
    record = alpha.record()
    assert record["status"] == "running" and record["failure"]["code"] == "BUDGET_EXHAUSTED"
    alpha.tick()
    assert len(alpha.diagnoses()) == 1


def test_the_diagnosis_waits_for_the_failure_comment(tmp_path):
    """Nothing starts between the saved failure and its delivered comment."""
    alpha = Project(tmp_path)
    alpha.forge.fail_comments = True
    alpha.fail()
    alpha.tick()
    assert alpha.diagnoses() == [] and alpha.record() is None
    [conductor] = alpha.started
    assert "run" in conductor.argv, "the worker sends the comment again"
    alpha.forge.fail_comments = False
    run = alpha.store.load("job-7")
    for entry in run.notification_outbox:
        entry["next_attempt_at"] = "2020-01-01T00:00:00Z"
    alpha.engine._retry_outbox(run)
    alpha.tick()
    assert alpha.diagnoses() == [], "its conductor still runs"
    conductor.code = 0
    alpha.tick()
    assert len(alpha.diagnoses()) == 1


def test_a_job_another_process_conducts_is_left_alone(tmp_path):
    """The failed state is saved before the conductor has posted the comment."""
    alpha = Project(tmp_path)
    alpha.fail()
    other = StateStore(alpha.profile.store_root)
    with other.run_lock("job-7"):
        alpha.tick()
        assert alpha.diagnoses() == []
    alpha.tick()
    assert len(alpha.diagnoses()) == 1


def test_only_failures_recorded_while_the_switch_is_on_start_one(tmp_path):
    """Turning the switch on sends no older failure to the model."""
    alpha = Project(tmp_path, enabled=False)
    alpha.fail("job-1")
    assert "diagnosis" not in alpha.store.read_journal("job-1")[0]
    alpha.tick()
    alpha.switch(True)
    alpha.tick()
    assert alpha.diagnoses() == [] and alpha.record("job-1") is None
    alpha.fail("job-2")
    alpha.tick()
    assert [child.argv[-1] for child in alpha.diagnoses()] == ["job-2"]


def test_nothing_starts_while_the_switch_is_off(tmp_path):
    """Neither a marked failure nor a saved request sends anything."""
    alpha = Project(tmp_path)
    alpha.fail("job-1")
    alpha.fail("job-2")
    request_diagnosis(alpha.engine.config, alpha.store, "job-2")
    alpha.switch(False)
    alpha.tick()
    alpha.tick()
    assert alpha.started == []


@pytest.mark.parametrize("end", ["running", "completed", "unavailable"])
def test_a_new_worker_starts_no_second_attempt(tmp_path, end):
    """The saved record is the attempt, whatever became of it."""
    alpha = Project(tmp_path)
    alpha.fail()
    alpha.tick()
    if end == "completed":
        finish(alpha.store)
    elif end == "unavailable":
        finish(alpha.store, status="unavailable", answer=None, reason="cancelled")
    alpha.new_worker()
    for _ in range(3):
        alpha.tick(60)
    assert len(alpha.diagnoses()) == 1
    record = alpha.record()
    assert record["status"] == ("completed" if end == "completed" else "unavailable")
    assert record["reason"] == ("" if end == "completed" else "cancelled")


def test_a_new_failure_gets_its_own_attempt(tmp_path, monkeypatch):
    """One attempt belongs to one failure, not to the job."""
    alpha = Project(tmp_path)
    monkeypatch.setattr("adore.state.utc_now_iso", lambda: "2026-12-24T10:00:00Z")
    alpha.fail()
    alpha.tick()
    finish(alpha.store)
    alpha.diagnoses()[0].code = 0
    monkeypatch.setattr("adore.state.utc_now_iso", lambda: "2026-12-24T11:00:00Z")
    alpha.store.journal("job-7", "operator-retry")
    alpha.fail()
    alpha.tick()
    assert len(alpha.diagnoses()) == 2
    assert alpha.record()["failure"]["at"] == "2026-12-24T11:00:00Z"


def fail_twice(alpha, monkeypatch):
    """Leave the process of a first failure running while the job fails again, an hour later."""
    monkeypatch.setattr("adore.state.utc_now_iso", lambda: "2026-12-24T10:00:00Z")
    alpha.fail()
    alpha.tick()
    monkeypatch.setattr("adore.state.utc_now_iso", lambda: "2026-12-24T11:00:00Z")
    alpha.store.journal("job-7", "operator-retry")
    alpha.fail()


def test_an_ending_process_leaves_a_newer_request_alone(tmp_path, monkeypatch):
    """Its end says nothing about the failure that the user asked about meanwhile."""
    alpha = Project(tmp_path)
    fail_twice(alpha, monkeypatch)
    request_diagnosis(alpha.engine.config, alpha.store, "job-7")
    alpha.tick()
    assert len(alpha.diagnoses()) == 1 and alpha.record()["status"] == "requested"
    alpha.diagnoses()[0].code = 1
    alpha.tick()
    assert len(alpha.diagnoses()) == 2
    record = alpha.record()
    assert record["status"] == "running" and record["failure"]["at"] == "2026-12-24T11:00:00Z"


def test_a_request_right_after_the_result_is_not_lost(tmp_path):
    """The user can read the result before the worker sees that its process ended."""
    alpha = Project(tmp_path)
    alpha.fail()
    alpha.tick()
    finish(alpha.store)
    request_diagnosis(alpha.engine.config, alpha.store, "job-7")
    alpha.diagnoses()[0].code = 0
    alpha.tick()
    assert len(alpha.diagnoses()) == 2 and alpha.record()["status"] == "running"


def test_a_stopping_worker_leaves_a_newer_request_to_the_next_one(tmp_path, monkeypatch):
    """Only the run that it started ends with it."""
    alpha = Project(tmp_path)
    fail_twice(alpha, monkeypatch)
    request_diagnosis(alpha.engine.config, alpha.store, "job-7")
    alpha.worker._close_diagnosis(alpha.store, "cancelled")
    assert alpha.record()["status"] == "requested"
    alpha.new_worker()
    alpha.tick()
    assert len(alpha.diagnoses()) == 2 and alpha.record()["status"] == "running"


def exit_with(alpha, failure, *, comments=True, workflow="aegis"):
    """
    Fail a job through its only stage attempt, which ends with this provider failure.
    comments: Whether the forge still accepts comments afterwards.
    """
    def attempt(root):
        alpha.forge.fail_comments = not comments
        return GateRun(exit_code=1, stderr="refused", failure=failure)

    if workflow == "direct":
        path = alpha.profiles.config_path("alpha")
        path.write_text(path.read_text(encoding="utf-8").replace(
            "max_stage_failures = 3", "max_stage_failures = 1"), encoding="utf-8")
        alpha.switch(True)
        alpha.executor.attempts.append(attempt)
        alpha.engine.poll_once(ticket_iid=7, workflow="direct")
        return
    alpha.engine.config.recovery.max_stage_failures = 1
    alpha.engine._refresh_budgets = lambda run: True  # The changes are not in the file.
    alpha.executor.attempts.append(attempt)
    run, stage = make_run(alpha.engine), task("frame")
    stage.header["branch"] = run.branch
    alpha.engine._conduct_task(run, alpha.forge.ticket, FakeAegis([stage]), "")


def excluded(alpha, case, comments):
    """Bring a job into one of the states that need no diagnosis."""
    alpha.forge.fail_comments = not comments
    if case == "cancelled":
        alpha.job(lifecycle="cancelled", outcome="cancelled by operator")
    elif case == "before-claim":
        alpha.engine._fail_without_notification(alpha.job(), "FORGE_CLAIM", "no such label")
    elif case.isupper():
        alpha.fail(code=case)
    else:
        alpha.forge.fail_comments = False
        if case == "no-token":
            def refuse(_seconds):
                alpha.forge.fail_comments = not comments
                raise chatgpt.ChatGptError("not-signed-in")

            alpha.engine.config.executor.provider = "chatgpt"
            alpha.engine.chatgpt_token = refuse
        exit_with(alpha, case, comments=comments)


@pytest.mark.parametrize("comments", [True, False])
@pytest.mark.parametrize("case", [
    "cancelled", "before-claim", "MR_CLOSED", "MR_DELETED", "TICKET_CLOSED", "TICKET_DELETED",
    "sign-in", "subscription", "credential", "rate-limit", "no-token",
])
def test_an_excluded_failure_starts_nothing(tmp_path, case, comments):
    """Its cause is clear or the provider cannot answer, whatever its comment became."""
    alpha = Project(tmp_path)
    excluded(alpha, case, comments)
    [run] = alpha.store.list_runs()
    assert run.lifecycle in ("failed", "cancelled")
    run.notification_outbox = []  # Delivered later, or never.
    alpha.store.save(run)
    alpha.tick()
    alpha.tick()
    assert alpha.started == [] and alpha.record(run.run_id) is None


@pytest.mark.parametrize("workflow", ["aegis", "direct"])
@pytest.mark.parametrize("failure, started", [
    ("", 1), ("provider", 1), ("network", 1), ("model", 1), ("credential", 0)])
def test_only_a_refused_launch_is_excluded(tmp_path, failure, started, workflow):
    """Both workflows tell a refused sign-in, key or usage from every other failed launch."""
    alpha = Project(tmp_path)
    exit_with(alpha, failure, workflow=workflow)
    [run] = alpha.store.list_runs()
    assert run.outcome.startswith("EXECUTOR_EXIT:") and run.workflow == workflow
    alpha.tick()
    assert len(alpha.diagnoses()) == started


@pytest.mark.parametrize("replayed", [False, True])
def test_a_failure_nobody_can_be_told_about_starts_nothing(tmp_path, replayed):
    """Ticket and merge request are gone, at once or before the comment is sent again."""
    alpha = Project(tmp_path)
    run = alpha.job(mr_iid=5)
    alpha.forge.fail_comments = replayed
    if replayed:
        alpha.forge.mr = SimpleNamespace(iid=5)
    else:
        alpha.forge.ticket = None
    alpha.engine._fail_immediately(run, "BUDGET_EXHAUSTED", "the limit is reached")
    if replayed:
        alpha.forge.mr = alpha.forge.ticket = None
        for entry in run.notification_outbox:
            entry["next_attempt_at"] = "2020-01-01T00:00:00Z"
        alpha.engine._retry_outbox(run)
    alpha.tick()
    for child in alpha.started:
        child.code = 0  # The conductor that sends the remaining status again.
    alpha.tick()
    assert {entry["kind"] for entry in alpha.store.load("job-7").notification_outbox} <= {"status"}
    assert alpha.diagnoses() == [] and alpha.record() is None


def test_new_jobs_fill_the_capacity_while_a_diagnosis_runs(tmp_path):
    """A running diagnosis takes no job slot."""
    alpha = Project(tmp_path, limit=2)
    alpha.fail("job-1")
    alpha.tick()
    assert len(alpha.diagnoses()) == 1
    admitted = {reserve(alpha.profiles, "alpha", number)["run_id"] for number in (8, 9)}
    alpha.tick()
    assert {child.argv[child.argv.index("--run-id") + 1]
            for child in alpha.started if "--run-id" in child.argv} == admitted
    assert alpha.record("job-1")["status"] == "running"


def test_a_diagnosis_starts_while_all_job_slots_are_taken(tmp_path):
    """It does not wait for a slot either."""
    alpha = Project(tmp_path, limit=1)
    reserve(alpha.profiles, "alpha", 8)
    alpha.fail("job-1")
    alpha.tick()
    assert ["run" in child.argv for child in alpha.started] == [True, False]
    assert len(alpha.diagnoses()) == 1


def test_a_running_diagnosis_does_not_delay_polling(tmp_path):
    """The forge is asked for tickets when it is due."""
    alpha = Project(tmp_path)
    alpha.fail()
    alpha.tick()
    assert len(alpha.started) == len(alpha.diagnoses()) == 1
    alpha.store.resume()
    alpha.tick()
    assert "poll" in alpha.started[-1].argv


def test_one_diagnosis_runs_at_a_time(tmp_path):
    """The second failure waits for the first process; a user's request goes first."""
    alpha = Project(tmp_path)
    for name in ("job-1", "job-2", "job-3"):
        alpha.fail(name)
    alpha.tick()
    first = alpha.diagnoses()[0].argv[-1]
    waiting = [name for name in ("job-1", "job-2", "job-3") if name != first]
    request_diagnosis(alpha.engine.config, alpha.store, waiting[-1])
    alpha.tick()
    assert len(alpha.diagnoses()) == 1
    finish(alpha.store, first)
    alpha.diagnoses()[0].code = 0
    alpha.tick()
    alpha.tick()
    assert [child.argv[-1] for child in alpha.diagnoses()] == [first, waiting[-1]]


def test_a_process_that_ends_without_a_result_is_not_shown_as_running(tmp_path, caplog):
    """The worker saves the reason itself and logs what the process said."""
    alpha = Project(tmp_path)
    alpha.fail()
    alpha.tick()
    alpha.diagnoses()[0].code = 1
    alpha.tick()
    record = alpha.record()
    assert (record["status"], record["reason"]) == ("unavailable", "runtime-error")
    assert "the last words of the process" in caplog.text
    alpha.tick()
    assert len(alpha.diagnoses()) == 1


def test_a_diagnosis_past_its_time_limit_is_ended(tmp_path):
    """It is asked to stop first, then killed, and recorded as timed out."""
    alpha = Project(tmp_path)
    alpha.fail()
    alpha.tick()
    [child] = alpha.diagnoses()
    alpha.tick(time_limit(alpha.engine.config))
    assert not child.stopped
    alpha.tick(1)
    assert child.stopped and not child.killed
    alpha.tick(diagnosis_queue.STOP_SECONDS)
    assert child.killed
    child.code = 124
    alpha.tick()
    record = alpha.record()
    assert (record["status"], record["reason"]) == ("unavailable", "timeout")


def test_the_next_diagnosis_waits_for_an_abandoned_one(tmp_path):
    """The process of a lost worker may still be removing its container."""
    alpha = Project(tmp_path)
    alpha.fail("job-1")
    alpha.tick()
    alpha.fail("job-2")
    alpha.new_worker()
    alpha.tick()
    assert alpha.record("job-1")["reason"] == "cancelled"
    alpha.tick(diagnosis_queue.STOP_SECONDS - 1)
    assert len(alpha.diagnoses()) == 1
    alpha.tick(2)
    assert [child.argv[-1] for child in alpha.diagnoses()] == ["job-1", "job-2"]


def test_a_user_can_ask_for_an_older_failure(tmp_path):
    """A request needs no mark; it replaces the earlier result while it waits."""
    alpha = Project(tmp_path, enabled=False)
    alpha.fail()
    alpha.switch(True)
    alpha.tick()
    assert alpha.diagnoses() == []
    request_diagnosis(alpha.engine.config, alpha.store, "job-7")
    assert alpha.record()["status"] == "requested"
    alpha.tick()
    assert len(alpha.diagnoses()) == 1 and alpha.record()["status"] == "running"


def test_a_request_for_a_job_that_was_retried_ends(tmp_path):
    """The failure the user asked about is no longer there."""
    alpha = Project(tmp_path)
    alpha.fail()
    request_diagnosis(alpha.engine.config, alpha.store, "job-7")
    run = alpha.store.load("job-7")
    run.lifecycle, run.outcome = "parked-clarification", ""
    alpha.store.save(run)
    alpha.tick()
    record = alpha.record()
    assert (record["status"], record["reason"]) == ("unavailable", "cancelled")
    assert alpha.diagnoses() == []


@pytest.mark.parametrize("damage", [
    {"schema": 1}, {"status": ["running"]}, {"status": "unavailable", "reason": {}}])
def test_a_damaged_record_stops_no_other_work(tmp_path, damage):
    """It counts as the attempt, and the other jobs go on."""
    alpha = Project(tmp_path)
    alpha.fail("job-1")
    record = request_diagnosis(alpha.engine.config, alpha.store, "job-1")
    alpha.store.diagnosis_path("job-1").write_text(
        json.dumps(damage if "schema" in damage else record | damage), encoding="utf-8")
    alpha.fail("job-2")
    alpha.tick()
    assert [child.argv[-1] for child in alpha.diagnoses()] == ["job-2"]


@pytest.mark.parametrize("error", [PermissionError("in use"), StateError("not readable")])
@pytest.mark.parametrize("name", ["load_diagnosis", "read_journal"])
def test_a_job_that_cannot_be_read_now_is_read_again(tmp_path, monkeypatch, caplog, name, error):
    """A short storage problem delays its own diagnosis only and is logged once."""
    alpha = Project(tmp_path)
    alpha.fail("job-1")
    alpha.fail("job-2")
    request_diagnosis(alpha.engine.config, alpha.store, "job-1")
    read = getattr(StateStore, name)

    def refuse(store, run_id, *args, **kwargs):
        if run_id == "job-1":
            raise error
        return read(store, run_id, *args, **kwargs)

    monkeypatch.setattr(StateStore, name, refuse)
    for _ in range(3):
        alpha.tick()
    assert [child.argv[-1] for child in alpha.diagnoses()] == ["job-2"]
    assert caplog.text.count("no diagnosis of job-1") == 1
    monkeypatch.setattr(StateStore, name, read)
    finish(alpha.store, "job-2")
    alpha.diagnoses()[0].code = 0
    alpha.tick(60)
    assert [child.argv[-1] for child in alpha.diagnoses()] == ["job-2", "job-1"]


def test_an_unexpected_problem_of_the_queue_stops_no_job(tmp_path, monkeypatch):
    """The worker still starts jobs and reports that it is alive."""
    alpha = Project(tmp_path)
    monkeypatch.setattr(alpha.worker.diagnoses, "next", lambda *args: 1 / 0)
    reserve(alpha.profiles, "alpha", 8)
    alpha.tick()
    assert ["run" in child.argv for child in alpha.started] == [True]


def test_a_refused_start_is_recorded(tmp_path, monkeypatch):
    """The operating system can refuse the process; the dispatch of jobs continues."""
    alpha = Project(tmp_path)
    alpha.fail()

    def refuse(argv, environment):
        raise OSError("no more processes")

    alpha.worker.spawn = refuse
    alpha.tick()
    record = alpha.record()
    assert (record["status"], record["reason"]) == ("unavailable", "runtime-error")


def test_a_stopping_worker_ends_its_diagnosis_and_removes_the_container(tmp_path, monkeypatch):
    """Real processes: the session is cancelled, not killed, and is not repeated later."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    alpha = Project(tmp_path)
    alpha.profiles.profile_dir("alpha").joinpath(".env").write_text(
        "OPENAI_API_KEY=sk-test-not-a-key\n", encoding="utf-8")
    alpha.fail()
    alpha.web.clear_worker(alpha.worker.owner)

    def commands():
        lines = (tmp_path / "commands.jsonl").read_text("utf-8").splitlines()
        return [json.loads(line) for line in lines]

    worker = ProcessTree(
        [sys.executable, "-m", "tests.diagnosis_helper", "work", str(tmp_path),
         "--role", "project", "--home", str(alpha.profiles.home),
         "--project-id", alpha.profile.project_id],
        {**os.environ, STOP_TIME: "11"})
    try:
        eventually(lambda: (tmp_path / "commands.log").exists() or worker.poll() is not None)
        assert worker.poll() is None, worker.tail()
        assert alpha.record()["status"] == "running"
        assert not any("rm" in argv for argv in commands())
    finally:
        started = time.monotonic()
        stop_trees([worker])
    assert time.monotonic() - started < 11
    argvs = commands()
    names = {argv[argv.index("--name") + 1] for argv in argvs if "--name" in argv}
    assert names and all(name.startswith("adore-diagnosis-") for name in names)
    for name in names:
        assert any("rm" in argv and name in argv for argv in argvs), (name, argvs)
    record = alpha.record()
    assert (record["status"], record["reason"]) == ("unavailable", "cancelled")
    alpha.worker = None
    alpha.new_worker()
    alpha.tick(60)
    assert alpha.started == []


def test_a_worker_that_stops_records_a_diagnosis_that_could_not(tmp_path):
    """The killed process saved nothing; the page must not say that it runs."""
    alpha = Project(tmp_path)
    alpha.fail()
    alpha.web.clear_worker(alpha.worker.owner)
    stop = Event()

    class Killed(Child):
        """It ends without a word when the worker stops."""

        stop_seconds = 0
        process = SimpleNamespace(wait=lambda timeout: 124)

    def spawn(argv, environment):
        stop.set()
        return Killed(argv, environment)

    ProjectWorker(alpha.profiles, alpha.web, alpha.profile.project_id,
                  spawn=spawn).run_forever(stop=stop)
    record = alpha.record()
    assert (record["status"], record["reason"]) == ("unavailable", "cancelled")
