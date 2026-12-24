"""One prompt in a temporary container or native scope, outside any job."""

from contextlib import contextmanager
import json
import subprocess
import sys
import tempfile

from adore import chatgpt
from adore.config import load_config
from adore.executor.base import NO_TOOLS, SessionOptions
from adore.executor.one_shot import run_one_shot
from adore.isolation import IsolationError
from adore.local_process import LocalExecutionError
from adore.pi_installation import PiInstallationError
import pytest

from tests.test_local_execution import local_fixture
from tests.test_model_connection import (
    FAKE,
    FIXTURES,
    SECRET,
    Runtime,
    project,
    set_executor,
)

FIXTURE = "run_connection_test_endpoint"


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    """The only place temporary folders can appear; empty once a session is cleaned up."""
    directory = tmp_path / "scratch"
    directory.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(directory))
    return directory


def container(tmp_path, monkeypatch, *options, fixture=FIXTURE, provider="", env_keys=(),
              **settings):
    """A container project, its fake runtime and a caller with test-sized limits."""
    profiles = project(tmp_path)
    if provider:
        set_executor(profiles, provider, "project-model", "http://h/v1")
    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    runtime = Runtime(tmp_path, fixture, *options, **settings)

    def run(runtime_command="", **kwargs):
        """Run one prompt against the fake runtime."""
        config = load_config(profiles.config_path("alpha"))
        config.container.runtime = runtime_command or config.container.runtime
        config.executor.env_keys.extend(env_keys)
        return run_one_shot(
            config, runtime.runner,
            profiles.profile_dir("alpha") / ".env", "Explain the failure",
            **{"name": "adore-test", "timeout": 20, "total_seconds": 60,
               "popen": runtime.popen, **kwargs})

    return runtime, run


def native(tmp_path, monkeypatch, *options):
    """A native project, its fake process controller and a caller with test-sized limits."""
    config, _, _, controller, _ = local_fixture(tmp_path, monkeypatch)
    controller.rpc_options, controller.streams, controller.controlled = options, [], []
    monkeypatch.setattr("adore.local_execution.LocalProcessController", lambda *_: controller)
    env_file = tmp_path / ".env"
    env_file.write_text("OPENAI_API_KEY=fake-key\n", encoding="utf-8")

    def run(**kwargs):
        """Run one prompt in the fake native scope."""
        return run_one_shot(
            config, lambda *a, **k: pytest.fail("container call"), env_file,
            "Explain the failure",
            **{"name": "adore-test", "timeout": 20, "total_seconds": 60, **kwargs})

    return controller, run


def removed(runtime) -> bool:
    """Whether the started container was removed, and checked, after its last use."""
    commands = [argv for argv, _ in runtime.calls]
    started = [index for index, argv in enumerate(commands)
               if "run" in argv and "infinity" in argv]
    name = next(part for part in commands[started[0]] if part.startswith("adore-test-"))
    return any("rm" in argv and name in argv for argv in commands[started[0] + 1:])


ENDS = [("success", (), {}, ""), ("failure", ("--garbage",), {}, "invalid-response"),
        ("timeout", ("--hang",), {"timeout": 1}, "timeout"),
        ("cancel", ("--hang",), {}, "cancelled")]


@pytest.mark.parametrize(("end", "options", "limits", "reason"), ENDS)
def test_container_session_leaves_nothing_behind(
        tmp_path, monkeypatch, scratch, end, options, limits, reason):
    """Success, failure, timeout and cancel all remove the container and its folders."""
    runtime, run = container(tmp_path, monkeypatch, *options)
    if end == "cancel":
        limits = {"cancelled": lambda: bool(runtime.spawned)}
    result = run(**limits)
    assert result.reason == reason and result.session is not None
    assert len(runtime.spawned) == 1 and removed(runtime)
    assert runtime.roots and not any(root.exists() for root in runtime.roots)
    assert not list(scratch.iterdir())


@pytest.mark.parametrize(("end", "options", "limits", "reason"), ENDS)
def test_native_session_leaves_nothing_behind(
        tmp_path, monkeypatch, scratch, end, options, limits, reason):
    """Success, failure, timeout and cancel all release the native scope and its folders."""
    controller, run = native(tmp_path, monkeypatch, *options)
    if end == "cancel":
        limits = {"cancelled": lambda: bool(controller.streams)}
    result = run(**limits)
    assert result.reason == reason and result.session is not None
    assert len(controller.streams) == 1 and controller.controlled
    assert not list(scratch.iterdir())


