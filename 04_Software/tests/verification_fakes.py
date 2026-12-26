"""Scripted jobs whose published versions a second model reviews."""

from collections import deque
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

from adore.executor.base import GateRun
import adore.orchestrator as orchestrator_module
from adore.state import RunState
from adore.verification import DIFF_FILE

from tests.test_orchestrator import (
    TASK_ID,
    DirectExecutor,
    direct_edit,
    direct_engine,
    make_engine,
    make_run,
    task,
)

RUN_ID = "github-owner-repo-7"
FIRST, SECOND, THIRD, FOURTH = VERSIONS = tuple(letter * 64 for letter in "bcde")
BLOCKING = {"severity": "blocking", "file": "feature.txt", "line": 3,
            "problem": "The limit is never applied.", "expected": "Stop at the limit."}
NOTE = {**BLOCKING, "severity": "note", "problem": "The name is unclear.", "expected": "Rename it."}
PASSED = {"verdict": "pass", "summary": "The candidate does what the ticket asks.", "findings": []}
REJECTED = {"verdict": "changes_requested", "summary": "One criterion is not met.",
            "findings": [NOTE, BLOCKING]}
FAILURES = {
    "timeout": GateRun(exit_code=124, timed_out=True, model="review-model"),
    "session-failed": GateRun(exit_code=1, stderr="Pi stopped", model="review-model"),
    "sign-in": GateRun(exit_code=1, failure="sign-in", model="review-model"),
    "provider": GateRun(exit_code=1, failure="provider", model="review-model"),
}
REPORT = "The limit is applied in line 9 already, so nothing needs a change."
DEVIATION = "build: No mobile layout - the ticket names the desktop only"
LOG = ("frame: scope agreed", "specify: done", "design: done",
       f"build: DEVIATION {DEVIATION}",
       "validate: pytest -q exit 0")


def answered(answer: object, **fields) -> GateRun:
    """A finished session whose final message is `answer`, as text or as JSON."""
    text = answer if isinstance(answer, str) else json.dumps(answer)
    message = {"role": "assistant", "stopReason": "stop", "content": [
        {"type": "text", "text": text}]}
    return GateRun(**{"exit_code": 0, "model": "review-model", "tokens_reported": True,
                      "tokens_in": 100, "tokens_out": 20,
                      "final_message": json.dumps({"type": "message_end", "message": message}),
                      **fields})


FAILURES["invalid-answer"] = answered("It looks good to me.")


def findings_in(prompt: str) -> dict:
    """The one JSON line of a prompt."""
    return next(json.loads(line) for line in prompt.splitlines()
                if line.startswith('{"') and '"verdict"' not in line[:12])


class Killed(BaseException):
    """The conductor ends at once, between two writes."""


class VerifyingExecutor(DirectExecutor):
    """Implementation attempts from one queue and reviewer answers from another."""

    def __init__(self, *attempts):
        super().__init__(*attempts)
        self.verdicts = deque()
        self.sessions = []

    def run_gate(self, execute, worktree, io_dir, prompt, **kwargs):
        if "session" not in kwargs:
            return super().run_gate(execute, worktree, io_dir, prompt, **kwargs)
        diff = Path(io_dir) / DIFF_FILE
        self.sessions.append({"prompt": prompt, "target": execute, "diff": diff.read_bytes(),
                              **kwargs})
        assert self.verdicts, "unexpected extra review session"
        verdict = self.verdicts.popleft()
        verdict = verdict() if callable(verdict) else verdict
        return verdict if isinstance(verdict, GateRun) else answered(verdict)


class Job:
    """What both workflows share: settings, polls and what the conductor left."""

    kind = ""

    def __init__(self, engine, forge, worktrees, containers, work, verdicts, *,
                 approval=True, enabled=True, rounds=5, versions=1):
        self.engine, self.forge, self.worktrees = engine, forge, worktrees
        self.containers, self.work = containers, work
        self.executor = engine.executor = VerifyingExecutor()
        self.executor.verdicts.extend(verdicts)
        config = engine.config
        config.delivery.require_human_approval = approval
        config.executor.model = "project-model"
        config.verifier.enabled = enabled
        config.verifier.model = "review-model"
        config.verifier.thinking = "high"
        config.review.max_review_rounds = rounds
        self.logged = []
        engine.log = self.logged.append
        # Each candidate is another commit, so a comment can name the published one.
        worktrees.ref_head = lambda ref: (
            worktrees.target if ref == "origin/main" else self.commit(worktrees.fingerprint))
        for fingerprint in VERSIONS[:versions]:
            self.script_version(fingerprint)

    @staticmethod
    def commit(fingerprint: str) -> str:
        """Commit of a scripted version."""
        return fingerprint[:40]

    # What starts the conductor

    def approve(self):
        self.forge.ticket.labels.append(self.engine.config.delivery.approval_label)
        return self.engine.poll_once()["approved"]

    def publish(self) -> RunState:
        """Deliver the first version to its open request."""
        self.start()
        if self.engine.config.delivery.require_human_approval:
            assert self.approve() == 1
        assert self.run.lifecycle == "in-review", self.run.outcome
        return self.run

    def asks(self, text):
        """An attempt of the agent that ends with a question."""
        self.executor.attempts.append(
            lambda _root: GateRun(exit_code=1, has_questions=True, questions=text))

    def comment(self, text) -> int:
        """Somebody comments on the ticket."""
        return self.forge.post_comment(self.forge.ticket.iid, text)

    def answer(self, *texts) -> RunState:
        """People answer the open question and say so with the label; the job goes on."""
        assert self.run.lifecycle == "parked-clarification", self.run.outcome
        for text in texts:
            self.comment(text)
        self.forge.ticket.labels.append(self.engine.config.labels.lifecycle.answered)
        return self.poll()

    def poll(self, times=1) -> RunState:
        for _ in range(times):
            self.engine.poll_once()
        return self.run

    def retry(self) -> RunState:
        assert self.engine.retry(RUN_ID)
        return self.run

    def revise(self):
        """A person adds the revision label."""
        self.forge.mr.labels.append(self.engine.config.review.revise_label)

    # What it left

    @property
    def run(self) -> RunState:
        return self.engine.store.load(RUN_ID)

    @property
    def approval(self) -> str:
        """The latest approval comment."""
        return self.forge.ticket_comments[self.run.approval_comment_id]

    @property
    def prompts(self) -> list[str]:
        """What the implementing agent was asked."""
        return self.executor.prompts

    @property
    def sessions(self) -> list[dict]:
        """The review sessions."""
        return self.executor.sessions

    def events(self, name):
        return [event for event in self.engine.store.read_journal(RUN_ID)
                if event["event"] == name]

    @property
    def records(self) -> list[dict]:
        """The recorded reviews."""
        return [{key: value for key, value in event.items() if key not in ("event", "ts")}
                for event in self.events("verification-result")]

    def comments(self, kind: str) -> list[str]:
        """The comments of one kind on the request."""
        parse = self.engine.identity.parse_marker
        return [body for body in self.forge.mr_comments.values()
                if (parse(body) or {}).get("kind") == kind]


