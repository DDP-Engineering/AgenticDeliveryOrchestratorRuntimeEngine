"""Run one prompt through Pi in a temporary environment, outside any job."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager, ExitStack, contextmanager, nullcontext
from dataclasses import dataclass, field, replace
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
from time import monotonic
from uuid import uuid4

from adore import chatgpt
from adore.branding import CONTAINER_PI_AGENT_DIR
from adore.config import Config, ExecutorConfig, egress_policy
from adore.executor import pi_rpc
from adore.executor.base import SessionOptions
from adore.executor.launcher import MODELS_FILE, PI_RPC_ENV, pi_rpc_argv
from adore.isolation import ContainerManager, IsolationError
from adore.local_execution import local_probe, local_probe_failure
from adore.pi_installation import PiInstallationError
from adore.pi_providers import (
    CHATGPT,
    ENDPOINT_KEY_VARIABLE,
    MODEL_ID_RE,
    credential_required,
    credential_variable,
    models_json,
    pi_provider,
    secret_names,
)
from adore.preparation import PreparationError, effective_probe_config
from adore.util import CommandRunner, load_env_file

#: Largest output kept in memory for the caller.
OUTPUT_BYTES = 1024 * 1024
#: Part of the whole time limit that Pi may not use, so that cleanup can start in time.
RESERVE_SECONDS = 10
#: Seconds Pi gets to abort and to exit. Nothing of the session is kept, and a worker that
#: stops has little time.
GRACE_SECONDS = 2.0
#: Bound of one setup command without its own limit, and of every cleanup command.
COMMAND_SECONDS = 8
#: ChatGPT token failure -> reason.
_TOKEN_REASONS = {
    "not-signed-in": "sign-in-required",
    "sign-in-again": "sign-in-required",
    "not-eligible": "subscription-refused",
    "unavailable": "connection-failed",
}
#: Pi failure class (`pi_rpc`) -> reason.
_FAILURE_REASONS = {
    "subscription": "subscription-refused",
    "credential": "credential-invalid",
    "sign-in": "sign-in-required",
    "model": "model-unavailable",
    "network": "connection-failed",
    "rate-limit": "rate-limited",
    "provider": "provider-error",
}


@dataclass(frozen=True)
class OneShotResult:
    """
    How one temporary session ended.
    model: Model id the session was given.
    reason: "" only when Pi finished its answer; otherwise one closed word:
             cancelled, timeout, image-missing, cli-missing, credential-missing,
             credential-invalid, sign-in-required, subscription-refused,
             usage-limit, model-unavailable, connection-failed, rate-limited,
             provider-error, invalid-response or runtime-error.
    session: Pi's redacted, bounded output, its unredacted `final_message` and its
             token usage; None when Pi was not started or its environment could not
             be released normally.
    redact: Masks the credentials of this session in a text of `final_message`.
    released: False when the removal of a native scope or its folder is not
             confirmed. A container in that state raises IsolationError instead.
    """

    model: str
    reason: str
    session: pi_rpc.PiRpcResult | None = None
    released: bool = True
    redact: Callable[[str], str] = field(default=str, repr=False, compare=False)


class _Ended(Exception):
    """The session ends before Pi runs, with a closed reason."""

    def __init__(self, reason: str, *, released: bool = True) -> None:
        super().__init__(reason)
        self.reason, self.released = reason, released


def run_one_shot(
    config: Config,
    runner: CommandRunner,
    env_file: Path,
    prompt: str,
    *,
    name: str,
    timeout: float,
    total_seconds: float,
    options: SessionOptions | None = None,
    output_bytes: int = OUTPUT_BYTES,
    cancelled: Callable[[], bool] | None = None,
    popen=subprocess.Popen,
    chatgpt_dir: Path | None = None,
    cleanup: Callable[[], AbstractContextManager] = nullcontext,
) -> OneShotResult:
    """
    Send one prompt to Pi in a temporary container or native scope and clean up.
    The session sees empty folders and the project's executor credentials, and
             loads no web tools. A container follows the project's network rule
             and its image is never pulled; a native scope uses the host network.
    config: Validated project configuration; it selects container or native.
    runner: External command boundary.
    env_file: The project's executor secret file.
    prompt: The one prompt, sent over stdin.
    name: Prefix of the temporary container and folder names.
    timeout: Seconds Pi may take to answer.
    total_seconds: Seconds for setup and answer together, of which the last
             RESERVE_SECONDS are kept for cleanup. The few commands that set up
             a native scope have their own limits.
    options: Own tools, model and thinking level; None uses the project's.
    output_bytes: Largest `session.output`, 64 KiB to 1 MiB.
    cancelled: Checked first, before each container setup command, before Pi starts
             and while it runs. A ChatGPT token request in progress ends first.
    popen: Process factory of the container's streaming `exec -i`.
    chatgpt_dir: The server's ChatGPT credential directory (default: ADORE home).
    cleanup: Context the container cleanup commands run in.
    Returns: The result, after the temporary environment is gone. A native scope
             whose removal fails ends as `runtime-error` and is not `released`.
    Raises IsolationError: The removal of the container or of its folder cannot
             be confirmed.
    """
    options = options or SessionOptions()
    executor = replace(config.executor, model=options.model or config.executor.model,
                       thinking=options.thinking or config.executor.thinking)
    if not isinstance(executor.model, str) or not MODEL_ID_RE.fullmatch(executor.model):
        return OneShotResult(executor.model, "runtime-error")
    attempt = _Attempt(
        config, executor, runner, Path(env_file), prompt, name, timeout,
        monotonic() + total_seconds, math.ceil(total_seconds), options.tools, output_bytes,
        cancelled, popen, chatgpt_dir, cleanup)
    try:
        attempt.check_cancelled()
        session = (attempt.run_native() if config.execution.backend == "local"
                   else attempt.run_container())
    except _Ended as end:
        return OneShotResult(executor.model, end.reason, released=end.released)
    reason = _reason(session, subscription=executor.provider == CHATGPT)
    return OneShotResult(executor.model, reason, session, redact=attempt.redact)


def _reason(session: pi_rpc.PiRpcResult, *, subscription: bool) -> str:
    """
    Turn Pi's outcome into the closed reason, "" for a finished answer.
    subscription: A ChatGPT run, where a rate limit is the usage limit.
    """
    if session.outcome == "completed":
        return ""
    if session.outcome == "failed":
        if subscription and session.failure == "rate-limit":
            return "usage-limit"
        return _FAILURE_REASONS.get(session.failure, "provider-error")
    if session.outcome == "timed-out":
        return "timeout"
    if session.outcome == "cancelled":
        return "cancelled"
    return "cli-missing" if session.exit_code in (126, 127) else "invalid-response"


@contextmanager
def _temporary_folder(prefix: str):
    """
    The temporary host folder of one container, removed on exit.
    prefix: Start of the folder's name.
    Returns: Context yielding the folder.
    Raises IsolationError: The folder cannot be removed. An error already raised
             inside, such as an unconfirmed container removal, is kept instead.
    """
    try:
        directory = tempfile.TemporaryDirectory(prefix=prefix)
    except OSError as exc:
        raise _Ended("runtime-error") from exc
    failure = None
    try:
        yield Path(directory.name)
    except BaseException as exc:
        failure = exc
        raise
    finally:
        try:
            directory.cleanup()
        except OSError as exc:
            if failure is None or isinstance(failure, _Ended):
                raise IsolationError("temporary session folder could not be removed") from exc


@dataclass
class _Attempt:
    """One session's inputs and the limits its setup and answer share."""

    config: Config
    executor: ExecutorConfig
    runner: CommandRunner
    env_file: Path
    prompt: str
    name: str
    timeout: float
    deadline: float
    total_seconds: int
    tools: tuple[str, ...] | None
    output_bytes: int
    cancelled: Callable[[], bool] | None
    popen: Callable
    chatgpt_dir: Path | None
    cleanup: Callable[[], AbstractContextManager]
    redact: Callable[[str], str] = str

    def check_cancelled(self) -> None:
        """End the session when the caller asked for it."""
        if self.cancelled is not None and self.cancelled():
            raise _Ended("cancelled")

    def bounded(self, argv, *, cwd=None, timeout=None, env=None):
        """Run one setup command within the shared deadline."""
        self.check_cancelled()
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError()
        value = self.runner(argv, cwd=cwd, timeout=min(timeout or COMMAND_SECONDS, remaining),
                            env=env)
        if value.timed_out:
            raise TimeoutError()
        return value

    def token(self) -> str:
        """A ChatGPT access token that outlives the session, from the server's sign-in."""
        try:
            return chatgpt.bearer_token(
                chatgpt.NativeHelper(runner=self.bounded),
                self.chatgpt_dir or chatgpt.credential_dir(),
                self.total_seconds + chatgpt.TOKEN_MARGIN_SECONDS,
                timeout=max(1.0, self.deadline - monotonic() - RESERVE_SECONDS))
        except chatgpt.ChatGptError as exc:
            self.check_cancelled()
            raise _Ended(_TOKEN_REASONS.get(exc.code, "runtime-error")) from exc

    def ask(self, spawn, argv, env, redact, **files) -> pi_rpc.PiRpcResult:
        """Send the prompt within the time that is left before the reserve."""
        self.check_cancelled()
        remaining = self.deadline - monotonic() - RESERVE_SECONDS
        if remaining <= 0:
            raise _Ended("timeout")
        self.redact = redact
        return pi_rpc.run_pi_rpc(
            spawn, argv, env, self.prompt, timeout=max(1.0, min(self.timeout, remaining)),
            cancelled=self.cancelled, abort_grace=GRACE_SECONDS, exit_grace=GRACE_SECONDS,
            redact=redact, stdout_tail_bytes=self.output_bytes, **files)

    def run_native(self) -> pi_rpc.PiRpcResult:
        """Run Pi in an owned native scope with a temporary workspace."""
        executor = self.executor
        try:
            with (local_probe(self.config, self.env_file) as (backend, target, _, _),
                  ExitStack() as stack):
                if executor.provider == CHATGPT:
                    token = self.token()
                    target = backend.bind(
                        target.name, {**target.env, chatgpt.TOKEN_VARIABLE: token},
                        target.resource, secrets=(token,))
                if not target.auth_available():
                    raise _Ended("credential-missing")
                backend.verify_required_tools("probe", [], env=target.env)
                argv = target.pi_argv(executor.model, pi_provider(executor.provider),
                                      thinking=executor.thinking, tools=self.tools)
                models = models_json(executor, bool(target.env.get(ENDPOINT_KEY_VARIABLE)))
                placements = [("", "models.json", models, "")] if models else []
                return self.ask(
                    lambda command, _env: stack.enter_context(
                        target.pi_session(command, placements)),
                    argv, {}, target.redact)
        except TimeoutError as exc:
            raise _Ended("timeout") from exc
        except (OSError, ValueError, TypeError, IsolationError, PiInstallationError) as exc:
            cause = local_probe_failure(exc)
            raise _Ended({
                "node-missing": "cli-missing", "node-incompatible": "cli-missing",
                "node-invalid": "cli-missing", "pi-missing": "cli-missing",
                "version-invalid": "cli-missing", "timeout": "timeout",
            }.get(cause, "runtime-error"), released=cause != "cleanup-failed") from exc

    def run_container(self) -> pi_rpc.PiRpcResult:
        """Run Pi in a new container with empty folders, then remove the container."""
        executor = self.executor
        try:
            saved = {**load_env_file(self.env_file), **os.environ}
        except OSError as exc:
            raise _Ended("runtime-error") from exc
        variable = credential_variable(executor.provider)
        subscription = executor.provider == CHATGPT
        if (not subscription and credential_required(executor.provider)
                and not (variable and saved.get(variable))):
            raise _Ended("credential-missing")
        try:
            config = effective_probe_config(self.config, runner=self.bounded)
            runtime = ContainerManager(
                config.container.runtime,
                config.container.image,
                config.container.uv_cache_volume,
                config.container.npm_cache_volume,
                self.bounded,
                run_args=config.container.run_args,
                pull_never=True,
                egress=egress_policy(config),
                selinux_relabel=config.container.selinux_relabel,
            )
        except (PreparationError, OSError, ValueError) as exc:
            raise _Ended("runtime-error") from exc
        launch_env: dict[str, str] = {}
        if subscription:
            try:
                launch_env[chatgpt.TOKEN_VARIABLE] = self.token()
            except OSError as exc:
                raise _Ended("timeout") from exc
        # No web tools are loaded, so the session never gets the search key.
        secrets = {key: saved[key] for key in secret_names(executor, "") if saved.get(key)}
        env = {**config.container.runtime_env, **secrets}
        models = models_json(executor, ENDPOINT_KEY_VARIABLE in secrets)
        # Longest first: one value may contain another.
        hidden = sorted((value for value in (*secrets.values(), *launch_env.values())
                         if len(value) >= 4), key=len, reverse=True)

        def redact(text: str) -> str:
            """Remove the credentials this session received."""
            for value in hidden:
                text = text.replace(value, "[REDACTED]")
            return text

        name = f"{self.name}-{uuid4().hex[:16]}"
        with _temporary_folder(f"{self.name}-") as root:
            provisioned = False
            try:
                for child in ("repo", "work", "io"):
                    (root / child).mkdir()
                images = [config.container.image]
                if runtime.egress.mode == "allowlist-proxy":
                    images.append(runtime.egress.proxy_image)
                for image in images:
                    if not self.bounded([*runtime.runtime_argv, "image", "inspect", image]).ok:
                        raise _Ended("image-missing")
                runtime.ensure_volumes()
                provisioned = True
                runtime.provision(name, root / "repo", root / "work", root / "io", env)
                if models is not None:
                    (root / "io" / MODELS_FILE).write_bytes(
                        json.dumps(models, ensure_ascii=True).encode("utf-8"))
                    if not runtime.exec(name, ["cp", f"/adore/io/{MODELS_FILE}",
                                               f"{CONTAINER_PI_AGENT_DIR}/models.json"],
                                        timeout=10).ok:
                        raise _Ended("runtime-error")
                return self.ask(
                    lambda argv, extra: runtime.spawn(
                        name, argv, env={**extra, **launch_env}, popen=self.popen),
                    pi_rpc_argv(executor.model, pi_provider(executor.provider),
                                thinking=executor.thinking, tools=self.tools),
                    dict(PI_RPC_ENV), redact,
                    output_path=root / "io" / "output.jsonl",
                    stderr_path=root / "io" / "stderr.log")
            except TimeoutError as exc:
                raise _Ended("timeout") from exc
            except (OSError, ValueError, TypeError, IsolationError) as exc:
                raise _Ended("runtime-error") from exc
            finally:
                if provisioned:
                    # Cleanup has its own bound: a spent deadline or a cancel must not stop it.
                    runtime.runner = lambda argv, **kwargs: self.runner(
                        argv, **{**kwargs, "timeout": COMMAND_SECONDS})
                    with self.cleanup():
                        runtime.remove(name)