def test_cancel_during_setup_starts_no_model_and_removes_the_container(
        tmp_path, monkeypatch, scratch):
    """A cancel seen before Pi starts costs no model call and no further setup command."""
    runtime, run = container(tmp_path, monkeypatch, provider="custom")
    result = run(cancelled=lambda: any("infinity" in argv for argv, _ in runtime.calls))
    assert (result.reason, result.session) == ("cancelled", None)
    assert not any("cp" in argv for argv, _ in runtime.calls)
    assert not runtime.spawned and removed(runtime) and not list(scratch.iterdir())


def test_cancel_before_setup_starts_nothing(tmp_path, monkeypatch, scratch):
    """A session that is already cancelled runs no command at all."""
    runtime, run = container(tmp_path, monkeypatch)
    assert run(cancelled=lambda: True).reason == "cancelled"
    assert runtime.calls == []
    controller, run = native(tmp_path / "home", monkeypatch)
    controller.calls = []
    assert run(cancelled=lambda: True).reason == "cancelled"
    assert controller.calls == [] and not controller.streams and not list(scratch.iterdir())


def test_cancel_during_the_chatgpt_sign_in_is_not_a_provider_failure(tmp_path, monkeypatch):
    """The failed token request of a cancelled session is reported as the cancel."""
    asked = []

    def token(*_args, **_kwargs):
        asked.append(True)
        raise chatgpt.ChatGptError("unavailable")

    monkeypatch.setattr(chatgpt, "bearer_token", token)
    _, run = container(tmp_path, monkeypatch, provider="chatgpt")
    assert run().reason == "connection-failed"
    asked.clear()
    assert run(cancelled=lambda: bool(asked)).reason == "cancelled"


def test_setup_stays_within_the_whole_limit_and_cleanup_keeps_its_own(tmp_path, monkeypatch):
    """No setup command outlives the limit; with only the reserve left Pi is not started."""
    runtime, run = container(tmp_path, monkeypatch)
    assert run(total_seconds=5).reason == "timeout"
    limits = [(argv, options["timeout"]) for argv, options in runtime.calls]
    first_removal = next(index for index, (argv, _) in enumerate(limits) if "rm" in argv)
    assert all(limit <= 5 for _, limit in limits[:first_removal])
    assert limits[first_removal][1] == 8
    assert not runtime.spawned and removed(runtime)


def test_setup_failures_end_with_a_reason(tmp_path, monkeypatch, scratch):
    """A broken installation, key file, runtime prefix or temp root is no crash."""
    controller, run = native(tmp_path, monkeypatch)

    def missing():
        raise PiInstallationError("pi-missing", "Bundled rg is missing.")

    monkeypatch.setattr("adore.pi_installation.bundled_tool_path", missing)
    assert run().reason == "cli-missing" and not controller.streams

    def denied(*_args, **_kwargs):
        raise PermissionError("denied")

    runtime, run = container(tmp_path / "container", monkeypatch)
    for target in ("adore.executor.one_shot.load_env_file", "tempfile.TemporaryDirectory"):
        with monkeypatch.context() as patch:
            patch.setattr(target, denied)
            assert run().reason == "runtime-error"
    assert run(runtime_command="wsl --bogus docker").reason == "runtime-error"
    assert not runtime.spawned and not list(scratch.iterdir())


def test_an_answer_is_not_reported_when_the_removal_is_not_confirmed(
        tmp_path, monkeypatch, scratch):
    """A container or folder that may still exist raises; native ends as a runtime error."""
    def held(_directory):
        raise PermissionError("file is in use")

    runtime, run = container(tmp_path / "folder", monkeypatch)
    _, stuck = container(tmp_path, monkeypatch, cleanup_fails=True)
    with pytest.raises(IsolationError, match="permission denied"):
        stuck()
    with monkeypatch.context() as patch:
        patch.setattr(tempfile.TemporaryDirectory, "cleanup", held)
        with pytest.raises(IsolationError, match="folder"):
            run()
        with pytest.raises(IsolationError, match="folder"):
            run(total_seconds=5)
        # A container that may still run is the more serious of two failures.
        with pytest.raises(IsolationError, match="permission denied"):
            stuck()
    assert removed(runtime)
    controller, run = native(tmp_path / "home", monkeypatch)

    def refuse(*_args):
        raise LocalExecutionError("native scope did not drain")

    assert run().released
    recover, controller.recover = controller.recover, refuse
    result = run()
    assert (result.reason, result.session, result.released) == ("runtime-error", None, False)
    # An error of the session itself does not hide the one of its cleanup.
    controller.streams.clear()
    cancelled = run(cancelled=lambda: bool(controller.streams))
    assert controller.streams and cancelled.released is False
    controller.recover = recover
    with monkeypatch.context() as patch:
        patch.setattr("adore.local_execution.shutil.rmtree", held)
        assert (run().reason, run().released) == ("runtime-error", False)