class DirectJob(Job):
    """One Direct job with fake Git, forge and sessions."""

    kind = "direct"
    revision_launches = 1

    def __init__(self, tmp_path, monkeypatch, *verdicts, **options):
        engine, forge, worktrees, containers, _, work = direct_engine(tmp_path, monkeypatch)
        super().__init__(engine, forge, worktrees, containers, work, verdicts, **options)

    def script_version(self, fingerprint):
        """An implementation attempt that produces this candidate."""
        edit = direct_edit(self.worktrees)

        def attempt(root):
            self.worktrees.fingerprint = fingerprint
            return edit(root)
        self.executor.attempts.append(attempt)

    def script_unchanged(self, report=REPORT):
        """A revision that only reports; None for one that reports nothing."""
        def attempt(root):
            self.worktrees.retained_product_changes = True  # Those of the published version.
            if report is not None:
                (root / "ADORE_SUMMARY.md").write_text(report, encoding="utf-8")
            return GateRun(exit_code=0)
        self.executor.attempts.append(attempt)

    def start(self) -> RunState:
        self.engine.poll_once(ticket_iid=7)
        return self.run


class Journal:
    """
    The task journal and the client that reads it.
    Only an agent attempt changes it. The client can start a task and read it, so any other
                access of the conductor fails the test.
    """

    def __init__(self):
        self.stage, self.kind, self.log, self.created = "validate", "feature", list(LOG), 0

    def __call__(self, *_):
        return self

    def probe(self):
        return SimpleNamespace(version="0.16.1", schema=1)

    def create_task(self, _title, kind):
        self.stage, self.kind, self.log = "frame", kind, []
        self.created += 1
        return f"TASK-{self.created:08d}"

    def task_status(self, task_id):
        return replace(task(self.stage, task_type=self.kind, log=tuple(self.log)),
                       task_id=task_id)


class AegisJob(Job):
    """One AEGIS job at validate, with fake Git, forge, journal and sessions."""

    kind = "aegis"
    revision_launches = 5

    def __init__(self, tmp_path, monkeypatch, *verdicts, **options):
        engine, forge, worktrees, containers, _ = make_engine(tmp_path)
        work = tmp_path / "work"
        work.mkdir()
        worktrees.path_for = lambda _: work
        self.journal = Journal()
        monkeypatch.setattr(orchestrator_module, "AegisClient", self.journal)
        super().__init__(engine, forge, worktrees, containers, work, verdicts, **options)

    # What the agent does in one session

    def script(self, *attempts):
        self.executor.attempts.extend(attempts)

    def script_version(self, fingerprint):
        """Close the first task, or work through the task of a revision."""
        if fingerprint != FIRST:
            self.script_stages()
        self.script(self.closes(fingerprint))

    def script_stages(self, logged=True):
        """Work through the task of a revision until validate."""
        self.script(*(self.goes(stage, f"{stage} reached" if logged else None)
                      for stage in ("specify", "design", "build", "validate")))

    def script_unchanged(self, report=REPORT):
        """A revision that only reports, where Git ignores the file of its task."""
        self.script_stages(logged=any(map(str.isalnum, report or "")))
        self.script(self.closes(FIRST, report))

    def goes(self, stage, log=None):
        """Only the journal moves."""
        def attempt(_root):
            self.journal.stage = stage
            if log:
                self.journal.log.append(log)
            return GateRun(exit_code=0)
        return attempt

    def closes(self, fingerprint, log="validate: closed"):
        """The task is closed with this candidate."""
        def attempt(root):
            self.worktrees.fingerprint = fingerprint
            return self.goes("done", log)(root)
        return attempt

    def start(self) -> RunState:
        run = make_run(self.engine)
        run.stage = "validate"
        self.engine.store.save(run)
        self.engine._conduct(run, self.forge.ticket)
        return self.run

    def launches(self) -> list[str]:
        """Stage of each launch."""
        return [event["stage"] for event in self.events("stage-launch")]


JOBS = {"direct": DirectJob, "aegis": AegisJob}
EVIDENCE = {
    "direct": {"summary": "Changed feature; checked with repository tests.",
               "implementation": "completed", "changed_files": 2},
    "aegis": {"source": "agent-aegis-journal", "stage": "done", "task_id": TASK_ID,
              "deviations": [DEVIATION], "reported_checks": "\n".join([*LOG, "validate: closed"])},
}
