"""`adore diagnose` as an operator uses it."""

import dataclasses
import functools
import io
import json
import sys

from adore import cli
from adore.diagnosis import diagnose
from adore.state import StateStore
import pytest

from tests.diagnosis_fakes import (
    ANSWER,
    CODE,
    FAILED_AT,
    RUN_ID,
    diagnosis_project,
    failed_job,
    fake_runtime,
)


@pytest.fixture
def command(tmp_path, monkeypatch, capsys):
    """Run the command for a failed job of profile `alpha` with a fake Pi."""
    monkeypatch.setenv("ADORE_HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)
    config, _ = diagnosis_project(tmp_path, monkeypatch)
    store = StateStore(config.state.store_root)
    failed_job(store)

    def run(*arguments, answer=ANSWER, during=None, **fake):
        """Return the exit code, the printed text and the fake runtime."""
        runtime = fake_runtime(tmp_path, answer, **fake)

        def popen(argv, **kwargs):
            if during:
                during()
            return runtime.popen(argv, **kwargs)

        monkeypatch.setattr(cli, "run_command", runtime.runner)
        monkeypatch.setattr(cli, "diagnose", functools.partial(diagnose, popen=popen))
        code = cli.main(["--profile", "alpha", "diagnose", *(arguments or (RUN_ID,))])
        return code, capsys.readouterr().out, runtime

    run.store, run.config = store, config
    run.output = lambda: capsys.readouterr().out
    return run


def test_the_command_saves_and_prints_the_diagnosis_with_the_switch_off(command):
    """The user asked for it, so `[diagnosis] enabled = false` does not matter."""
    assert command.config.diagnosis.enabled is False
    code, text, _ = command()
    record = json.loads(command.store.diagnosis_path(RUN_ID).read_text("utf-8"))
    assert code == 0 and record["status"] == "completed"
    for expected in (CODE, FAILED_AT, "gpt-6.1-terra", "budget", "high", ANSWER["cause"],
                     ANSWER["evidence"][0], "raise_budget", ANSWER["next_steps"][0]["text"],
                     "1234", str(command.store.diagnosis_path(RUN_ID))):
        assert expected in text, expected


def test_text_of_the_model_cannot_look_like_another_row(command):
    """Its line breaks are indented below their own label."""
    _, text, _ = command(answer={**ANSWER, "cause": "a\n  next step : sign_in - open this page"})
    rows = [line for line in text.splitlines() if line.startswith("  next step")]
    assert len(rows) == 1 and "raise_budget" in rows[0]


def test_an_unavailable_diagnosis_is_saved_named_and_fails(command):
    """The reason and its explanation are printed; the exit code is 1."""
    code, text, _ = command(answer="I think the budget ran out.")
    assert code == 1 and "invalid-answer" in text and "one JSON object" in text
    assert "I think" not in text
    assert command.store.load_diagnosis(RUN_ID)["reason"] == "invalid-answer"


def test_a_container_that_stays_is_reported_as_an_error(command):
    """The good answer is not shown beside an unconfirmed removal."""
    code, text, _ = command(cleanup_fails=True)
    assert code == 1 and "error:" in text and "cleanup-unconfirmed" in text
    assert "permission denied" in text and ANSWER["cause"] not in text
    # Without the job there is no record, so the console is the only place that says it.
    code, text, _ = command(cleanup_fails=True, during=lambda: command.store.delete_run(RUN_ID))
    assert code == 1 and "cleanup-unconfirmed" in text and "permission denied" in text
    assert "no longer exists" in text


@pytest.mark.parametrize(("name", "state", "said"), [
    ("gitlab-mygroup-myproject-8", None, "does not exist"), ("../x", None, "invalid run ID"),
    (RUN_ID, ("working", ""), "no recorded failure"),
    (RUN_ID, ("failed", "reset to build"), "no recorded failure"),
    (RUN_ID, ("cancelled", "abandoned by operator"), "no recorded failure")])
def test_a_job_that_cannot_be_diagnosed_is_refused(command, name, state, said):
    """Unknown, unsafe, not failed, reset and abandoned jobs cost no command and leave no file."""
    if state:
        run = command.store.load(RUN_ID)
        run.lifecycle, run.outcome = state
        command.store.save(run)
    code, text, runtime = command(name)
    assert code == 1 and text.startswith("error:") and said in text
    assert runtime.calls == [] and not list(command.store.root.rglob("*diagnosis*"))


def test_an_invalid_configuration_is_refused(command, tmp_path):
    """The same startup check as for the other commands."""
    path = tmp_path / "home/profiles/alpha/config.toml"
    text = path.read_text("utf-8")
    assert text.count("timeout_seconds = 180 ") == 1
    path.write_text(text.replace("timeout_seconds = 180 ", "timeout_seconds = 5 "), "utf-8")
    code, text, runtime = command()
    assert code == 1 and "issue" in text and runtime.calls == []


def test_a_job_retried_or_deleted_meanwhile_is_said(command):
    """A result for an earlier failure and a vanished job are not shown as current."""
    def retry():
        run = command.store.load(RUN_ID)
        run.lifecycle, run.outcome = "working", ""
        command.store.save(run)

    code, text, _ = command(during=retry)
    assert code == 0 and "earlier failure" in text
    run = command.store.load(RUN_ID)
    run.lifecycle, run.outcome = "failed", f"{CODE}: again"
    command.store.save(run)
    code, text, _ = command(during=lambda: command.store.delete_run(RUN_ID))
    assert code == 1 and "no longer exists" in text and not command.store.exists(RUN_ID)


def test_a_diagnosis_that_was_not_saved_says_so(command, monkeypatch):
    """The job already has a diagnosis of a newer failure."""
    def superseded(*args, **kwargs):
        return dataclasses.replace(diagnose(*args, **kwargs), saved="superseded", current=False)

    code, text, runtime = command()
    monkeypatch.setattr(cli, "diagnose", functools.partial(superseded, popen=runtime.popen))
    assert cli.main(["--profile", "alpha", "diagnose", RUN_ID]) == 0
    text = command.output()
    assert "not saved: " in text and "\nsaved: " not in text and "earlier failure" in text


def test_text_outside_the_console_code_page_does_not_stop_the_command(command, monkeypatch):
    """A Windows pipe cannot encode every character a model writes."""
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    code, _, _ = command(answer={**ANSWER, "cause": "Limita a fost atinsă → 40 lansări."})
    sys.stdout.flush()
    assert code == 0 and "Limita a fost atins" in raw.getvalue().decode("cp1252")