@pytest.mark.parametrize("step", ["provision", "bind", "verify_required_tools"])
def test_a_native_setup_failure_is_released_only_after_its_cleanup(
        tmp_path, monkeypatch, scratch, step):
    """The cleanup decides, whichever setup step failed before it."""
    def fail(*_args, **_kwargs):
        raise OSError("no shell")

    _, run = native(tmp_path, monkeypatch)
    monkeypatch.setattr(f"adore.local_execution.LocalBackend.{step}", fail)
    result = run()
    assert (result.reason, result.session, result.released) == ("runtime-error", None, True)
    assert not list(scratch.iterdir())
    monkeypatch.setattr("adore.local_execution.shutil.rmtree", fail)
    result = run()
    assert (result.reason, result.session, result.released) == ("runtime-error", None, False)
    assert len(list(scratch.iterdir())) == 1


def test_session_options_reach_the_temporary_session(tmp_path, monkeypatch):
    """Tools, model and level belong to this session; its model is declared to the endpoint."""
    runtime, run = container(tmp_path, monkeypatch, provider="custom")
    result = run(options=SessionOptions(tools=NO_TOOLS, model="other-model", thinking="off"))
    assert result.model == "other-model" and result.reason == ""
    argv = runtime.spawned[0][0]
    pi = argv[argv.index("node"):]
    assert "--no-tools" in pi and "--no-session" in pi and "--tools" not in pi
    assert pi[pi.index("--model") + 1] == "other-model"
    assert pi[pi.index("--thinking") + 1] == "off"
    assert runtime.models[0]["providers"]["adore-endpoint"]["models"] == [{"id": "other-model"}]
    usage = result.session.usage
    assert usage.tokens_in and usage.tokens_out

    controller, run = native(tmp_path / "home", monkeypatch)
    assert run(options=SessionOptions(tools=NO_TOOLS, model="other-model")).model == "other-model"
    pi = controller.streams[0][0]
    assert "--no-tools" in pi and "read,powershell,edit,write" not in pi
    assert pi[pi.index("--model") + 1] == "other-model"


@pytest.mark.parametrize("backend", ["container", "native"])
def test_returned_output_holds_no_credential(tmp_path, monkeypatch, backend):
    """A key that contains another configured value is masked as a whole."""
    monkeypatch.setenv("A_KEY", SECRET[:12])
    if backend == "container":
        _, run = container(tmp_path, monkeypatch, "--key-hint", SECRET,
                           fixture="failed_invalid_api_key", env_keys=("A_KEY",))
    else:
        controller, run = native(tmp_path, monkeypatch)
        (tmp_path / ".env").write_text(f"OPENAI_API_KEY={SECRET}\n", encoding="utf-8")
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)

        @contextmanager
        def stream(_argv, **_kwargs):
            """Replay the failure that repeats the key."""
            with subprocess.Popen(  # noqa: S603 - repository-owned offline fake
                [sys.executable, "-I", str(FAKE), str(FIXTURES / "failed_invalid_api_key.jsonl"),
                 "--key-hint", SECRET], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE) as process:
                yield process

        controller.stream = stream
    result = run()
    assert result.reason == "credential-invalid"
    evidence = result.session.output + result.session.message + result.session.stderr
    assert "[REDACTED]" in evidence and SECRET[12:] not in evidence


def test_an_unusable_model_id_starts_nothing(tmp_path, monkeypatch):
    """An invalid model id is refused before any container or process."""
    runtime, run = container(tmp_path, monkeypatch)
    result = run(options=SessionOptions(model="--model x"))
    assert (result.reason, result.session) == ("runtime-error", None)
    assert runtime.calls == [] and runtime.spawned == []


def test_output_is_bounded_in_memory(tmp_path, monkeypatch):
    """A record over the caller's bound is dropped from the returned output."""
    _, run = container(tmp_path, monkeypatch, "--pad-message-end", "300000")
    small = run(output_bytes=64 * 1024).session.output
    assert len(small.encode()) <= 64 * 1024
    _, run = container(tmp_path / "large", monkeypatch, "--pad-message-end", "300000")
    large = run().session.output
    assert 300000 < len(large.encode()) <= 1024 * 1024
    assert all(isinstance(json.loads(line), dict) for line in large.splitlines())
