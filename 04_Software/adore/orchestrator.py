"""ADORE conductor for AEGIS and unverified direct implementation workflows."""

from __future__ import annotations

from collections.abc import Callable, Iterator
import contextlib
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from functools import wraps
import hashlib
import json
import os
from pathlib import Path
import re
from threading import Event, Thread
import time
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit
from uuid import uuid4

from adore import chatgpt, metrics, verification
from adore.aegis import (
    ALL_STAGES,
    AegisClient,
    AegisError,
    AegisProtocolError,
    AegisTask,
    AegisTaskError,
    AegisTimeoutError,
    allowed_transition,
    evidenced_transition,
    logged_stages,
    validate_payload_source,
)
from adore.branding import (
    DEFAULT_QUESTIONS_FILE,
    EXECUTOR_BASE_IMAGE,
    EXECUTOR_NAME,
)
from adore.capacity import admission_limit, initial_start_slots, occupied_slots
from adore.config import (
    Config,
    branch_naming_preview,
    egress_policy,
    load_config,
    requested_workflow,
    validate_budgets,
    verifier_model,
)
from adore.diagnosis import automatic_diagnosis
from adore.execution import (
    ContainerBackend,
    ExecutionBackend,
    ExecutionPaths,
    ExecutionRecoveryError,
    PreparationResultError,
    redact_output,
    run_preparation_step,
)
from adore.executor.base import READ_ONLY_TOOLS, Executor, GateRun, SessionOptions
from adore.executor.conversation import PiConversation
from adore.executor.diagnostics import record_diagnostics
from adore.executor.launcher import build_executor
from adore.forge import Comment, Forge, ForgeError, Ticket, build_forge
from adore.identity import AgentIdentity
from adore.instructions import InstructionDelivery, InstructionError, InstructionInbox
from adore.isolation import (
    CheckpointConflictError,
    CheckpointProtocolError,
    ContainerManager,
    IsolationError,
    WorktreeManager,
    build_container_env,
)
from adore.job_configuration import job_execution_config
from adore.local_process import LocalExecutionError, atomic_record, read_record
from adore.pi_providers import CHATGPT, ENDPOINT_KEY_VARIABLE, models_json, secret_names
from adore.polling import PollCadence
from adore.preparation import PreparationError, execution_policy, resolve_plan, validate_plan
from adore.prompts import PromptCatalog
from adore.repository_auth import project_runner
from adore.selection import ineligibility
from adore.state import (
    CLARIFICATION_BYTES,
    LockHeldError,
    RunState,
    StateError,
    StateStore,
    content_hash,
    derive_run_id,
)
from adore.util import (
    CommandResult,
    UnsafeFileError,
    in_quiet_hours,
    iso_to_datetime,
    load_env_file,
    output_tail,
    read_agent_file,
    run_command,
    strict_json_loads,
    utc_now_iso,
    write_agent_file,
)

WORKING_STAGES = tuple(stage for stage in ALL_STAGES if stage != "done")
RESETTABLE_STAGES = (*WORKING_STAGES, "publishing")
ACTIVE_LIFECYCLES = {
    "working", "parked-clarification", "awaiting-approval", "publishing", "in-review",
}
_REDACTIONS = (
    # The value is usually "<scheme> <credential>": redacting one word would keep
    # the credential. Quotes cover a header printed as JSON.
    re.compile(r"(?i)(authorization[\"']?\s*[:=]\s*[\"']?)"
               r"(?:(?:bearer|basic|token|digest)\s+)?\S+"),
    re.compile(r"(?i)(\bbearer\s+)[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"(?i)(token\s*[:=]\s*)(\S+)"),
    re.compile(r"(?i)(api[_-]?key\s*[:=]\s*)(\S+)"),
)
_MAX_EVIDENCE = 6000
_MAX_QUESTIONS_BYTES = 1024 * 1024
# Executor stderr shown with NO_STAGE_PROGRESS: the decisive line is usually the last.
_STDERR_TAIL_LINES = 20
_STDERR_TAIL_CHARS = 2000
# Space for a verdict in the approval comment, in the MR/PR description, which some
# forges limit to a few thousand characters, and in the evidence of a failure.
_VERDICT_COMMENT, _VERDICT_REVIEW, _VERDICT_FAILURE = 8000, 1000, 4000
# Valid only while the single-conductor lock prevents another process from
# reconciling a legitimately long-running stage as abandoned.
_STALE_WORKING_GRACE_SECONDS = 60


class _CheckpointHalted(IsolationError):
    """Conduction has settled cancellation, handoff or a checkpoint failure."""


def _sanitize(value: Any, limit: int | None = _MAX_EVIDENCE) -> str:
    """
    Render evidence with common credential forms redacted, keeping its end.
    limit: Characters kept from the end, or None to keep the whole text.
    """
    text = str(value).replace("\x00", "")
    for pattern in _REDACTIONS:
        text = pattern.sub(r"\1[REDACTED]", text)
    return text if limit is None else text[-limit:]


def _stderr_tail(stderr: str) -> str:
    """
    Last executor stderr lines without ANSI escapes, bounded for evidence.
    stderr: Gate stderr as read from the run's io directory.
    Returns: The last 20 lines within 2000 characters, or "" when stderr is blank.
    """
    return output_tail(stderr, lambda text: _sanitize(text, None),
                       lines=_STDERR_TAIL_LINES, chars=_STDERR_TAIL_CHARS)


def _head_and_tail(text: str, limit: int) -> str:
    """
    Bound text but keep its first line, which carries the failure sentence.
    text: Sanitized evidence.
    limit: Maximum length of the result.
    Returns: The text when it fits, otherwise its first line, "...", and its end.
    """
    if len(text) <= limit:
        return text
    head = text.split("\n", 1)[0][: limit // 2]
    marker = "\n...\n"
    return head + marker + text[-(limit - len(head) - len(marker)):]


def _task_type(ticket: Ticket, config: Config) -> str:
    """Map configured ticket labels to the AEGIS type vocabulary."""
    labels = set(ticket.labels)
    mappings = config.workflow.kind_labels
    fix_labels = {
        label for label, kind in mappings.items() if kind == "fix"
    } | {"bug", "fix", config.labels.selection.type_bug}
    change_labels = {
        label for label, kind in mappings.items() if kind == "change"
    } | {"change"}
    feature_labels = {
        label for label, kind in mappings.items() if kind == "feature"
    }
    if labels & fix_labels:
        return "fix"
    if labels & change_labels:
        return "change"
    if labels & feature_labels:
        return "feature"
    return config.workflow.default_kind


def _exclusive_run(method):
    """Serialize public lifecycle operations, including nested conductor calls."""
    @wraps(method)
    def controlled(self, run_id, *args, **kwargs):
        """Acquire the exact run before reading or changing its lifecycle."""
        identity = run_id.run_id if isinstance(run_id, RunState) else run_id
        with self._run_control(identity):
            return method(self, run_id, *args, **kwargs)
    return controlled


def _saved_execution(method):
    """Bind continuation operations to the exact job's saved execution plan."""
    @wraps(method)
    def configured(self, identity, *args, **kwargs):
        try:
            run = identity if isinstance(identity, RunState) else self.store.load(identity)
        except (FileNotFoundError, StateError):
            return method(self, identity, *args, **kwargs)
        with self._job_execution(run):
            return method(self, identity, *args, **kwargs)
    return configured


class Orchestrator:
    """
    Deterministic ADORE conductor.
    All collaborators are injectable, keeping driver, failure,
             notification, approval and publication behavior testable offline.
    """

    def __init__(
        self,
        config: Config,
        forge: Forge,
        store: StateStore,
        worktrees: WorktreeManager,
        containers: ContainerManager,
        executor: Executor,
        *,
        secrets: dict[str, str] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        log: Callable[[str], None] = print,
        backend: ExecutionBackend | None = None,
        chatgpt_token: Callable[[int], str] | None = None,
        on_delete: Callable[[str, Callable[[], None]], None] | None = None,
        prompts: PromptCatalog | None = None,
        resource_namespace: str | None = None,
    ) -> None:
        """
        Wire the conductor from production or fake collaborators.
        chatgpt_token: Source of a ChatGPT access token valid for the
                   given seconds; by default Pi in a helper container of this
                   project's image refreshes the server's sign-in.
        on_delete: Optional serialized projection/source deletion boundary.
        prompts: Shared eager prompt catalog; defaults to loading all resources.
        Raises PromptError: A required prompt resource cannot be loaded or validated.
        """
        self.prompts = prompts if prompts is not None else PromptCatalog()
        self.config = config
        self._job_run_id = ""
        self._job_project_config = None
        self._env_file = None
        self.forge = forge
        self.store = store
        self.worktrees = worktrees
        self.containers = containers
        if backend is None and config.execution.backend == "local":
            from adore.local_execution import LocalBackend

            backend = LocalBackend(config)
        self.backend = backend or ContainerBackend(containers)
        self.executor = executor
        self.secrets = secrets or {}
        self.sleep = sleep
        self.log = log
        self.identity = AgentIdentity(name=config.agent.name, slug=config.agent.slug)
        self.resource_namespace = (hashlib.sha256(
            os.path.normcase(str(store.root.resolve())).encode()).hexdigest()[:12]
            if resource_namespace is None else resource_namespace)
        if (self.resource_namespace
                and re.fullmatch(r"[0-9a-f]{12}", self.resource_namespace) is None):
            raise IsolationError("invalid project resource namespace")
        self.on_delete = on_delete
        self.on_admitted: Callable[[RunState], None] | None = None
        self.admission_guard: Callable[[], None] | None = None
        self.last_retry_reason = ""
        self.before_effect: Callable[[], object] | None = None
        self.run_scope: Callable[[str], Any] | None = None
        self.owned_run_id = ""
        self.run_available: Callable[[str], bool] = lambda run_id: True
        self._admission_targets: dict[int, tuple[str, str]] = {}
        self._admission_branches: dict[int, str] = {}
        self._admission_run_ids: dict[int, tuple[str, str]] = {}
        self.questions_file = config.executor.questions_file or DEFAULT_QUESTIONS_FILE
        self.chatgpt_token = chatgpt_token or (
            lambda seconds: chatgpt.bearer_token(
                chatgpt.NativeHelper(), chatgpt.credential_dir(), seconds))

    @classmethod
    def from_config(
        cls,
        config: Config,
        env_file: str | Path = ".env",
        *, cleanup_only: bool = False,
    ) -> Orchestrator:
        """
        Build the conductor with configured production collaborators.
        config: Validated runtime configuration.
        env_file: Secret file; direct callers default to cwd `.env`.
        cleanup_only: Native controls without current execution/tool identity.
        Returns: Production-wired orchestrator.
        """
        prompts = PromptCatalog()
        env = {**load_env_file(env_file), **os.environ}
        secrets = {key: env[key] for key in secret_names(config.executor, config.execution.backend)
                   if env.get(key)}
        backend = None
        if cleanup_only and config.execution.backend == "local":
            from adore.local_execution import LocalBackend

            backend = LocalBackend.for_cleanup(config)
        engine = cls(
            config=config,
            forge=build_forge(
                config.platform.kind, config.platform.repo,
                runner=project_runner(Path(env_file).parent, config), login=config.platform.login,
                organization=config.platform.organization, project=config.platform.project,
                area_path=config.platform.area_path,
                work_item_types=config.platform.work_item_types,
                closed_states=config.platform.closed_states,
            ),
            store=StateStore(config.state.store_root, config.agent.slug),
            worktrees=WorktreeManager(
                config.worktree.repo_path, config.worktree.root,
                git_name=config.agent.name, git_email=config.agent.email,
                namespace=hashlib.sha256(os.path.normcase(
                    str(Path(config.state.store_root).resolve())).encode()).hexdigest()[:12],
            ),
            containers=ContainerManager(
                config.container.runtime,
                config.container.image,
                config.container.uv_cache_volume,
                config.container.npm_cache_volume,
                run_args=config.container.run_args,
                system_packages=config.container.system_packages,
                egress=egress_policy(config),
                selinux_relabel=config.container.selinux_relabel,
            ),
            executor=build_executor(
                config.executor.model,
                config.executor.questions_file,
                provider=config.executor.provider,
                thinking=config.executor.thinking,
                models=models_json(config.executor, ENDPOINT_KEY_VARIABLE in secrets),
                internet=config.executor.internet,
                web_search=config.executor.web.search,
                prompts=prompts,
            ),
            secrets=secrets,
            backend=backend,
            prompts=prompts,
        )
        engine._env_file = Path(env_file)
        return engine

    @contextlib.contextmanager
    def _job_execution(self, run: RunState) -> Iterator[None]:
        """Scope saved settings and collaborators to one exclusively owned job."""
        if not run.execution or self._job_run_id == run.run_id:
            yield
            return
        if self._job_run_id:
            raise ExecutionRecoveryError("cannot bind two jobs to one conductor")
        try:
            config = job_execution_config(self.config, run.execution["plan"])
        except (PreparationError, KeyError, TypeError, ValueError) as exc:
            raise ExecutionRecoveryError("saved job execution configuration is invalid") from exc
        names = ("config", "worktrees", "containers", "backend", "executor", "secrets",
                 "questions_file")
        previous = {name: getattr(self, name) for name in names}
        self._job_project_config = self.config
        self._job_run_id = run.run_id
        try:
            self.config = config
            if config.executor.questions_file != previous["config"].executor.questions_file:
                self.questions_file = config.executor.questions_file or DEFAULT_QUESTIONS_FILE
            if self._env_file is not None:
                env = {**load_env_file(self._env_file), **os.environ}
                self.secrets = {key: env[key] for key in
                                secret_names(config.executor, config.execution.backend)
                                if env.get(key)}
            if isinstance(self.worktrees, WorktreeManager):
                self.worktrees = WorktreeManager(
                    config.worktree.repo_path, config.worktree.root, runner=self.worktrees.runner,
                    sleep=self.worktrees.sleep, git_name=config.agent.name,
                    git_email=config.agent.email, namespace=self.resource_namespace,
                )
            if isinstance(self.containers, ContainerManager):
                self.containers = ContainerManager(
                    config.container.runtime, config.container.image,
                    config.container.uv_cache_volume, config.container.npm_cache_volume,
                    runner=self.containers.runner, run_args=config.container.run_args,
                    system_packages=config.container.system_packages,
                    egress=egress_policy(config), selinux_relabel=config.container.selinux_relabel,
                )
            from adore.local_execution import LocalBackend

            if config.execution.backend == "local":
                if isinstance(self.backend, LocalBackend):
                    if any(getattr(config, section) != getattr(self.backend.config, section)
                           for section in ("execution", "local", "executor", "worktree")):
                        self.backend = LocalBackend(
                            config, context=self.backend.context,
                            controller=self.backend.controller, resolver=self.backend.resolver,
                        )
                elif isinstance(self.backend, ContainerBackend):
                    self.backend = LocalBackend(config)
            elif isinstance(self.backend, ContainerBackend | LocalBackend):
                # A saved container job keeps its container even after the
                # project switched to native execution.
                self.backend = ContainerBackend(self.containers)
            from adore.executor.launcher import PiExecutor

            if isinstance(self.executor, PiExecutor):
                self.executor = build_executor(
                    config.executor.model, config.executor.questions_file,
                    provider=config.executor.provider, thinking=config.executor.thinking,
                    models=models_json(config.executor, ENDPOINT_KEY_VARIABLE in self.secrets),
                    internet=config.executor.internet, web_search=config.executor.web.search,
                    prompts=self.prompts,
                )
            yield
        finally:
            previous["config"].budgets = config.budgets
            for name, value in previous.items():
                setattr(self, name, value)
            self._job_project_config = None
            self._job_run_id = ""

    # Main entries

    def run_loop(self) -> int:
        """Poll with independent run scopes, jitter and forge backoff."""
        cadence = PollCadence()
        try:
            while True:
                failed = None
                if in_quiet_hours(self.config.polling.quiet_hours):
                    self.log("quiet hours: polling paused")
                else:
                    try:
                        self.poll_once()
                        failed = False
                    except ForgeError as exc:
                        self.log(f"poll error (platform): {_sanitize(exc)}")
                        failed = True
                    except Exception as exc:  # noqa: BLE001 - the loop outlives one pass
                        # One run's unexpected failure must not end the daemon
                        # and strand every other run. An IsolationError from a
                        # checkpoint commit, or a KeyError from an executor
                        # command template carrying an unsupported brace, used
                        # to escape here and kill the process; the next start
                        # then failed the in-flight run as STALE_WORKING.
                        # KeyboardInterrupt is a BaseException and still stops
                        # the loop through the handler below.
                        self.log(f"poll error (unexpected): {_sanitize(exc)}")
                        failed = True
                self.sleep(cadence.next_delay(self.config.polling, failed=failed))
        except KeyboardInterrupt:
            self.log("interrupted; shutting down cleanly")
            return 0

    def poll_once(self, *, dry_run: bool = False,
                  ticket_iid: int | None = None, admit_only: bool = False,
                  reconcile: bool = True, workflow: str | None = None) -> dict[str, Any]:
        """
        Reconcile independently, reserve atomically, then conduct outside admission.
        ticket_iid: Positive explicit Start; monitoring pause is preserved.
        workflow: Optional manual aegis/direct override for this new job only.
        admit_only: Reserve without launching work, for process dispatch.
        """
        mode = requested_workflow(self.config.workflow.mode, workflow)
        if workflow is not None and ticket_iid is None:
            raise ValueError("workflow override requires a manual ticket")
        if ticket_iid is not None and (type(ticket_iid) is not int or ticket_iid < 1):
            raise ValueError("manual ticket identity must be a positive integer")
        if self.owned_run_id and (ticket_iid is None
                                  or self._run_id(ticket_iid) != self.owned_run_id):
            raise LockHeldError("single-run owners cannot poll or claim other tickets")
        summary: dict[str, Any] = dict(resumed=0, timed_out=0, notifications=0,
                                       approved=0, revised=0, done=0, picked=None)
        if not dry_run and reconcile and not admit_only and not self.owned_run_id:
            self._reconcile_runs(summary)
        if self.store.is_paused() and ticket_iid is None:
            summary["paused"] = True
            return summary
        ticket = (self.forge.get_ticket(ticket_iid) if ticket_iid is not None
                  else self._pick_ticket())
        if ticket is None or ticket_iid is not None and ticket.iid != ticket_iid:
            if ticket_iid is not None:
                summary["start_reason"] = "ticket_unavailable"
            return summary
        run_id = self._run_id(ticket.iid)
        # Never wait on a run while holding admission. A competing pickup of the
        # same ticket either observes the durable reservation or refuses its lock.
        with (self._run_control(run_id) if not dry_run else contextlib.nullcontext(),
              contextlib.ExitStack() as reservation):
            with self.store.admission_lock() if not dry_run else contextlib.nullcontext():
                if not dry_run and self.admission_guard is not None:
                    self.admission_guard()
                if self.store.is_paused() and ticket_iid is None:
                    summary["paused"] = True
                    return summary
                if not self._has_capacity(excluding=run_id):
                    summary["at_capacity"] = True
                    if ticket_iid is not None:
                        summary["start_reason"] = "at_capacity"
                    return summary
                reason = ineligibility(ticket, self.config, has_run=self.store.exists(run_id))
                if reason is not None:
                    if ticket_iid is not None:
                        summary["start_reason"] = reason
                    return summary
                if not dry_run:
                    reservation.enter_context(self.store.execution_slot(run_id))
                summary["picked"] = ticket.iid
                summary["run_id"] = run_id
            if dry_run:
                self.log(f"dry-run: would pick #{ticket.iid} '{ticket.title}'")
            else:
                try:
                    self._reserve_ticket(ticket, mode=mode)
                except AegisError as exc:
                    summary.update(picked=None, start_reason="workflow_unavailable",
                                   payload_error=_sanitize(exc))
                    self.log(f"target workflow preflight refused: {_sanitize(exc)}")
                    return summary
                if not admit_only:
                    self.conduct_run(run_id)
        return summary

    def _has_capacity(self, *, excluding: str = "") -> bool:
        """
        Count durable execution reservations and unsettled cleanup only.
        excluding: Exact run already controlled by this operation.
        Returns: Whether the current canonical project limit permits another reservation.
        """
        runs, invalid = self.store.run_inventory()
        if invalid:
            raise StateError("corrupt run state prevents safe capacity accounting")
        occupied = occupied_slots(self.store, runs)
        occupied.discard(excluding)
        return len(occupied) < admission_limit(self.config)

    @contextlib.contextmanager
    def _execution_slot(self, run_id: str) -> Iterator[None]:
        """
        Hold the run's execution slot, waiting out a capacity probe.
        Another conductor counting free places takes every slot lock for an
                    instant. Meeting that instant must not cost a resumed run
                    its launch, so a held slot is tried again for under a
                    second before it is reported as owned by someone else.
        Raises LockHeldError: When the slot stays held.
        """
        with contextlib.ExitStack() as held:
            for delay in (0.05, 0.1, 0.2, 0.4, None):
                try:
                    held.enter_context(self.store.execution_slot(run_id))
                    break
                except LockHeldError:
                    if delay is None:
                        raise
                    self.sleep(delay)
            yield

    def _reserve_execution(
        self, run: RunState, *, clarification: tuple[int, str] | None = None,
    ) -> bool:
        """Reserve a resumed executor place before any execution-side effects."""
        with self.store.admission_lock():
            if self.admission_guard is not None:
                self.admission_guard()
            if not self._has_capacity(excluding=run.run_id):
                return False
            if clarification:
                self.store.save_clarification(run, *clarification)
            run.lifecycle = "working"
            self.store.save(run)
            return True

    @contextlib.contextmanager
    def _run_control(self, run_id: str) -> Iterator[None]:
        """Combine kernel exclusion with WK-01 durable ownership/fencing."""
        if self.owned_run_id and self.owned_run_id != run_id:
            raise LockHeldError("single-run ownership target mismatch")
        if not self.run_available(run_id):
            raise LockHeldError("run has another durable owner")
        with self.store.run_lock(run_id):
            scope = (self.run_scope(run_id) if self.run_scope is not None
                     else contextlib.nullcontext())
            with scope:
                yield

    def configuration_revision(self) -> str:
        """
        Bind a process launch to exact source bytes or injected config.
        Returns: Lowercase SHA-256 configuration revision.
        """
        data = (self.config.source_path.read_bytes() if self.config.source_path is not None
                else json.dumps(self.config.to_dict(), sort_keys=True).encode())
        return hashlib.sha256(data).hexdigest()

    @_exclusive_run
    def conduct_run(self, run_id: str, *, config_revision: str | None = None) -> bool:
        """
        Conduct or reconcile one owned run, without claiming another ticket.
        run_id: Exact reserved run identity.
        config_revision: Optional exact loaded-configuration SHA-256 binding.
        Returns: True after handling this run; False when capacity defers an initial
                start or interrupted authority cannot safely be replayed.
        Raises ValueError: The bound configuration revision changed.
        Raises LockHeldError: The requested run belongs to another owner.
        """
        revision = self.configuration_revision()
        if config_revision is not None and config_revision != revision:
            raise ValueError("single-run configuration revision changed")
        if self.config.source_path is not None:
            parsed = load_config(self.config.source_path)
            if (json.dumps((parsed.to_dict(), parsed.raw), sort_keys=True, allow_nan=False)
                    != json.dumps((self.config.to_dict(), self.config.raw),
                                  sort_keys=True, allow_nan=False)
                    or self.configuration_revision() != revision):
                raise ValueError("single-run loaded configuration revision changed")
        run = self.store.load(run_id)
        if run.lifecycle != "working":
            summary = dict(resumed=0, timed_out=0, notifications=0, approved=0,
                           revised=0, done=0)
            self._reconcile_one(run, summary)
            return True
        if self.admission_guard is not None:
            self.admission_guard()
        dispatch = self.store.load_dispatch(run_id)
        if dispatch["status"] == "queued" and run.execution_pending:
            if dispatch["config_revision"] != revision:
                raise ValueError("single-run admitted configuration revision changed")
            if not self._activate_initial_dispatch(run, revision):
                return False
        else:
            self._fail_immediately(
                run, "STALE_WORKING", "execution interrupted; explicit retry required"
            )
            return False
        self._conduct(run, self._ticket_from_snapshot(run))
        return True

    def _activate_initial_dispatch(self, run: RunState, revision: str) -> bool:
        """
        Persist clock activation and consume initial authority before effects.
        run: Reserved job with no executor/task progress.
        revision: The queued dispatch revision being consumed.
        Returns: Whether forge claim completed; a failure remains explicit and stopped.
        """
        with contextlib.ExitStack() as activation:
            # Concurrent run children may reach this short transaction together.
            # Retry only brief local contention, holding no project lock while waiting.
            for attempt in range(25):
                try:
                    activation.enter_context(self.store.admission_lock())
                    break
                except LockHeldError:
                    if attempt == 24:
                        return False
                    time.sleep(0.02)
            if self.store.invalid_runs():
                raise StateError("corrupt run state prevents safe initial execution")
            occupied = initial_start_slots(self.store, self.store.list_runs())
            occupied.discard(run.run_id)
            if len(occupied) >= admission_limit(self.config):
                return False
            run.execution_pending = False
            self.store.save(run)
            self.store.save_dispatch(run.run_id, revision, started=True)
            self.store.journal(run.run_id, "execution-started", config_revision=revision)
        try:
            self.forge.remove_labels(run.ticket_iid, [self.config.labels.lifecycle.ready])
            self.forge.add_labels(run.ticket_iid, [self.config.labels.lifecycle.working])
        except ForgeError as exc:
            self._fail_without_notification(run, "FORGE_CLAIM", exc)
            return False
        return True

    def cancel(self, run_id: str, *, outcome: str = "cancelled") -> bool:
        """Request cancellation from a live owner or exclusively settle an idle run."""
        if self.owned_run_id and self.owned_run_id != run_id:
            raise LockHeldError("single-run ownership target mismatch")
        try:
            with self._run_control(run_id):
                return self._cancel_owned(run_id, outcome=outcome)
        except LockHeldError:
            return self.store.request_cancel(run_id)

    def _cancel_owned(self, run_id: str, *, outcome: str = "cancelled") -> bool:
        """Stop a run, remove resources, and retain its audit state."""
        try:
            run = self.store.load(run_id)
        except (FileNotFoundError, StateError):
            return False
        self.store.cancel_requested(run_id)
        self._teardown(run, remove_worktree=True)
        run.lifecycle = "failed" if outcome == "failed" else "cancelled"
        run.outcome = outcome
        self.store.save(run)
        self.store.clear_cancel_request(run_id)
        self.store.journal(run_id, "cancelled", outcome=outcome)
        self.store.clear_handoff_request(run_id)
        self._status(run)
        self._record_metrics(run)
        return True

    @_exclusive_run
    def delete(self, run_id: str, *, owned_resources: bool = False,
               retain_unpublished: bool = False, retain_history: bool = False) -> bool:
        """
        Delete verified resources under the run lock and publish deletion atomically.
        run_id: Selected stored run.
        owned_resources: Explicit cleanup authority despite native policy drift.
        retain_unpublished: Restart-only retention of an unproven occupied old ref.
        retain_history: Keep cancelled state, recorded IO and metrics after cleanup.
        Returns: Whether an unproven remote ref was retained for a fresh generation.
        Raises IsolationError: Ownership or cleanup cannot be confirmed; state is retained.
        """
        run = self.store.load(run_id)
        if retain_history and run.lifecycle != "cancelled":
            raise IsolationError("only cancelled history can be retained during restart cleanup")
        directory = self.store.run_dir(run_id)
        worktree = self.worktrees.path_for(run_id)
        if (run.run_id != run_id or run.lifecycle in {"handed-off", "handoff-pending"}
                or not self._owned_branch(run)
                or run.container != self._container_name(run_id)
                or directory.resolve() != directory.absolute()
                or (run.worktree and Path(run.worktree).resolve() != worktree.resolve())
                or (not run.worktree and worktree.exists())
                or (owned_resources and run.lifecycle not in {"failed", "cancelled"})):
            raise IsolationError("cleanup requires the job's own resources and stopped ownership")
        self.worktrees.verify_removal(run_id, run.branch)
        native = run.execution["plan"]["backend"] == "local"
        if native:
            resource = run.execution["resource"]
            if not resource:
                control = directory / "local-control"
                if control.exists() or control.is_symlink():
                    raise IsolationError("unrecorded native ownership must be inspected")
            elif (resource["worktree"] != run.worktree
                    or Path(resource["io"]) != self.store.run_dir(run_id) / "io"):
                raise IsolationError("native cleanup paths differ from the saved job")
            elif owned_resources:
                from adore.local_execution import LocalBackend

                backend = (self.backend if isinstance(self.backend, LocalBackend)
                           else LocalBackend.for_cleanup(self.config))
                plan = validate_plan(run.execution["plan"])
                backend.remove_owned(run.container, resource, plan["policy"]["local"])
            else:
                self.backend.remove(run.container, expected=resource)
        else:
            self.containers.release_owned(
                run.container, self.worktrees.repo_path, worktree, directory / "io",
                expected=run.execution.get("resource") or None,
            )
        # No checkpoint is authority to delete a present remote branch.
        retained = False
        if run.checkpoint_remote_commit:
            self.worktrees.remove_remote_branch(
                run.branch, run.checkpoint_remote_commit, self.config.delivery.target_branch
            )
        elif retain_unpublished and self.worktrees.remote_branch_head(run.branch):
            retained = True
        else:
            self.worktrees.remove_remote_branch(
                run.branch, "", self.config.delivery.target_branch, allow_absent=True
            )
        self.worktrees.remove(run_id, delete_branch=run.branch if run.worktree else None)
        if retain_history:
            return retained
        with self.store.admission_lock():
            metrics.delete_summary(self.config.metrics.db_path, run_id,
                                   self.config.metrics.export_jsonl)
            if self.on_delete is not None:
                self.on_delete(run_id, lambda: self.store.delete_run(run_id))
            else:
                self.store.delete_run(run_id)
        return retained

    @_exclusive_run
    def restart(self, run_id: str, expected_revision: str, *,
                workflow: str | None = None, admit_only: bool = False) -> dict[str, Any]:
        """
        Restart a stopped job, retaining cancelled generations as readable history.
        run_id: Stored failed or cancelled job.
        expected_revision: SHA-256 of the exact confirmed state bytes.
        workflow: Optional aegis/direct choice for the replacement job.
        admit_only: Return after durable admission for the independent run worker.
        Returns: Normal selected-ticket poll result under the same run ownership.
        Raises IsolationError: Changed/nonfailed state or unconfirmed cleanup.
        """
        requested_workflow(self.config.workflow.mode, workflow)
        with contextlib.ExitStack() as reservation:
            with self.store.admission_lock():
                if self.admission_guard is not None:
                    self.admission_guard()
                if not self._has_capacity(excluding=run_id):
                    return {"picked": None, "at_capacity": True, "start_reason": "at_capacity"}
                run = self.store.load(run_id)
                replacement = run_id
                if run.lifecycle == "cancelled":
                    base = derive_run_id(self.config.platform.kind, self.config.platform.repo,
                                         run.ticket_iid)
                    latest = self.store.latest_run_id(base)
                    if latest != run_id:
                        raise IsolationError("only the latest cancelled job can be restarted")
                    generation = 1 if latest == base else int(latest[len(base) + 2:]) + 1
                    replacement = f"{base}-r{generation}"
                    if len(replacement) > 160 or generation > 999_999_999:
                        raise IsolationError("ticket execution identity limit reached")
                reservation.enter_context(self.store.execution_slot(replacement))
            return self._restart_owned(run_id, expected_revision, workflow=workflow,
                                       replacement_run_id=replacement, admit_only=admit_only)

    def _restart_owned(self, run_id: str, expected_revision: str, *,
                       workflow: str | None = None, replacement_run_id: str = "",
                       admit_only: bool = False) -> dict[str, Any]:
        """Retain the execution reservation throughout verified abandonment."""
        from hashlib import sha256

        raw = (self.store.run_dir(run_id) / "state.json").read_bytes()
        run = self.store.load(run_id)
        if (not expected_revision or sha256(raw).hexdigest() != expected_revision
                or run.lifecycle not in {"failed", "cancelled"}):
            raise IsolationError("confirmed job changed; refresh Job details before restarting")
        ticket = self.forge.get_ticket(run.ticket_iid)
        if ticket is None or ticket.state != "opened":
            raise IsolationError("restart requires an open ticket")
        ready = self.config.labels.lifecycle.ready
        candidate = replace(ticket, labels=[*ticket.labels, ready])
        reason = ineligibility(candidate, self.config, has_run=False)
        if reason is not None:
            return {"picked": None, "start_reason": reason}
        preserve = run.lifecycle == "cancelled"
        if preserve and any(item.get("kind") != "instruction"
                            for item in run.notification_outbox):
            raise IsolationError("required cancellation notifications are still pending")
        previous_id = run_id if preserve else ""
        if not preserve:
            parents = [event.get("previous_run_id") for event in self.store.read_journal(run_id)
                       if event.get("event") == "restarted-from"]
            if parents:
                family = derive_run_id(self.config.platform.kind, self.config.platform.repo,
                                       run.ticket_iid)
                parent = parents[-1]
                if (not isinstance(parent, str) or parent == run_id
                        or not re.fullmatch(re.escape(family) + r"(?:-r[1-9][0-9]*)?", parent)):
                    raise IsolationError("restart predecessor evidence is invalid")
                if self.store.exists(parent):
                    previous_id = parent
        base = self._branch_name(replacement_run_id or run_id, run.ticket_iid)
        if not self._owned_branch(run):
            raise IsolationError("run branch ownership changed")
        head = self.worktrees.remote_branch_head(run.branch)
        if head and run.checkpoint_remote_commit and head != run.checkpoint_remote_commit:
            raise IsolationError("remote run branch changed outside ADORE")
        if (not preserve and run.worktree and (not head or run.checkpoint_remote_commit)
                and self._valid_admission_branch(run.branch)):
            selected = run.branch
        else:
            selected = self.worktrees.fresh_branch(base, validate=self._valid_admission_branch)
        # Nothing destructive happens until the replacement target is pinned and checked.
        try:
            target = self._admission_target(requested_workflow(self.config.workflow.mode, workflow))
        except AegisError as exc:
            self.log(f"restart {run_id} refused before cleanup: {_sanitize(exc)}")
            return {"picked": None, "start_reason": "workflow_unavailable",
                    "payload_error": _sanitize(exc)}
        cleanup = {"retain_history": True} if preserve else {}
        # Relabel before abandoning: a platform failure here leaves the old job
        # in place, and a refused cleanup puts the original labels back, so the
        # ticket never ends without a job and without its ready label.
        lifecycle = self.config.labels.lifecycle
        original = list(ticket.labels)
        stale = [label for label in (lifecycle.failed, lifecycle.working) if label in original]
        self.forge.add_labels(run.ticket_iid, [ready])
        try:
            self.forge.remove_labels(run.ticket_iid, [lifecycle.failed, lifecycle.working])
            retained = self.delete(run_id, owned_resources=True, retain_unpublished=True,
                                   **cleanup)
        except BaseException:
            try:
                if ready not in original:
                    self.forge.remove_labels(run.ticket_iid, [ready])
                if stale:
                    self.forge.add_labels(run.ticket_iid, stale)
            except ForgeError as exc:
                self.log(f"restart {run_id}: labels not restored: {_sanitize(exc)}")
            raise
        self._admission_targets[run.ticket_iid] = target
        self._admission_branches[run.ticket_iid] = selected
        self._admission_run_ids[run.ticket_iid] = (replacement_run_id or run_id, previous_id)
        try:
            dispatch = {"admit_only": True} if admit_only else {}
            result = self.poll_once(ticket_iid=run.ticket_iid, reconcile=False,
                                    workflow=workflow, **dispatch)
            if retained:
                result["unproven_branch_retained"] = True
            return result
        finally:
            self._admission_targets.pop(run.ticket_iid, None)
            self._admission_branches.pop(run.ticket_iid, None)
            self._admission_run_ids.pop(run.ticket_iid, None)

    @_exclusive_run
    @_saved_execution
    def retry(self, run_id: str, *, reprepare: bool = False) -> bool:
        """Explicitly re-arm a failed run without erasing history."""
        self.last_retry_reason = ""
        try:
            run = self.store.load(run_id)
        except (FileNotFoundError, StateError):
            return False
        if any(item.get("kind") != "instruction" for item in run.notification_outbox):
            self.log(f"retry {run_id}: required notification is still pending")
            return False
        if run.lifecycle != "failed":
            self.log(f"retry {run_id}: lifecycle is {run.lifecycle}, not failed")
            return False
        if reprepare:
            record = run.execution
            if (not record or not record["plan"]["selection"]
                    or record["attempts"] >= self.config.execution.preparation_max_attempts):
                self.log(f"retry {run_id}: no recipe or preparation replay limit reached")
                return False
        ticket = self.forge.get_ticket(run.ticket_iid)
        if ticket is None:
            self.log(f"retry {run_id}: ticket #{run.ticket_iid} no longer exists")
            return False
        if not self.config.delivery.require_human_approval and ticket.state != "opened":
            self._fail_immediately(run, "TICKET_CLOSED", "ticket closed before retry publication")
            return True
        if not self._reserve_execution(run):
            self.last_retry_reason = "at_capacity"
            self.log(f"retry {run_id}: project is at capacity")
            return False
        if reprepare:
            record["reprepare"] = True
            self.store.journal(
                run_id, "operator-reprepare-authorized", attempts=record["attempts"],
                note="All steps replay; retained worktree may contain partial effects",
            )
        try:
            self._revalidate_native_retry(run)
        except (IsolationError, PreparationError, OSError, ValueError) as exc:
            self._fail_immediately(run, "RETRY_REVALIDATION_FAILED", exc)
            return True
        if run.stage in {"done", "publishing"} and self._published(run):
            # The candidate already reached review: a later failure returns
            # there with no new validation, approval or AEGIS command.
            run.outcome = ""
            self.store.journal(run_id, "operator-retry", stage="done")
            self._enter_review(run)
            return True
        unverified = self._stopped_at_verification(run)
        if (not self.config.delivery.require_human_approval and not unverified
                and run.stage in {"done", "publishing"} and run.validation_evidence
                and not self._valid_automatic_evidence(run)):
            self._fail_immediately(
                run, "PUBLICATION_EVIDENCE_INVALID", "invalid validation evidence"
            )
            return True
        # A validated candidate waits at done; `reset --to publishing` points
        # retry at the same publication.
        resume_publication = (
            run.stage in {"done", "publishing"}
            and bool(run.validation_evidence) and not unverified
            and (bool(run.approval_presented_at)
                 or not self.config.delivery.require_human_approval)
        )
        if resume_publication:
            # EVERY fingerprint refuses a dirty tree, including the freshness
            # check just below, so leftover work is committed first.
            try:
                self._settle_worktree(run, "retry")
            except _CheckpointHalted:
                return True
            except IsolationError as exc:
                self._fail_immediately(run, "CHECKPOINT_FAILED", exc)
                return True
            approval_absent = (
                not run.approval_label_removed
                or self.config.delivery.approval_label not in ticket.labels
            )
            approval_ready = (self._approval_ready(run, ticket)
                              if self.config.delivery.require_human_approval
                              else self._automatic_publication_ready(run, ticket))
            if not approval_ready and (not approval_absent
                                       or not self.config.delivery.require_human_approval):
                # Freshness errors and candidate drift already fail or re-conduct.
                return True
            resume_publication = approval_ready
        run.lifecycle = "working"
        run.outcome = ""
        run.stage_failures = 0
        if not resume_publication:
            run.approval_presented_at = ""
            run.approval_label_removed = False
            if run.stage == "publishing":
                # The pointer has no AEGIS stage: conduct from the closed task.
                run.stage = "done"
        self.store.save(run)
        self.store.journal(run_id, "operator-retry", stage=run.stage)
        if resume_publication:
            self._publish(run, ticket)
        else:
            self._conduct(run, ticket)
        return True

    def _stopped_at_verification(self, run: RunState) -> bool:
        """
        Whether Retry has to conduct an AEGIS job at done instead of publishing its candidate.
        True while its verdict is missing or negative and no person approves it, and while the
                    task is being corrected or has to return to validate.
        """
        evidence = run.validation_evidence
        if run.workflow == "direct" or not evidence:
            return False
        if not self._task_closed(run):
            return True
        record = verification.saved_record(evidence)
        return (self._verifies() and not self.config.delivery.require_human_approval
                and verification.valid_evidence(evidence)
                and (record is None or record["result"] != verification.PASS))

    def _revalidate_native_retry(self, run: RunState) -> None:
        """
        Reconcile volatile native identity only on an explicit Retry.
        run: Failed job; task, resource, worktree and budgets are retained.
        Raises ExecutionRecoveryError: Stable configuration or saved plan changed.
        """
        if self.config.execution.backend != "local":
            return
        previous = validate_plan(run.execution["plan"])
        try:
            current = resolve_plan(self.config)
        except PreparationError as exc:
            if isinstance(exc.__cause__, LocalExecutionError):
                raise ExecutionRecoveryError(str(exc.__cause__)) from exc
            raise
        policy = deepcopy(previous["policy"])
        if previous["backend"] != "local":
            raise ExecutionRecoveryError("Retry cannot change the job execution backend")
        for key in ("environment_sha256", "executable", "executable_sha256"):
            policy["local"][key] = current["policy"]["local"][key]
        if policy != current["policy"]:
            changed = sorted(key for key in policy if policy[key] != current["policy"].get(key))
            raise ExecutionRecoveryError(
                "Retry execution settings changed: " + ", ".join(changed)
                + "; restore the saved host/account and settings"
            )
        plan_file = self.store.run_dir(run.run_id) / "execution-plan.json"
        saved = validate_plan(read_record(plan_file))
        if saved not in (previous, current):
            raise ExecutionRecoveryError("saved execution plan differs from the job")
        resource = run.execution["resource"]
        if resource:
            self.backend.revalidate_for_retry(run.container, resource, previous["policy"]["local"])
        atomic_record(plan_file, current)
        run.execution["plan"] = current
        self.store.save(run)
        self.store.journal(run.run_id, "native-environment-revalidated",
                           previous=previous["fingerprint"], current=current["fingerprint"],
                           executor=EXECUTOR_NAME)

    @_exclusive_run
    def reset(self, run_id: str, stage: str) -> bool:
        """Reset ADORE state only; the executor still owns the journal."""
        if stage not in RESETTABLE_STAGES:
            self.log(f"invalid stage {stage!r}; valid: {', '.join(RESETTABLE_STAGES)}")
            return False
        try:
            run = self.store.load(run_id)
        except (FileNotFoundError, StateError):
            return False
        if run.lifecycle in {"handed-off", "handoff-pending"}:
            self.log("human-owned run cannot be reset for automatic execution")
            return False
        if run.workflow == "direct" and stage not in {"build", "validate", "publishing"}:
            self.log("direct runs can reset only to build, validate or publishing")
            return False
        run.stage = stage
        run.lifecycle = "failed"
        run.stage_failures = 0
        run.outcome = f"reset to {stage}"
        self.store.save(run)
        self.store.journal(run_id, "reset", stage=stage)
        return True

    def cleanup(self) -> dict[str, Any]:
        """Clean eligible resources while retaining their exact run ownership."""
        with contextlib.ExitStack() as scopes:
            return self._cleanup_owned(scopes)

    def _cleanup_owned(self, scopes: contextlib.ExitStack) -> dict[str, Any]:
        """
        Remove this project's resources that no kept run still needs.
        Works only on run IDs this project owns (see
                 `_cleanup_run_ids`), so containers, proxies, networks and
                 worktrees of other projects stay even when they share the
                 slug, egress network prefix or worktree root. Active, failed,
                 human-owned and corrupt runs keep their resources; each
                 eligible run releases only what its own record names
                 (`release_owned`).
        Returns: Lock outcome, removed resources (sorted) and corrupt run IDs.
        """
        corrupt = self.store.invalid_runs()
        report: dict[str, Any] = {
            "lock_cleared": False,
            "lock_held_by": None,
            "containers_removed": [],
            "proxy_containers_removed": [],
            "egress_networks_removed": [],
            "worktrees_removed": [],
            "corrupt_runs": corrupt,
        }
        try:
            cleared = self.store.reclaim_stale_lock()
        except LockHeldError:
            cleared = False  # another process is reclaiming it right now
        if cleared:
            report["lock_cleared"] = True
        else:
            lock = self.store.lock_info()
            if lock is not None:
                report["lock_held_by"] = lock.get("pid", "unknown")
        if self.config.execution.backend == "local":
            eligible, runs = self._cleanup_run_ids(set(corrupt), scopes=scopes)
            for run_id in sorted(eligible):
                run = runs.get(run_id)
                if run is None or not run.execution.get("resource"):
                    continue  # Unrecorded native ownership cannot authorize cleanup.
                try:
                    self._verify_run_resources(run)
                    self.backend.remove(run.container, expected=run.execution["resource"])
                    self.worktrees.remove(run_id)
                except IsolationError as exc:
                    self.log(f"{run_id}: local cleanup retained: {_sanitize(exc)}")
                    continue
                report["worktrees_removed"].append(run_id)
            return report
        eligible, runs = self._cleanup_run_ids(set(corrupt), scopes=scopes)
        # A native job's resources are released by the local backend only.
        eligible -= {run_id for run_id, run in runs.items()
                     if run.execution["plan"]["backend"] == "local"}

        for run_id in sorted(eligible):
            run = runs[run_id]
            path = self.worktrees.path_for(run_id)
            try:
                self._verify_run_resources(run)
                released = self.containers.release_owned(
                    run.container, self.worktrees.repo_path, path, self._io_dir(run_id),
                    expected=run.execution.get("resource") or None,
                )
                for key, names in released.items():
                    report[key].extend(names)
                if path.is_dir():
                    self.worktrees.remove(run_id)
                    if not path.exists():
                        report["worktrees_removed"].append(run_id)
            except IsolationError as exc:
                self.log(f"{run_id}: cleanup retained: {_sanitize(exc)}")
        return report

    def _cleanup_run_ids(
        self,
        corrupt: set[str],
        *, scopes: contextlib.ExitStack | None = None,
    ) -> tuple[set[str], dict[str, RunState]]:
        """
        Pick this project's runs whose resources may be removed.
        Only runs with readable state in this project's store can be
                    eligible: a worktree directory or container without one
                    has no record to prove ownership, so it is never touched.
                    Active, failed, handed-off, handoff-pending and corrupt
                    runs are kept.
        corrupt: Run IDs whose persisted state fails to load.
        scopes: Holds each eligible run's control lock until cleanup ends.
        Returns: (eligible run IDs, loadable runs by ID).
        """
        runs = {run.run_id: run for run in self.store.list_runs()}
        protected = corrupt | {
            run_id for run_id, run in runs.items()
            if run.lifecycle in ACTIVE_LIFECYCLES
            or run.lifecycle in {"failed", "handed-off", "handoff-pending"}
        }
        owned = set(runs) | corrupt
        for run_id in owned - protected:
            try:
                self._verify_run_resources(runs[run_id])
            except IsolationError:
                protected.add(run_id)
        if scopes is not None:
            for run_id in sorted(owned - protected):
                try:
                    scopes.enter_context(self._run_control(run_id))
                except LockHeldError:
                    protected.add(run_id)
                    continue
                try:
                    current = self.store.load(run_id)
                except FileNotFoundError:
                    continue  # State removed meanwhile: its record still names the resources.
                except StateError:
                    protected.add(run_id)
                    continue
                runs[run_id] = current
                if (current.lifecycle in ACTIVE_LIFECYCLES
                        or current.lifecycle in {"failed", "handed-off", "handoff-pending"}):
                    protected.add(run_id)
        return owned - protected, runs

    def purge_resources(self) -> dict[str, Any]:
        """
        Release this project's own run resources before profile deletion.
        Touches only resources recorded for runs in this project's
                state store - never a name prefix or the shared worktree root,
                which other projects on the host may use. Human-owned
                (handed-off, handoff-pending) runs keep their container and
                worktree. The caller holds the conductor lock and has checked
                that no run is unfinished.
        Returns: Report with `containers_removed` (executor containers, each
                with its egress proxy and network), `worktrees_removed` and
                `worktrees_retained`.
        """
        report: dict[str, list[str]] = {
            "containers_removed": [], "worktrees_removed": [], "worktrees_retained": [],
        }
        for candidate in self.store.list_runs():
            with self._run_control(candidate.run_id):
                run = self.store.load(candidate.run_id)
                if (run.lifecycle in ACTIVE_LIFECYCLES
                        and run.lifecycle not in {"handed-off", "handoff-pending"}):
                    raise LockHeldError("profile cleanup cannot release unfinished run resources")
                path = self.worktrees.path_for(run.run_id)
                if run.lifecycle in {"handed-off", "handoff-pending"}:
                    if path.is_dir():
                        report["worktrees_retained"].append(run.run_id)
                    continue
                if (self.config.execution.backend != "local"
                        and run.execution["plan"]["backend"] == "local"):
                    report["worktrees_retained"].append(run.run_id)
                    continue
                self._verify_run_resources(run)
                if run.execution["plan"]["backend"] == "local":
                    try:
                        resource = run.execution.get("resource")
                        if not resource:
                            raise ExecutionRecoveryError("local cleanup identity missing")
                        self.backend.remove(run.container, expected=resource)
                        if path.is_dir():
                            self.worktrees.remove(run.run_id)
                            report["worktrees_removed"].append(run.run_id)
                    except IsolationError:
                        report["worktrees_retained"].append(run.run_id)
                    continue
                self.containers.release_owned(
                    run.container, self.worktrees.repo_path, path, self._io_dir(run.run_id),
                    expected=run.execution.get("resource") or None,
                )
                report["containers_removed"].append(run.container)
                if path.is_dir():
                    with contextlib.suppress(IsolationError):
                        self.worktrees.remove(run.run_id)
                    if not path.exists():
                        report["worktrees_removed"].append(run.run_id)
                    else:
                        report["worktrees_retained"].append(run.run_id)
        report["worktrees_retained"].sort()
        return report

    @_exclusive_run
    def handoff(self, run_id: str) -> bool:
        """
        Stop at an operator-owned safe boundary and preserve human-owned work.
        run_id: Existing run selected explicitly by the operator.
        Returns: True when durable ownership was transferred; False when unsafe.
        Note: The selected run is locked; active CLI handoff requests are queued.
        """
        try:
            run = self.store.load(run_id)
        except (FileNotFoundError, StateError):
            return False
        if run.lifecycle == "handed-off":
            if self.store.handoff_requested(run_id):
                self._handoff_notice(run)
            self.store.clear_handoff_request(run_id)
            return True
        if run.lifecycle in {"done", "cancelled"}:
            return False
        self._verify_run_resources(run)
        self.store.request_handoff(run_id)
        # Pending is durable before stop/checkpoint work. Human ownership is announced
        # only after the container has stopped and every Git mutation has finished.
        run.lifecycle = "handoff-pending"
        run.outcome = "handoff pending; wait before editing local work"
        run.approval_presented_at = ""
        run.approval_label_removed = False
        self.store.save(run)
        try:
            if run.container:
                self.backend.stop(run.container, expected=run.execution.get("resource") or None)
        except IsolationError as exc:
            self.log(f"handoff pending; container stop not verified: {_sanitize(exc)}")
            self.store.journal(run_id, "handoff-pending", evidence=_sanitize(exc))
            return False
        try:
            if not run.worktree or not self.worktrees.exists(run_id):
                raise IsolationError("local worktree unavailable; inspect preserved state")
            if run.workflow == "direct":
                self._consume_summary(run)
            created = self.worktrees.commit_all_if_dirty(
                run_id, f"WIP ADORE human handoff {run.active_task_id or run_id}",
                **({"exclude_paths": self._direct_exchanges()} if run.workflow == "direct" else {}),
            )
            self.store.journal(run_id, "checkpoint", created=created, reason="human handoff")
            self._push_checkpoint(run, handoff=True)
        except IsolationError as exc:
            run.checkpoint_error = _sanitize(exc, 2000)
            self.store.save(run)
        run.lifecycle = "handed-off"
        run.outcome = "human ownership; automatic execution disabled"
        self.store.save(run)
        self.store.journal(run_id, "handed-off", branch=run.branch, worktree=run.worktree,
                           task=run.active_task_id, remote=run.checkpoint_remote_commit,
                           error=run.checkpoint_error)
        self._handoff_notice(run)
        self.store.clear_handoff_request(run_id)
        self._status(run)
        self._record_metrics(run)
        return True

    def _handoff_notice(self, run: RunState) -> None:
        """Persist the takeover instructions without duplicating recovery notifications."""
        if any(item.get("kind") == "human-handoff" for item in run.notification_outbox):
            return
        if any(event.get("event") == "notification-delivered"
               and event.get("kind") == "human-handoff"
               for event in self.store.read_journal(run.run_id)):
            return
        instructions = (
            "This run uses the direct workflow. Read the repository's own instructions "
            "and the retained summary and questions before continuing. "
            if run.workflow == "direct" else
            f"AEGIS task: `{run.active_task_id or 'not created'}`\n\n"
            "Read AGENTS.md, run `python .agentic/aegis.py brief "
            f"{run.active_task_id or 'TASK-<id>'}` and read the full task journal before "
            "continuing. "
        )
        body = (
            f"{self.identity.tag} Human handoff complete. Automatic execution is disabled.\n\n"
            f"Work in progress; delivery is not approved by this handoff.\n\n"
            f"Branch: {self._checkpoint_branch_link(run)}\n"
            f"Remote checkpoint: `{run.checkpoint_remote_commit or 'not verified'}`\n"
            f"Local worktree: `{run.worktree}`\n"
            + instructions
            + "Fetch the branch only when the remote checkpoint is current; local files "
            "and uncommitted changes remain authoritative when publication failed.\n"
            + (f"Recovery limitation: {_sanitize(run.checkpoint_error)}\n"
               if run.checkpoint_error else "")
        )
        self._required_comment(run, "human-handoff", body, force_ticket=True)

    def _handoff_at_boundary(self, run: RunState) -> bool:
        """Consume an exact durable request before any further autonomous work."""
        try:
            requested = self.store.handoff_requested(run.run_id)
        except StateError as exc:
            self._fail_immediately(run, "HANDOFF_REQUEST_INVALID", exc)
            return True
        if requested:
            self.handoff(run.run_id)
        return requested

    # Selection and startup

    def _admission_target(self, mode: str) -> tuple[str, str]:
        """Pin the remote commit and validate companion metadata before admission."""
        branch = self.config.delivery.target_branch
        try:
            revision = self.worktrees.fetch_target(branch)
        except IsolationError as exc:
            raise AegisError(f"cannot fetch target origin/{branch}: {exc}") from exc
        if mode == "direct":
            return revision, "direct"
        try:
            payload = self.worktrees.read_aegis_payload(revision)
        except IsolationError as exc:
            raise AegisError(f"cannot read AEGIS target payload: {exc}") from exc
        if payload is None:
            if mode == "aegis":
                raise AegisError("explicit AEGIS selection requires a payload at the remote target")
            return revision, "direct"
        validate_payload_source(payload)
        return revision, "aegis"

    def _pick_ticket(self) -> Ticket | None:
        """
        Select the highest-priority ticket that satisfies readiness.
        The eligibility label is re-checked HERE rather than trusted
                    from the adapter's query. A server that silently drops an
                    unrecognised `labels=` filter answers with its whole open
                    backlog, and this is the boundary where ADORE decides what
                    to act on autonomously - a typo in `[labels.lifecycle]
                    ready` must select nothing, never everything. Gitea 1.25.4
                    was observed doing exactly that (live finding 2026-07-29);
                    GitHub was verified to filter correctly (2026-09-18) and
                    GitLab is unverified, which is precisely why the guard lives
                    here instead of in each adapter.
        Returns: The selected ticket, or None when none is eligible.
        """
        labels = self.config.labels
        candidates: list[Ticket] = []
        ready = self.forge.list_ready(labels.lifecycle.ready)
        bases = [derive_run_id(self.config.platform.kind, self.config.platform.repo, ticket.iid)
                 for ticket in ready]
        latest = self.store.latest_run_ids(bases)
        for ticket, base in zip(ready, bases, strict=True):
            # The shared rules also confirm the open state, the ready label and
            # the hold/exclude controls the forge filter cannot be trusted with.
            has_run = self.store.exists(latest[base])
            if ineligibility(ticket, self.config, has_run=has_run) is not None:
                continue
            candidates.append(ticket)
        order = labels.selection.priority_order()

        def rank(ticket: Ticket) -> tuple[int, int]:
            priority = next(
                (index for index, label in enumerate(order) if label in ticket.labels),
                len(order),
            )
            return priority, ticket.iid

        return min(candidates, key=rank) if candidates else None

    @staticmethod
    def _ticket_snapshot(ticket: Ticket) -> dict[str, Any]:
        """Build the normalized durable ticket snapshot."""
        return {
            "iid": ticket.iid,
            "title": ticket.title,
            "description": ticket.description,
            "labels": ticket.labels,
            "author": ticket.author,
            "web_url": ticket.web_url,
            "snapshotted_at": utc_now_iso(),
        }

    def _refresh_ticket_snapshot(
        self, run: RunState, ticket: Ticket, *, context: str
    ) -> bool:
        """
        Refresh a changed ticket snapshot and surface the drift.
        run: Persisted run whose source ticket was freshly observed.
        ticket: Fresh normalized forge ticket.
        context: Reconciliation point that observed the change.
        Returns: True when title or description changed since the last snapshot.
        """
        fresh_hash = content_hash(ticket.title, ticket.description)
        if fresh_hash == run.content_hash:
            return False
        # Snapshot first: a crash can cause a harmless repeated observation, never
        # a new hash that points at stale ticket content.
        self.store.save_ticket(run.run_id, self._ticket_snapshot(ticket))
        run.content_hash = fresh_hash
        self.store.save(run)
        self.store.journal(
            run.run_id,
            "ticket-content-refreshed",
            context=context,
            note=self.prompts.render("review/ticket-content-changed.md"),
        )
        return True

    def _reserve_ticket(self, ticket: Ticket, *, mode: str = "auto") -> RunState:
        """Initialize a reserved place outside admission, then durably acknowledge it."""
        run_id = self._run_id(ticket.iid)
        target = self._admission_targets.get(ticket.iid)
        revision, workflow = target if target is not None else self._admission_target(mode)
        branch = self._admission_branches.pop(ticket.iid, self._branch_name(run_id, ticket.iid))
        branch = self.worktrees.fresh_branch(branch, validate=self._valid_admission_branch)
        run = RunState(
            run_id=run_id, ticket_iid=ticket.iid, lifecycle="working", execution_pending=True,
            content_hash=content_hash(ticket.title, ticket.description),
            aegis_type=_task_type(ticket, self.config), branch=branch,
            base_ref=f"origin/{self.config.delivery.target_branch}",
            container=self._container_name(run_id),
        )
        comments = self.forge.list_comments(ticket.iid)
        run.last_seen_comment_id = max((item.id for item in comments), default=None)
        self._allocate_worktree(run, admission_revision=revision)
        try:
            run.workflow = workflow
            run.stage = "frame" if run.workflow == "aegis" else "build"
            self.store.save(run)
        except Exception:
            # No state names this worktree yet. Left behind, it would make every
            # later admission of the ticket fail on an existing path.
            self._discard_unadmitted_worktree(run)
            raise
        self.store.save_ticket(run_id, self._ticket_snapshot(ticket))
        self.store.save_dispatch(run_id, self.configuration_revision())
        self.store.journal(run_id, "picked", ticket=ticket.iid, title=ticket.title)
        self.store.journal(run_id, "admitted", config_revision=self.configuration_revision())
        if self._admission_run_ids.get(ticket.iid, ("", ""))[1]:
            previous = self._admission_run_ids[ticket.iid][1]
            try:
                self.store.journal(run_id, "restarted-from", previous_run_id=previous)
                self.store.journal(previous, "restart-admitted", new_run_id=run_id)
            except (StateError, OSError) as exc:
                self._fail_without_notification(run, "RESTART_HISTORY", exc)
                raise
        if self.on_admitted is not None:
            self.on_admitted(run)
        return run

    @_exclusive_run
    @_saved_execution
    def _conduct(self, run: RunState, ticket: Ticket, thread: str = "") -> None:
        """Provision and dispatch the recorded workflow to candidate approval."""
        if self.before_effect is not None:
            self.before_effect()
        if run.execution_pending:
            dispatch = self.store.load_dispatch(run.run_id)
            if dispatch["status"] != "queued":
                raise StateError("pending job has consumed dispatch authority")
            if not self._activate_initial_dispatch(run, dispatch["config_revision"]):
                return
        with self._execution_slot(run.run_id):
            if not self._refresh_budgets(run):
                return
            try:
                self._transient(run, "provision", lambda: self._provision(run))
            except (IsolationError, ForgeError) as exc:
                if self._cancel_if_requested(run):
                    return
                self._fail_immediately(run, "INFRASTRUCTURE_EXHAUSTED", exc)
                return
            if run.workflow == "direct":
                self._conduct_direct(run, ticket, thread)
                return
            execute = self._execute(run)
            client = AegisClient(
                execute,
                self.config.workflow.aegis_python,
                self._io_dir(run.run_id),
            )
            while run.lifecycle == "working":
                if self._handoff_at_boundary(run) or self._cancel_if_requested(run):
                    return
                try:
                    if run.active_task_id is None:
                        # Probe before task creation: unsupported payloads never consume tickets.
                        probe = client.probe()
                        task_id = client.create_task(ticket.title.strip(), run.aegis_type)
                        run.active_task_id = task_id
                        run.task_ids.append(task_id)
                        self.store.save(run)
                        self.store.journal(
                            run.run_id,
                            "aegis-task-created",
                            task=task_id,
                            version=probe.version,
                            schema=probe.schema,
                        )
                        self._checkpoint(run, f"ADORE create {task_id}")
                    else:
                        client.probe()
                    self._conduct_task(run, ticket, client, thread)
                    return
                except ExecutionRecoveryError as exc:
                    if self._cancel_if_requested(run):
                        return
                    self._fail_immediately(run, "INFRASTRUCTURE_EXHAUSTED", exc)
                    return
                except AegisProtocolError as exc:
                    # Protocol/version/schema/path violations are trust-boundary failures.
                    self._fail_immediately(run, "AEGIS_PROTOCOL", exc)
                    return
                except _CheckpointHalted:
                    return
                except IsolationError as exc:
                    # A checkpoint the task path does not settle itself: never
                    # leave the job working without an outcome.
                    self._fail_immediately(run, "CHECKPOINT_FAILED", exc)
                    return
                except AegisTaskError as exc:
                    self._fail_immediately(run, "AEGIS_FATAL", exc)
                    return
                except AegisTimeoutError as exc:
                    if not self._stage_failure(run, "AEGIS_TIMEOUT", exc):
                        return

    def _direct_exchanges(self) -> tuple[str, ...]:
        """Literal direct-only root summary and configured question paths."""
        return ("ADORE_SUMMARY.md", self.questions_file)

    def _consume_summary(self, run: RunState) -> None:
        """
        Durably retain sanitized summary text before authorizing owned removal.
        Raises IsolationError: A present executor artifact cannot be consumed safely.
        """
        artifact = self.worktrees.read_summary(run.run_id, max_chars=_MAX_EVIDENCE)
        if artifact is not None:
            run.validation_evidence["summary"] = _sanitize(artifact.text)
            self.store.save(run)
            self.worktrees.remove_summary(run.run_id, artifact)

    @staticmethod
    def _direct_completed(run: RunState) -> bool:
        """Only conductor-recorded implementation completion authorizes validate."""
        return run.validation_evidence.get("implementation") == "completed"

    def _conduct_direct(self, run: RunState, ticket: Ticket, thread: str = "") -> None:
        """
        Conduct bounded direct implementation attempts in one job conversation.
        Validate is conductor-owned and records explicitly unverified evidence;
                 a retained completion marker permits checkpoint recovery without Pi.
        run: Durable direct run with no AEGIS task bindings.
        ticket: Current source ticket.
        thread: Human clarification or review discussion for the next bounded attempt.
        """
        failure_context = ""
        integrated_again = False
        try:
            while run.lifecycle == "working":
                if self._handoff_at_boundary(run) or self._cancel_if_requested(run):
                    return
                if not self._refresh_budgets(run):
                    return
                completed = self._direct_completed(run) and run.stage != "build"
                budget = self._budget_exceeded(run, include_launch=not completed)
                if budget:
                    self._fail_immediately(run, "BUDGET_EXHAUSTED", budget)
                    return
                if not completed:
                    run.stage = "build"
                    run.validation_evidence = {
                        "summary": "", **verification.lasting_evidence(run.validation_evidence)}
                    run.candidate_fingerprint = ""
                    run.candidate_base_ref = ""
                    self.store.save(run)
                    self._status(run)
                    if run.lifecycle != "working":
                        return
                    try:
                        before = self.worktrees.worktree_progress_fingerprint(
                            run.run_id, exclude_paths=self._direct_exchanges(),
                        )
                    except IsolationError as exc:
                        self._fail_immediately(run, "WORKTREE_PROGRESS", exc)
                        return
                    result = self._launch_stage(run, ticket, None,
                                                failure_context=failure_context, thread=thread)
                    thread = ""
                    if self._cancel_if_requested(run):
                        return
                    # Recheck exchange path ownership even if a file asks to park.
                    try:
                        after = self.worktrees.worktree_progress_fingerprint(
                            run.run_id, exclude_paths=self._direct_exchanges(),
                        )
                        self._consume_summary(run)
                    except IsolationError as exc:
                        self._fail_immediately(run, "CHECKPOINT_FAILED", exc)
                        return
                    questions_path = Path(run.worktree) / self.questions_file
                    if result.has_questions or questions_path.exists():
                        questions = result.questions or self._read_questions(run)
                        self._checkpoint(run, "ADORE direct clarification")
                        self._park(run, questions)
                        return
                    if not result.ok or result.timed_out:
                        code = "EXECUTOR_TIMEOUT" if result.timed_out else "EXECUTOR_EXIT"
                        evidence = result.stderr or result.output or f"exit {result.exit_code}"
                        if not self._stage_failure(run, code, evidence, failure=result.failure):
                            return
                        failure_context = _sanitize(evidence)
                        continue
                    unchanged = False
                    if before == after:
                        try:
                            cumulative = self.worktrees.worktree_progress_fingerprint(
                                run.run_id, exclude_paths=self._direct_exchanges(),
                                base_ref=run.base_ref,
                            )
                            unchanged = cumulative == hashlib.sha256(b"").hexdigest()
                        except IsolationError as exc:
                            self._fail_immediately(run, "WORKTREE_PROGRESS", exc)
                            return
                    if unchanged:
                        self._fail_immediately(
                            run, "NO_CHANGES",
                            "Job has no retained product changes.\n"
                            + run.validation_evidence["summary"],
                        )
                        return
                    run.validation_evidence["implementation"] = "completed"
                    verification.close_findings(run.validation_evidence)
                    failure_context = ""  # Dealt with; a later correction has its own reason.
                    integrated_again = False
                    # Persist completion and its recovery stage in one state write:
                    # Retry must not spend another launch after durable success.
                    self._successful_transition(run, "build", "validate")
                    budget = self._budget_exceeded(run, include_launch=False)
                    if budget:
                        self._fail_immediately(run, "BUDGET_EXHAUSTED", budget)
                        return
                self._checkpoint(run, "ADORE direct implementation")
                if self._correct_stopped_candidate(run):
                    continue
                target = self._integrate_target(run)
                if not target:
                    if run.lifecycle != "working":
                        return
                    run.stage = "build"
                    run.validation_evidence.pop("implementation", None)
                    self.store.save(run)
                    failure_context = self.prompts.render("recovery/integration-conflict.md")
                    continue
                changed = self._file_count(run, final=True)
                budget = self._budget_exceeded(run, include_launch=False, measured=changed)
                if budget:
                    self._fail_immediately(run, "BUDGET_EXHAUSTED", budget)
                    return
                try:
                    run.candidate_fingerprint = self.worktrees.candidate_fingerprint(
                        run.run_id, run.base_ref,
                    )
                    run.candidate_base_ref = target
                    if not integrated_again and self.worktrees.ref_head(run.base_ref) != target:
                        # Another job fetched a newer target meanwhile. Integrate it before a
                        # verifier or a person looks. Only once for each session of the agent:
                        # a left-over process could move the reference each time. A later
                        # freshness check finds what moves after that.
                        integrated_again = True
                        continue
                except IsolationError as exc:
                    self._fail_immediately(run, "CANDIDATE_FINGERPRINT", exc)
                    return
                run.validation_evidence["changed_files"] = changed
                if self._verifies() and not self._verify_candidate(run, ticket):
                    continue
                self._successful_transition(run, run.stage, "done")
                if self.config.delivery.require_human_approval:
                    self._present_for_approval(run, ticket)
                elif self._automatic_publication_ready(run, ticket):
                    self._publish(run, ticket)
                return
        except _CheckpointHalted:
            return
        except ExecutionRecoveryError as exc:
            if not self._cancel_if_requested(run):
                self._fail_immediately(run, "INFRASTRUCTURE_EXHAUSTED", exc)
        except IsolationError as exc:
            self._fail_immediately(run, "CHECKPOINT_FAILED", exc)

    # Verification of a candidate by a second model

    def _verifies(self) -> bool:
        """Whether a second model checks the candidates of this project."""
        return self.config.verifier.enabled

    def _verify_candidate(self, run: RunState, ticket: Ticket) -> bool:
        """
        Have the stored candidate verified and act on the verdict.
        run: Direct run at validate, or AEGIS run at done, with its candidate fingerprint and
                    target commit.
        Returns: True when the candidate goes on to approval or publication. False when the
                    implementer has to correct it, it needs another verification or the job has
                    ended; the caller's loop then decides by the run's state.
        """
        evidence = run.validation_evidence
        record = verification.current_record(
            evidence, run.candidate_fingerprint, run.candidate_base_ref)
        detail = ""
        if record is None or record["result"] == verification.NOT_COMPLETED:
            evidence.pop("verification", None)
            self.store.save(run)  # The candidate outlives a conductor that stops now.
            try:
                changed = self._changed_by_itself(run)
            except IsolationError as exc:
                self._fail_immediately(run, "GIT_INTEGRATION", exc)
                return False
            if changed:
                record = self._verification_record(run, "changed")
            else:
                record, detail = self._run_verification(run, ticket)
                if not self._candidate_unchanged(run, record):
                    return False
            evidence["verification"] = record
            self.store.save(run)
            self.store.journal(run.run_id, "verification-result", **record)
        else:
            self._journal_saved_verdict(run, record)
        if record["result"] == verification.PASS:
            return True
        rejected = record["result"] == verification.CHANGES
        if (rejected and record["round"] < self.config.verifier.max_rounds
                and not self._correction_budget(run)):
            self._begin_correction(run, record)
            return False
        if self.config.delivery.require_human_approval:
            return True
        self._fail_immediately(
            run, "VERIFICATION_REJECTED" if rejected else "VERIFICATION_UNAVAILABLE",
            verification.verdict_text(record, _VERDICT_FAILURE) + detail,
            failure=record["reason"])
        return False

    def _journal_saved_verdict(self, run: RunState, record: dict[str, Any]) -> None:
        """
        Journal a verdict that an earlier conductor saved, when it stopped before it did so.
        The state loses the verdict with a correction; then only the journal can show it.
        """
        if not any(event.get("event") == "verification-result"
                   and record.items() <= event.items()
                   for event in self.store.read_journal(run.run_id)):
            self.store.journal(run.run_id, "verification-result", **record)

    def _run_verification(self, run: RunState, ticket: Ticket) -> tuple[dict[str, Any], str]:
        """
        Start the verifier, once more after an error that can be over a moment later.
        Returns: The record and what the operator can read about a failed session.
        Raises _CheckpointHalted: The job was cancelled or handed over meanwhile.
        """
        reason, verdict, model, detail = "", None, "", ""
        for delay in (None, self.config.recovery.retry_backoff_seconds[0]):
            if self._budget_exceeded(run, measured=0):
                launches = run.iterations >= self.config.budgets.max_iterations
                reason = reason or ("launch-budget" if launches else "budget")
                break
            if delay is not None:
                self.sleep(delay)
            self._halt_on_request(run)
            result, redact = self._launch_verifier(run, ticket)
            self._halt_on_request(run)  # It wins over an answer that arrived with it.
            reason, verdict = verification.read_result(result, redact)
            model = result.model or verifier_model(self.config)[0]
            shown = _stderr_tail(result.stderr) if reason else ""
            detail = "\n\n" + verification.literal_block(shown, 1000) if shown else ""
            if reason not in verification.TRANSIENT:
                break
        return self._verification_record(run, reason, verdict, model), detail

    @staticmethod
    def _verification_record(run: RunState, reason: str, verdict: dict[str, Any] | None = None,
                             model: str = "") -> dict[str, Any]:
        """The record of `verification.new_record` for the stored candidate."""
        return verification.new_record(
            reason, verdict, model=model,
            corrections=verification.corrections_made(run.validation_evidence),
            fingerprint=run.candidate_fingerprint, target=run.candidate_base_ref)

    def _halt_on_request(self, run: RunState) -> None:
        """Settle a waiting handoff or cancel request; `run` is outdated after that."""
        if self._handoff_at_boundary(run) or self._cancel_if_requested(run):
            raise _CheckpointHalted("the job was handed over or cancelled")

    def _launch_verifier(self, run: RunState,
                         ticket: Ticket) -> tuple[GateRun, Callable[[str], str]]:
        """
        Run one verifier session outside the job's conversation.
        Returns: Its result, and what masks the credentials of this session in a text. A
                    session that could not get its input or credentials failed.
        Raises ExecutionRecoveryError: The job's environment is not usable.
        """
        execute = self._execute(run)
        io_dir = self._io_dir(run.run_id)
        settings = self.config.verifier
        number = 1 + sum(
            event.get("event") == "stage-launch" and event.get("stage") == verification.CONTEXT
            for event in self.store.read_journal(run.run_id))
        run.iterations += 1
        self.store.save(run)
        self.store.journal(run.run_id, "stage-launch", stage=verification.CONTEXT,
                           attempt=number, task=None)
        execute, secrets, refused = self._session_credentials(
            run, execute, settings.timeout_seconds)
        target_redact = getattr(execute, "redact", str)

        def redact(text: str) -> str:
            """Mask the values that the job's environment and this session hold."""
            return redact_output(target_redact(text), secrets)
        if refused is not None:
            return refused, redact
        diff = io_dir / verification.DIFF_FILE
        options, grace = self._cancel_options(run, execute)
        if self.config.container.system_packages:
            options["package_secrets"] = secrets
        try:
            files, patch = self.worktrees.candidate_changes(run.run_id, run.candidate_base_ref)
            patch, cut = verification.bounded_patch(patch)
            write_agent_file(diff, patch)
            evidence, direct = run.validation_evidence, run.workflow == "direct"
            prompt = verification.question(
                self.prompts, iid=ticket.iid, title=ticket.title,
                description=ticket.description, files=files,
                report=evidence.get("summary" if direct else "reported_checks", ""), cut=cut,
                diff=f"{getattr(execute, 'paths', ExecutionPaths()).io}/{diff.name}",
                deviations=None if direct else [
                    _sanitize(item, 1000) for item in evidence["deviations"]])
            with self._watch_cancellation(run, grace=grace):
                result = self.executor.run_gate(
                    execute, run.worktree, io_dir, prompt, timeout=settings.timeout_seconds,
                    archive_stem=f"{verification.CONTEXT}-attempt-{number}",
                    session=SessionOptions(READ_ONLY_TOOLS, settings.model, settings.thinking),
                    **options)
        except ExecutionRecoveryError:
            raise
        except (IsolationError, OSError) as exc:
            result = GateRun(exit_code=1, stderr=f"Verification session: {exc}",
                             model=verifier_model(self.config)[0])
        finally:
            with contextlib.suppress(OSError):
                diff.unlink(missing_ok=True)
        self._journal_usage(run, verification.CONTEXT, result)
        self._journal_artifacts(run, verification.CONTEXT, result)
        return result, redact

    def _changed_by_itself(self, run: RunState) -> bool:
        """
        Whether the last verdict became void although the target did not move.
        Then something in the job's own environment changed the candidate during the session.
                    Another session could go on until one passes, so only a person can ask
                    for it. The target was fetched again since, so a reference that was
                    changed only in the shared clone does not count as moved.
        A changed AEGIS candidate returns to the agent first. Its sessions are no request for a
                    verification, and it could write the reference after the last fetch. So the
                    remote is asked, without a fetch: a target that moves on would otherwise
                    void each following verdict.
        Raises IsolationError: The target cannot be read.
        """
        direct = run.workflow == "direct"
        last = next((event for event in reversed(list(self.store.read_journal(run.run_id)))
                     if event.get("event") in {"verification-discarded", "verification-result"}
                     or event.get("event") == "stage-launch"
                     and (direct or event.get("stage") == verification.CONTEXT)), {})
        if last.get("event") != "verification-discarded":
            return False
        if direct or last.get("target") == run.candidate_base_ref:
            return last.get("target") == run.candidate_base_ref
        branch = run.base_ref.removeprefix("origin/")
        return last.get("target") == self._transient(
            run, "git-ls-remote", lambda: self.worktrees.remote_branch_head(branch))

    def _candidate_unchanged(self, run: RunState, record: dict[str, Any]) -> bool:
        """
        Check that a result still belongs to the stored candidate and target.
        Returns: False when either changed during the session: the result is void and the
                    new state must be integrated first. Also when Git failed, which fails
                    the job.
        """
        try:
            # A file that a left-over process wrote joins the candidate at the next checkpoint.
            current = None if self.worktrees.is_dirty(run.run_id) else (
                self.worktrees.candidate_fingerprint(run.run_id, run.base_ref),
                self.worktrees.ref_head(run.base_ref))
        except IsolationError as exc:
            self._fail_immediately(run, "CANDIDATE_FINGERPRINT", exc)
            return False
        if current == (run.candidate_fingerprint, run.candidate_base_ref):
            return True
        self.store.journal(run.run_id, "verification-discarded", **record)
        return False

    def _correction_budget(self, run: RunState) -> str:
        """
        The used-up budget that allows no correction, or "".
        An AEGIS correction takes two sessions: one returns the closed task, one corrects it.
                    Started with fewer, it would only lose the finished candidate.
        """
        return self._budget_exceeded(
            run, measured=0, launches=1 if run.workflow == "direct" else 2)

    def _begin_correction(self, run: RunState, record: dict[str, Any]) -> None:
        """
        Give a rejected candidate back to the implementer with the findings of its verdict.
        A Direct job returns to build. The journal of an AEGIS task belongs to the agent, so the
                    agent is asked to return the task, as after a change of the candidate.
        """
        verification.begin_correction(run.validation_evidence, record)
        if run.workflow == "direct":
            run.stage = "build"
        else:
            run.validation_evidence["agent_review_required"] = True
            run.candidate_fingerprint = run.candidate_base_ref = ""
        self.store.save(run)
        self.store.journal(run.run_id, "verification-correction", fingerprint=record["fingerprint"],
                           round=verification.corrections_made(run.validation_evidence))

    def _correct_stopped_candidate(self, run: RunState) -> bool:
        """
        Continue a job that its verdict stopped with one more correction.
        Only Retry brings a rejected candidate here without human approval. The check uses
                    the target of the verdict, so a target that moved since then costs no
                    second verification of a candidate that is known to be wrong.
        Returns: False when there is no rejection, or a person changed the candidate since.
                    True when the correction starts, or when the budget allows none: the job
                    then fails and keeps its candidate and verdict.
        Raises IsolationError: The candidate cannot be read.
        """
        record = verification.saved_record(run.validation_evidence)
        if (record is None or record["result"] != verification.CHANGES
                or not self._verifies() or self.config.delivery.require_human_approval
                or self.worktrees.candidate_fingerprint(run.run_id, record["target"])
                != record["fingerprint"]):
            return False
        self._journal_saved_verdict(run, record)
        budget = self._correction_budget(run)
        if budget:
            self._fail_immediately(run, "BUDGET_EXHAUSTED", budget)
        else:
            self._begin_correction(run, record)
        return True

    @staticmethod
    def _task_closed(run: RunState) -> bool:
        """
        Whether the saved evidence is that of a closed AEGIS task.
        A task that has to return to validate, and what a verification leaves behind for the
                    next candidate, are none.
        """
        evidence = run.validation_evidence
        return (bool(set(evidence) - verification.EVIDENCE_KEYS)
                and not evidence.get("agent_review_required"))

    def _conduct_task(
        self, run: RunState, ticket: Ticket, client: AegisClient, thread: str,
    ) -> None:
        """Supervise task work, stopping when checkpoint ownership is lost."""
        try:
            self._conduct_task_impl(run, ticket, client, thread)
        except _CheckpointHalted:
            return

    def _conduct_task_impl(
        self,
        run: RunState,
        ticket: Ticket,
        client: AegisClient,
        thread: str,
    ) -> None:
        """
        Run bounded, journal-authoritative stage attempts until approval.
        The agent owns repository checks and advances the task journal.
                 ADORE monitors valid transitions and records done for approval;
                 it never independently launches the test catalogue.
        """
        failure_context = ""
        while run.lifecycle == "working":
            if self._handoff_at_boundary(run) or self._cancel_if_requested(run):
                return
            if not self._refresh_budgets(run):
                return
            budget = self._budget_exceeded(run, include_launch=run.stage != "done")
            if budget:
                self._fail_immediately(run, "BUDGET_EXHAUSTED", budget)
                return
            try:
                task = self._task(client, run)
            except AegisTaskError as exc:
                if not self._stage_failure(run, "JOURNAL_INVALID", exc):
                    return
                failure_context = _sanitize(exc)
                continue
            previous = run.stage
            if not self._transition_accepted(run, previous, task):
                return
            if task.stage != previous:
                self._successful_transition(run, previous, task.stage)
                failure_context = ""
            run.stage = task.stage
            self.store.save(run)
            self._status(run)
            if run.lifecycle != "working":
                return
            if task.done:
                if (not self.config.delivery.require_human_approval
                        and self._task_closed(run)
                        and not self._valid_automatic_evidence(run)):
                    self._fail_immediately(
                        run, "PUBLICATION_EVIDENCE_INVALID", "invalid validation evidence"
                    )
                    return
                if self._verifies() and self._task_closed(run):
                    # A person, or a process that outlived its session, may have written files.
                    self._settle_worktree(run, "verification")
                    if self._correct_stopped_candidate(run):
                        continue
                if self._task_closed(run) and run.candidate_fingerprint:
                    try:
                        current = self.worktrees.candidate_fingerprint(run.run_id, run.base_ref)
                        target = self.worktrees.ref_head(run.base_ref)
                    except IsolationError as exc:
                        self._fail_immediately(run, "CANDIDATE_FINGERPRINT", exc)
                        return
                    if current != run.candidate_fingerprint or target != run.candidate_base_ref:
                        run.validation_evidence = self._return_to_validate(run)
                        run.candidate_fingerprint = ""
                        run.candidate_base_ref = ""
                        self.store.save(run)
                if run.validation_evidence.get("agent_review_required"):
                    if not self._launch_available(run):
                        return
                    result = self._launch_stage(
                        run,
                        ticket,
                        task,
                        failure_context=self.prompts.render(
                            "recovery/verification-route.md"
                            if verification.has_open_findings(run.validation_evidence)
                            else "recovery/revalidation-route.md", task_id=task.task_id,
                        ),
                        thread=thread,
                    )
                    thread = ""
                    if self._cancel_if_requested(run):
                        return
                    if result.has_questions:
                        self._park(run, result.questions)
                        return
                    if not result.ok:
                        if not self._stage_failure(
                            run,
                            "REVALIDATION_ROUTE_EXIT",
                            result.stderr or result.output,
                            stage="validate",
                        ):
                            return
                        continue
                    routed = self._task(client, run)
                    if routed.stage != "validate":
                        if not self._stage_failure(
                            run,
                            "REVALIDATION_ROUTE_MISSING",
                            f"task remained at {routed.stage}; expected validate",
                            stage="validate",
                        ):
                            return
                        continue
                    self._checkpoint(
                        run, f"ADORE route {run.active_task_id} to validation"
                    )
                    self._successful_transition(run, "done", "validate")
                    run.validation_evidence = verification.lasting_evidence(
                        run.validation_evidence)
                    self.store.save(run)
                    continue
                if not self._task_closed(run):
                    if not self._record_aegis_completion(run, task):
                        return
                    if not self._task_closed(run):
                        continue
                run.validation_evidence["deviations"] = list(task.deviations)
                self.store.save(run)
                if self._cancel_if_requested(run):
                    return
                if self._verifies() and not self._verify_candidate(run, ticket):
                    continue
                if self.config.delivery.require_human_approval:
                    self._present_for_approval(run, ticket)
                elif self._automatic_publication_ready(run, ticket):
                    self._publish(run, ticket)
                return
            if not self._launch_available(run):
                return
            if task.stage == "validate" and not self._integrate_target(run):
                # False also means the integration already failed the run. Launching
                # again would overwrite that failure with a second, unrelated one.
                if run.lifecycle != "working":
                    return
                failure_context = self.prompts.render("recovery/integration-conflict.md")
            try:
                progress_before = self.worktrees.worktree_progress_fingerprint(run.run_id)
            except IsolationError as exc:
                self._fail_immediately(run, "WORKTREE_PROGRESS", exc)
                return
            result = self._launch_stage(
                run,
                ticket,
                task,
                failure_context=failure_context,
                thread=thread,
            )
            thread = ""
            if self._cancel_if_requested(run):
                return
            if result.has_questions:
                self._park(run, result.questions)
                return
            if not result.ok:
                code = "EXECUTOR_TIMEOUT" if result.timed_out else "EXECUTOR_EXIT"
                evidence = result.stderr or result.output or f"exit {result.exit_code}"
                if not self._stage_failure(run, code, evidence, failure=result.failure):
                    return
                failure_context = _sanitize(evidence)
                continue
            try:
                updated = self._task(client, run)
            except AegisError as exc:
                if not self._stage_failure(run, "JOURNAL_INVALID", exc):
                    return
                failure_context = _sanitize(exc)
                continue
            if updated.stage == task.stage:
                questions = self._read_questions(run)
                if questions:
                    self._park(run, questions)
                    return
                try:
                    progress_after = self.worktrees.worktree_progress_fingerprint(run.run_id)
                except IsolationError as exc:
                    self._fail_immediately(run, "WORKTREE_PROGRESS", exc)
                    return
                added = updated.log[len(task.log):]
                if (progress_before != progress_after and added
                        and updated.log[:len(task.log)] == task.log
                        and all(entry.strip() for entry in added)):
                    self._checkpoint(
                        run, f"ADORE continue {run.active_task_id} {task.stage}"
                    )
                    self.store.journal(
                        run.run_id, "stage-continuation", stage=task.stage,
                        iteration=run.iterations, failed_attempts=run.stage_failures,
                        evidence=_sanitize("\n".join(added)),
                    )
                    failure_context = self.prompts.render(
                        "recovery/continuation.md", task_id=task.task_id,
                    )
                    continue
                evidence = f"executor exited zero but AEGIS remained at {task.stage}"
                tail = _stderr_tail(result.stderr)
                if tail:
                    evidence += "\nExecutor stderr (last lines):\n" + tail
                if not self._stage_failure(run, "NO_STAGE_PROGRESS", evidence):
                    return
                failure_context = self.prompts.render("recovery/no-progress.md")
                continue
            if not self._transition_accepted(run, task.stage, updated):
                return
            # A validated journal transition is authoritative before Git work:
            # reads and any checkpoint failure must show the stage actually reached.
            self._successful_transition(run, task.stage, updated.stage)
            failure_context = ""
            try:
                self._checkpoint(run, f"ADORE checkpoint {run.active_task_id} {task.stage}")
            except _CheckpointHalted:
                return
            except IsolationError as exc:
                self._fail_immediately(run, "CHECKPOINT_FAILED", exc)
                return
            if (task.stage == "validate" and updated.done
                    and not self._record_aegis_completion(run, updated, checkpoint=False)):
                return

    def _transition_accepted(
        self, run: RunState, previous: str, task: AegisTask
    ) -> bool:
        """
        Rule on one executor-authored stage transition.
        A documented transition passes. A forward JUMP is accepted
                    only when the durable journal carries a Log entry for every
                    stage it crossed, which separates an executor that ran the
                    whole task in one session - a contract deviation, with the
                    work actually done - from one that skipped stages, which
                    stays refused. Refusing both discarded completed, correct
                    work and produced a run `adore retry` could not clear,
                    because it replayed the same refusal (live finding
                    2026-09-18, GitHub pilot).

                    The deviation is recorded, never silently accepted, and the
                    terminal message for a genuine skip names the reset command
                    that clears it, since retry cannot.
        run: The run being conducted.
        previous: The stage ADORE last recorded.
        task: The task document the journal now reports.
        Returns: True when conduction may continue.
        """
        if allowed_transition(previous, task.stage):
            return True
        if evidenced_transition(previous, task.stage, task.log):
            self.store.journal(
                run.run_id,
                "stages-run-ahead",
                previous=previous,
                current=task.stage,
                crossed=sorted(logged_stages(task.log)),
            )
            self.log(
                f"{run.run_id}: executor ran {previous} -> {task.stage} in one "
                "session; the journal evidences every stage it crossed"
            )
            return True
        self._fail_immediately(
            run,
            "FORBIDDEN_STAGE_TRANSITION",
            f"AEGIS moved {previous} -> {task.stage} without a "
            f"journal entry for every stage crossed. `adore retry` will repeat "
            f"this refusal; inspect the journal, then clear it with "
            f"`adore reset {run.run_id} --to <stage> --force`.",
        )
        return False

    def _task(self, client: AegisClient, run: RunState) -> AegisTask:
        """Read and bind the active AEGIS task to immutable run identity."""
        if run.active_task_id is None:
            raise AegisProtocolError("run has no active AEGIS task")
        task = client.task_status(run.active_task_id)
        if task.branch != run.branch:
            raise AegisProtocolError(
                f"AEGIS task branch {task.branch!r} does not match {run.branch!r}"
            )
        if task.task_type != run.aegis_type:
            raise AegisProtocolError(
                f"AEGIS task type {task.task_type!r} does not match {run.aegis_type!r}"
            )
        return task

    def _launch_stage(
        self,
        run: RunState,
        ticket: Ticket,
        task: AegisTask | None,
        *,
        failure_context: str = "",
        thread: str = "",
    ) -> GateRun:
        """Launch one bounded process in the job's implementation conversation."""
        if self._handoff_at_boundary(run):
            raise _CheckpointHalted("human handoff requested")
        pending = self.store.pending_clarification(run)
        if pending:
            thread = pending[1]
        execute = self._execute(run)
        io_dir = self._io_dir(run.run_id)
        io_dir.mkdir(parents=True, exist_ok=True)
        current_context = content_hash(ticket.title, ticket.description)
        conversation = PiConversation(
            io_dir, Path(run.worktree), getattr(execute, "paths", ExecutionPaths()),
            required=run.iterations > 0,
            context_key=current_context,
        )
        run.iterations += 1
        self.store.save(run)
        self.store.journal(
            run.run_id,
            "stage-launch",
            stage=run.stage,
            attempt=run.stage_failures + 1,
            task=run.active_task_id,
        )
        timeout = self.config.workflow.stage_timeout_overrides.get(
            run.stage, self.config.budgets.per_gate_timeout_seconds
        )
        execute, secrets, refused = self._session_credentials(run, execute, timeout)
        if refused is not None:
            return refused
        options, cancel_grace = self._cancel_options(run, execute)
        # A session that only returns a verified task does nothing with a message.
        returning = task is not None and task.done and (
            self._verifies() or verification.has_open_findings(run.validation_evidence))
        instructions = None if returning else InstructionDelivery(
            InstructionInbox(self.store.run_dir(run.run_id)), self.prompts,
            on_delivery=lambda: self._record_instruction_deliveries(run),
            report=lambda notice: self._instruction_notice(run, notice),
        )
        messages = "" if instructions is None else instructions.suffix
        self._record_instruction_deliveries(run)
        with self._watch_cancellation(run, grace=cancel_grace):
            result = self.executor.run_gate(
                execute,
                run.worktree,
                self._io_dir(run.run_id),
                (self._direct_prompt(run, ticket, failure_context, thread, messages,
                                     continuing=conversation.resuming
                                     and not conversation.context_changed)
                 if task is None else self._stage_prompt(
                     run, ticket, task, failure_context, thread, messages,
                     continuing=conversation.resuming and not conversation.context_changed)),
                timeout=timeout,
                archive_stem=f"{run.stage}-attempt-{run.stage_failures + 1}",
                instructions=instructions,
                context_key=current_context,
                **({"package_secrets": secrets}
                   if self.config.container.system_packages else {}),
                **options,
            )
        if pending and result.ok and not result.timed_out:
            run.last_seen_comment_id = pending[0]
            self.store.save(run)
        self._record_instruction_deliveries(run)
        if any(item.get("kind") == "instruction" for item in run.notification_outbox):
            self._retry_outbox(run)
        self._journal_usage(run, run.stage, result)
        self._journal_artifacts(run, run.stage, result)
        if self._handoff_at_boundary(run):
            # The executor has exited, so no container writer can race human ownership.
            raise _CheckpointHalted("human handoff requested")
        return result

    def _session_credentials(
        self, run: RunState, execute: Any, timeout: float,
    ) -> tuple[Any, dict[str, str], GateRun | None]:
        """
        Give one session the credentials that its target does not hold.
        execute: Target bound to the job's environment.
        timeout: Time limit of the session in seconds.
        Returns: The target to use, every known model credential for redaction, and the
                    failed result when the provider's sign-in is not usable.
        """
        if self.config.executor.provider != CHATGPT:
            return execute, dict(self.secrets), None
        # The server's ChatGPT sign-in never enters the container: this session
        # alone receives an access token that outlives its time limit.
        try:
            token = self.chatgpt_token(timeout + chatgpt.TOKEN_MARGIN_SECONDS)
        except chatgpt.ChatGptError as exc:
            self.log(f"{run.run_id}: ChatGPT token unavailable ({exc.code})")
            return execute, {}, GateRun(
                exit_code=1, stderr=f"ChatGPT sign-in: {exc.sentence()}", failure="sign-in")
        credential = {chatgpt.TOKEN_VARIABLE: token}
        execute = self.backend.bind(
            run.container, {**self._container_env(run), **credential},
            run.execution.get("resource") or None, secrets=(token,))
        return execute, {**self.secrets, **credential}, None

    def _cancel_options(self, run: RunState, execute: Any) -> tuple[dict[str, Any], float | None]:
        """
        Let an executor that watches the cancel marker itself end its session.
        Returns: The option for `run_gate`, and the grace that it gets (Pi over RPC sends
                    `abort`) before the container is stopped underneath it.
        """
        grace_of = getattr(self.executor, "cancel_grace_seconds", None)
        grace = grace_of(execute) if grace_of is not None else None
        return {} if grace is None else {"cancel": self._cancel_check(run)}, grace

    @contextlib.contextmanager
    def _watch_cancellation(self, run: RunState, *, grace: float | None = None) -> Iterator[None]:
        """
        Interrupt the owned backend while an agent stage blocks.
        run: Active run whose durable cancellation marker is observed.
        grace: Optional executor abort grace before interrupting its backend.
        Note: Callers recheck the marker after execution before accepting its result.
        """
        watch_done = Event()

        def interrupt_on_cancel() -> None:
            """Stop only this run's command when its marker appears."""
            while not watch_done.wait(0.2):
                try:
                    if not self.store.cancel_requested(run.run_id):
                        continue
                    if grace is not None and watch_done.wait(grace):
                        return
                    self.backend.interrupt(
                        run.container, expected=run.execution.get("resource") or None,
                    )
                except (StateError, IsolationError) as exc:
                    self.log(f"cancel interruption failed: {_sanitize(exc)}")
                return

        watcher = None
        if run.lifecycle == "working":
            watcher = Thread(target=interrupt_on_cancel, daemon=True)
            watcher.start()
        try:
            yield
        finally:
            watch_done.set()
            if watcher is not None:
                watcher.join(timeout=21)

    def _cancel_check(self, run: RunState) -> Callable[[], bool]:
        """
        Build the cancel check an executor polls during its gate.
        Same rule as the interrupt watcher: an unreadable marker is
                    logged once and then no longer consulted; the conductor's
                    own check after the gate decides how to proceed.
        run: The running run.
        Returns: A callable returning True once a cancel was requested.
        """
        broken = Event()

        def requested() -> bool:
            if broken.is_set():
                return False
            try:
                return self.store.cancel_requested(run.run_id)
            except StateError as exc:
                broken.set()
                self.log(f"cancel check failed: {_sanitize(exc)}")
                return False

        return requested

    def _stage_prompt(
        self,
        run: RunState,
        ticket: Ticket,
        task: AegisTask,
        failure_context: str,
        thread: str,
        instructions: str = "",
        *,
        continuing: bool = False,
    ) -> str:
        """Compose a stage-bounded prompt without duplicating AEGIS procedure."""
        aegis = "python .agentic/aegis.py"
        parts = [
            self.prompts.render("stage/intro.md"),
            self.prompts.render("stage/active-task.md", task_id=task.task_id,
                                stage=task.stage),
            self.prompts.render("stage/instructions.md"),
            self.prompts.render("stage/journal.md"),
            self.prompts.render("stage/autopilot.md"),
            self.prompts.render("stage/completion.md", aegis=aegis, task_id=task.task_id),
            self.prompts.render("stage/single-stage.md"),
        ]
        parts.insert(1, self.prompts.render("stage/resume.md") if continuing else
                     self.prompts.render("stage/ticket.md", iid=str(ticket.iid),
                                         title=ticket.title,
                                         description=ticket.description.strip()))
        if task.stage == "frame":
            parts.append(self.prompts.render("stage/frame.md"))
        if failure_context:
            parts.append(self.prompts.render(
                "stage/recovery-context.md", context=_sanitize(failure_context),
            ))
        findings = "" if task.done else verification.correction_prompt(
            self.prompts, run.validation_evidence, task.task_id)
        if findings:
            parts.append(findings)
        if thread:
            parts.append(self.prompts.render("stage/human-thread.md", thread=thread))
        if instructions:
            parts.append(instructions)
        parts.extend(self._execution_notices())
        parts.append(self.prompts.render(
            "stage/closing.md", questions_file=self.questions_file,
            aegis=aegis, task_id=task.task_id,
        ))
        return "\n\n".join(parts)

    def _execution_notices(self) -> list[str]:
        """Preserve the shared container permission/network paragraph byte-for-byte."""
        if self.config.execution.backend != "container":
            return []
        permission = self.prompts.render(
            "stage/packages-enabled.md" if self.config.container.system_packages
            else "stage/packages-disabled.md",
        )
        return [permission + self.prompts.render(
            "stage/network.md", mode=egress_policy(self.config).mode,
        )]

    def _direct_prompt(
        self, run: RunState, ticket: Ticket, failure_context: str, thread: str,
        instructions: str = "",
        *, continuing: bool = False,
    ) -> str:
        """
        Compose a complete direct implementation request using literal ticket data.
        run: Run identity retained at the shared launch boundary.
        ticket: Ticket title and description, never parsed as templates.
        failure_context: Sanitized evidence from the preceding failed attempt.
        thread: Human discussion passed to this conversation.
        instructions: Snapshot wrappers included only in this attempt prompt.
        Returns: The implementation request and applicable execution notices.
        """
        parts = [
            self.prompts.render("direct/implementation.md", questions_file=self.questions_file),
            (self.prompts.render("stage/resume.md") if continuing else
             self.prompts.render("stage/ticket.md", iid=str(ticket.iid), title=ticket.title,
                                 description=ticket.description.strip())),
        ]
        if failure_context:
            parts.append(self.prompts.render("stage/recovery-context.md",
                                             context=_sanitize(failure_context)))
        findings = verification.correction_prompt(self.prompts, run.validation_evidence)
        if findings:
            parts.append(findings)
        if thread:
            parts.append(self.prompts.render("stage/human-thread.md", thread=thread))
        if instructions:
            parts.append(instructions)
        parts.extend(self._execution_notices())
        return "\n\n".join(parts)

    def _successful_transition(self, run: RunState, previous: str, current: str) -> None:
        """Reset the per-stage counter only after durable stage progress."""
        self.store.journal(
            run.run_id,
            "stage-advanced",
            previous=previous,
            current=current,
            stage=current,
            failed_attempts=run.stage_failures,
        )
        run.stage_failures = 0
        run.stage = current
        self.store.save(run)

    def _checkpoint(self, run: RunState, message: str) -> None:
        """Create a durable local checkpoint and optionally publish WIP progress."""
        self._verify_run_resources(run)
        progress = self.config.delivery.publish_checkpoints and run.lifecycle != "publishing"
        if run.workflow == "direct":
            self._consume_summary(run)
        created = self.worktrees.commit_all_if_dirty(
            run.run_id, f"WIP {message}" if progress else message,
            **({"exclude_paths": self._direct_exchanges()} if run.workflow == "direct" else {}),
        )
        self.store.journal(run.run_id, "checkpoint", message=message, created=created)
        if progress:
            self._push_checkpoint(run)

    def _checkpoint_branch_link(self, run: RunState) -> str:
        """Render an adapter-neutral branch link from the trusted ticket snapshot."""
        try:
            snapshot = self.store.load_ticket(run.run_id)
        except (OSError, StateError):
            return f"`{run.branch}`"
        url = str(snapshot.get("web_url", ""))
        parsed = urlsplit(url)
        separator = "/-/issues/" if self.config.platform.kind == "gitlab" else "/issues/"
        if (parsed.scheme in {"http", "https"} and parsed.netloc
                and not parsed.username and not parsed.password and separator in parsed.path):
            project = parsed.path.split(separator, 1)[0]
            route = {"gitlab": "/-/tree/", "github": "/tree/", "gitea": "/src/branch/"}
            link = urlunsplit((parsed.scheme, parsed.netloc,
                              project + route[self.config.platform.kind]
                              + quote(run.branch, safe=""),
                              "", ""))
            return f"[{run.branch}]({link})"
        return f"`{run.branch}`"

    def _push_checkpoint(self, run: RunState, *, handoff: bool = False) -> None:
        """Publish bounded WIP progress; stop on remote ownership loss."""
        self._verify_run_resources(run)
        if not run.branch or run.branch == self.config.delivery.target_branch:
            error = "checkpoint branch must differ from target"
            if handoff:
                raise CheckpointConflictError(error)
            self._fail_immediately(run, "REMOTE_CHECKPOINT_CONFLICT", error)
            raise _CheckpointHalted(error)
        attempts = self.config.recovery.max_transient_retries
        last = ""
        for index in range(attempts):
            try:
                head = self.worktrees.push_checkpoint(
                    run.run_id, run.branch, run.checkpoint_remote_commit
                )
                run.checkpoint_remote_commit = head
                run.checkpoint_error = ""
                self.store.save(run)
                self.store.journal(run.run_id, "checkpoint-pushed", branch=run.branch,
                                   commit=head, work_in_progress=True)
                return
            except (CheckpointConflictError, CheckpointProtocolError) as exc:
                run.checkpoint_error = _sanitize(exc, 2000)
                self.store.save(run)
                if handoff:
                    raise
                code = ("REMOTE_CHECKPOINT_CONFLICT" if isinstance(exc, CheckpointConflictError)
                        else "REMOTE_CHECKPOINT_PROTOCOL")
                self._fail_immediately(run, code, exc)
                raise _CheckpointHalted("remote checkpoint ownership lost") from exc
            except IsolationError as exc:
                last = _sanitize(exc, 2000)
                if index + 1 < attempts:
                    delays = self.config.recovery.retry_backoff_seconds
                    self.sleep(delays[min(index, len(delays) - 1)])
        changed = run.checkpoint_error != last
        run.checkpoint_error = last
        self.store.save(run)
        self.store.journal(run.run_id, "checkpoint-push-failed", branch=run.branch,
                           remote=run.checkpoint_remote_commit, evidence=last)
        if handoff:
            return
        if changed:
            self._required_comment(run, "checkpoint-push-failed",
                f"{self.identity.tag} Work in progress: remote checkpoint is stale. "
                "Local commits and evidence are preserved. "
                f"Branch: {self._checkpoint_branch_link(run)}. "
                f"Last verified remote commit: `{run.checkpoint_remote_commit or 'none'}`. "
                f"Bounded push attempts failed: {last}", force_ticket=True)
            if run.lifecycle == "failed":
                raise _CheckpointHalted("checkpoint notification failed")

    # Integration, validation, approval and publication

    def _integrate_target(self, run: RunState) -> str:
        """
        Fetch and integrate the target before each final validation.
        Returns: The target commit that the candidate now contains, or "" when it could not be
                    integrated.
        """
        try:
            self._transient(run, "git-fetch", self.worktrees.fetch)
            target = self.worktrees.ref_head(run.base_ref)
            result = self.worktrees.merge(run.run_id, run.base_ref)
        except _CheckpointHalted:
            return ""
        except IsolationError as exc:
            self._fail_immediately(run, "GIT_INTEGRATION", exc)
            return ""
        if result.ok:
            self._checkpoint(run, f"ADORE integrate {run.base_ref}")
            return target
        evidence = result.stderr or result.stdout or "target merge reported conflicts"
        self._stage_failure(run, "INTEGRATION_CONFLICT", evidence)
        return ""


    def _record_aegis_completion(
        self, run: RunState, task: AegisTask, *, checkpoint: bool = True,
    ) -> bool:
        """
        Record the agent's done journal and exact candidate without running tests.
        A candidate without the newest known target is not recorded: another job fetched it
                    during the validation, or the agent closed the task before ADORE integrated
                    anything. The agent then has to return the task to validate.
        Returns: False when the job failed.
        """
        if checkpoint:
            self._checkpoint(run, f"ADORE completed {run.active_task_id}")
        try:
            target = self.worktrees.ref_head(run.base_ref)
            integrated = self.worktrees.contains(run.run_id, target)
            fingerprint = self.worktrees.candidate_fingerprint(run.run_id, run.base_ref)
        except IsolationError as exc:
            self._fail_immediately(run, "CANDIDATE_FINGERPRINT", exc)
            return False
        if not integrated:
            run.validation_evidence = self._return_to_validate(run)
            run.candidate_fingerprint = run.candidate_base_ref = ""
            self.store.save(run)
            self.log(f"{run.run_id}: the target moved on to {target[:12]} before the task was "
                     "closed; it is integrated and validated again")
            return True
        run.validation_evidence = {
            "source": "agent-aegis-journal", "stage": "done", "task_id": task.task_id,
            "deviations": list(task.deviations),
            "reported_checks": _sanitize("\n".join(task.log[-20:]), _MAX_EVIDENCE),
            **verification.lasting_evidence(run.validation_evidence, findings=False),
        }
        run.candidate_fingerprint = fingerprint
        run.candidate_base_ref = target
        self.store.save(run)
        self.store.journal(run.run_id, "validation-accepted", passed=True, task_id=task.task_id)
        return True

    def _present_for_approval(self, run: RunState, ticket: Ticket) -> None:
        """Remove stale approval, present evidence, and release execution capacity."""
        label = self.config.delivery.approval_label
        try:
            self.forge.remove_labels(ticket.iid, [label])
            refreshed = self.forge.get_ticket(ticket.iid)
        except ForgeError as exc:
            self._notification_transport_failure(run, "APPROVAL_LABEL_REMOVE", exc)
            return
        if refreshed is None:
            self._fail_immediately(run, "TICKET_DELETED", "ticket deleted before approval")
            return
        if label in refreshed.labels:
            self._notification_transport_failure(
                run, "APPROVAL_LABEL_STALE", "approval label could not be removed"
            )
            return
        run.approval_label_removed = True
        run.approval_presented_at = utc_now_iso()
        body = self._approval_body(run, ticket)
        comment_id = self._required_comment(run, "approval", body, force_ticket=True)
        if comment_id is None:
            return
        run.approval_comment_id = comment_id
        run.lifecycle = "awaiting-approval"
        self.store.save(run)
        self.store.journal(
            run.run_id,
            "approval-presented",
            fingerprint=run.candidate_fingerprint,
            target=run.candidate_base_ref,
            deviations=len(run.validation_evidence.get("deviations", [])),
        )
        with contextlib.suppress(IsolationError):
            self.backend.stop(run.container, expected=run.execution.get("resource") or None)
        self._status(run)

    def _approval_body(self, run: RunState, ticket: Ticket) -> str:
        """Build the candidate presentation bound to one fingerprint."""
        evidence = run.validation_evidence
        if run.workflow == "direct":
            return (
                f"{self.identity.tag} Candidate ready for ticket #{ticket.iid}.\n\n"
                + self._direct_candidate_body(run, _VERDICT_COMMENT)
                + "\n\nADORE will never merge it. To approve this exact candidate, freshly add "
                f"`{self.config.delivery.approval_label}` after this presentation. New reviews "
                f"open as {'draft' if self.config.delivery.draft else 'ready for review'}.\n"
                + self.identity.make_marker(run.run_id, "approval",
                                            fingerprint=run.candidate_fingerprint)
            )
        marker = self.identity.make_marker(
            run.run_id, "approval", fingerprint=run.candidate_fingerprint
        )
        try:
            commits = self._commit_list(run)
            diff_files = self.worktrees.changed_files(run.run_id, run.base_ref)
        except IsolationError as exc:
            commits = [f"unavailable: {_sanitize(exc, 500)}"]
            diff_files = -1
        commit_lines = "\n".join(f"- `{item}`" for item in commits) or "- none"
        deviations = [str(item) for item in evidence.get("deviations", [])]
        deviation_lines = "\n".join(
            f"- {_sanitize(item, 1000)}" for item in deviations
        ) or "- none recorded"
        return (
            f"{self.identity.tag} Candidate ready for ticket #{ticket.iid}.\n\n"
            f"{self._verdict_lead(run, _VERDICT_COMMENT)}"
            f"- AEGIS task: `{run.active_task_id}`\n"
            "- AEGIS stage: done (reported by the agent)\n"
            f"- Changed files: {diff_files}\n"
            f"- Deviations recorded: {len(deviations)}\n"
            f"- Candidate fingerprint: `{run.candidate_fingerprint}`\n"
            f"- Target commit: `{run.candidate_base_ref}`\n\n"
            f"Recorded deviations:\n{deviation_lines}\n\n"
            "Agent-reported checks:\n"
            f"{evidence.get('reported_checks', 'See the AEGIS task journal.')}\n\n"
            f"Local commit series:\n{commit_lines}\n\n"
            "Intended outcome: push this exact candidate and open/update an MR/PR; "
            f"new reviews open as {'draft' if self.config.delivery.draft else 'ready for review'}. "
            "ADORE will never merge it. To approve, freshly add the "
            f"`{self.config.delivery.approval_label}` label after this presentation.\n"
            f"{marker}"
        )

    def _approval_ready(self, run: RunState, ticket: Ticket) -> bool:
        """Accept only a post-presentation label bound to an unchanged candidate."""
        label = self.config.delivery.approval_label
        if not run.approval_label_removed or not run.approval_presented_at:
            return False
        if label not in ticket.labels:
            return False
        if run.workflow == "direct" and not self._direct_evidence_ready(run):
            self._invalidate_approval(run, ticket, "direct candidate evidence is incomplete")
            return False
        try:
            self._transient(run, "approval-fetch", self.worktrees.fetch)
            target = self.worktrees.ref_head(run.base_ref)
            fingerprint = self.worktrees.candidate_fingerprint(run.run_id, run.base_ref)
        except IsolationError as exc:
            self._fail_immediately(run, "APPROVAL_FRESHNESS", exc)
            return False
        if target != run.candidate_base_ref or fingerprint != run.candidate_fingerprint:
            self._invalidate_approval(run, ticket, "candidate or target changed after validation")
            return False
        return True

    @staticmethod
    def _valid_automatic_evidence(run: RunState) -> bool:
        """
        Check the complete saved validation record and its task binding.
        run: Run whose evidence is being evaluated.
        Returns: True only for the current task's complete executor evidence.
        """
        evidence = run.validation_evidence
        known = set(evidence) - {"verification", "verification_round"}
        if not verification.valid_evidence(evidence):
            return False
        if run.workflow == "direct":
            return (known == {"summary", "implementation", "changed_files"}
                    and evidence.get("implementation") == "completed"
                    and isinstance(evidence.get("summary"), str)
                    and type(evidence.get("changed_files")) is int
                    and evidence["changed_files"] >= 0)
        observed = (known == {"source", "stage", "task_id", "deviations", "reported_checks"}
                    and evidence.get("source") == "agent-aegis-journal"
                    and evidence.get("stage") == "done"
                    and isinstance(evidence.get("reported_checks"), str))
        return (observed
                and isinstance(run.active_task_id, str) and bool(run.active_task_id)
                and run.active_task_id in run.task_ids
                and evidence.get("task_id") == run.active_task_id
                and isinstance(evidence.get("deviations"), list)
                and all(isinstance(item, str) for item in evidence["deviations"]))

    def _automatic_publication_ready(self, run: RunState, ticket: Ticket) -> bool:
        """
        Verify saved validation, candidate and target before automatic publication.
        run: Validated run to check or return for validation.
        ticket: Source ticket used for revalidation notifications.
        Returns: True only for a fresh candidate and target.
        """
        evidence = run.validation_evidence
        if not evidence or not run.candidate_fingerprint or not run.candidate_base_ref:
            self._invalidate_approval(run, ticket, "candidate validation is missing or changed")
            return False
        if not self._valid_automatic_evidence(run):
            self._fail_immediately(
                run, "PUBLICATION_EVIDENCE_INVALID", "invalid validation evidence"
            )
            return False
        try:
            current_ticket = self.forge.get_ticket(ticket.iid)
        except ForgeError as exc:
            self._fail_immediately(run, "PUBLICATION_TICKET", exc)
            return False
        if current_ticket is None:
            self._fail_immediately(run, "TICKET_DELETED", "ticket deleted before publication")
            return False
        if self._cancel_if_ticket_closed(run, current_ticket):
            return False
        try:
            self._transient(run, "publication-fetch", self.worktrees.fetch)
            target = self.worktrees.ref_head(run.base_ref)
            fingerprint = self.worktrees.candidate_fingerprint(run.run_id, run.base_ref)
        except IsolationError as exc:
            self._fail_immediately(run, "PUBLICATION_FRESHNESS", exc)
            return False
        if target != run.candidate_base_ref or fingerprint != run.candidate_fingerprint:
            self._invalidate_approval(run, ticket, "candidate or target changed after validation")
            return False
        if self._verifies():
            record = verification.current_record(evidence, fingerprint, target)
            if record is None or record["result"] != verification.PASS:
                self._invalidate_approval(
                    run, ticket, "this candidate has not passed the model verification",
                    unverified=True)
                return False
        self.store.journal(run.run_id, "automatic-publication-authorized",
                           fingerprint=run.candidate_fingerprint, target=target)
        return True

    @staticmethod
    def _return_to_validate(run: RunState) -> dict[str, Any]:
        """Evidence of an AEGIS job whose agent has to return the closed task to validate."""
        return {"agent_review_required": True,
                **verification.lasting_evidence(run.validation_evidence, findings=False)}

    def _invalidate_approval(self, run: RunState, ticket: Ticket, reason: str, *,
                             unverified: bool = False) -> None:
        """
        Clear stale approval and require integration, validation and presentation.
        unverified: The candidate is fresh and lacks only a passing verdict. An AEGIS task then
                    stays closed, because its agent has nothing to validate again.
        """
        closed = unverified and run.workflow != "direct"
        if not self._reserve_execution(run):
            return
        try:
            self.forge.remove_labels(ticket.iid, [self.config.delivery.approval_label])
        except ForgeError as exc:
            self._notification_transport_failure(run, "APPROVAL_INVALIDATION", exc)
            return
        run.lifecycle = "working"
        run.stage = "done" if closed else "validate"
        if closed:
            run.validation_evidence.pop("verification", None)
        else:
            run.validation_evidence = (
                {**{key: value for key, value in run.validation_evidence.items()
                    if key in {"summary", "implementation"}},
                 **verification.lasting_evidence(run.validation_evidence, findings=False)}
                if run.workflow == "direct" else self._return_to_validate(run)
            )
            run.candidate_fingerprint = ""
            run.candidate_base_ref = ""
        run.approval_presented_at = ""
        run.approval_label_removed = False
        run.stage_failures = 0
        self.store.save(run)
        self.store.journal(run.run_id, "approval-invalidated", reason=reason)
        self._required_comment(
            run,
            "approval-invalidated",
            f"{self.identity.tag} Approval invalidated: {_sanitize(reason)}. "
            + ("A second model will verify it before publication. " if closed else
               "The target will be integrated and the candidate revalidated before publication. ")
            + (f"A fresh `{self.config.delivery.approval_label}` approval is required.\n"
               if self.config.delivery.require_human_approval else "\n")
            + f"{self.identity.make_marker(run.run_id, 'approval-invalidated')}",
        )
        if run.lifecycle == "working":
            self._conduct(run, ticket)

    @_exclusive_run
    def _publish(self, run: RunState, ticket: Ticket) -> None:
        """Publish approved delivery while honoring safe ownership transfer."""
        self._verify_run_resources(run)
        if self.before_effect is not None:
            self.before_effect()
        if self._handoff_at_boundary(run):
            return
        scope = (self.run_scope(run.run_id) if self.run_scope is not None
                 else contextlib.nullcontext())
        with scope:
            self._publish_impl(run, ticket)

    def _publish_impl(self, run: RunState, ticket: Ticket) -> None:
        """
        Push the approved candidate and open or adopt its MR/PR.
        Direct adoption/revision refreshes the description before review;
                    a failed write retains publication retry authority, not success.
                    AEGIS closes the task in validate, so publication is
                    Git and forge work only: no executor session and no AEGIS
                    command runs during publication. The approval or automatic
                    freshness check verifies target and candidate before the call.
        run: The approved run at stage done.
        ticket: The source ticket, for the MR/PR title.
        """
        if self._cancel_if_requested(run):
            return
        if run.stage not in {"done", "publishing"}:
            self._fail_immediately(
                run, "PUBLICATION_STAGE",
                f"publication starts from stage done; this run is at {run.stage}",
            )
            return
        if run.workflow == "direct":
            try:
                if not self._direct_evidence_ready(run):
                    raise StateError("direct publication evidence is incomplete")
            except StateError as exc:
                self._fail_immediately(run, "VERIFICATION_EVIDENCE", exc)
                return
        run.lifecycle = "publishing"
        self.store.save(run)
        self._status(run)
        try:
            push = self._push_branch(run)
            if not push.ok:
                self._fail_immediately(run, "PUSH_FAILED", push.stderr or push.stdout)
                return
            existing_review = run.mr_iid is not None
            if run.mr_iid is None:
                mr = self.forge.get_merge_request(run.branch)
                existing_review = mr is not None and mr.state == "opened"
                mr_event = "mr-adopted"
                if mr is not None and mr.state == "opened" and (
                    mr.iid < 1 or not mr.web_url.strip()
                ):
                    raise ForgeError(
                        "existing open MR/PR is missing its iid or URL"
                    )
                if mr is None or mr.state != "opened":
                    self.forge.open_merge_request(
                        run.branch,
                        self.config.delivery.target_branch,
                        ticket.title,
                        self._mr_body(run, ticket),
                        draft=self.config.delivery.draft,
                        reviewers=self.config.delivery.reviewers,
                        remove_source_branch=self.config.delivery.remove_source_branch,
                        cwd=run.worktree,
                    )
                    mr = self.forge.get_merge_request(run.branch)
                    mr_event = "mr-opened"
                if (
                    mr is None
                    or mr.state != "opened"
                    or mr.iid < 1
                    or not mr.web_url.strip()
                ):
                    raise ForgeError("MR/PR was created but could not be read back")
                run.mr_iid = mr.iid
                run.mr_url = mr.web_url
                self.store.journal(
                    run.run_id, mr_event, url=run.mr_url, iid=run.mr_iid
                )
            self.forge.link_ticket(run.mr_iid, ticket.iid)
            if existing_review and (run.workflow == "direct" or self._ever_verified(run)):
                # Adoption, revision and interrupted publication all need the
                # current approved evidence, not the branch's previous summary or verdict.
                self.forge.update_merge_request_body(run.mr_iid, self._mr_body(run, ticket))
            self.store.save(run)
        except ForgeError as exc:
            self._fail_immediately(run, "MR_CREATE_FAILED", exc)
            return
        except IsolationError as exc:
            self._fail_immediately(run, "PUBLICATION_FAILED", exc)
            return
        self._enter_review(run)

    def _ever_verified(self, run: RunState) -> bool:
        """Whether a published description of this job can hold a verdict."""
        return any(event.get("event") == "verification-result"
                   for event in self.store.read_journal(run.run_id))

    def _settle_worktree(self, run: RunState, reason: str) -> None:
        """
        Commit leftover work before a retry fingerprints the candidate.
        EVERY fingerprint refuses a dirty tree, by design: a
                    candidate cannot be hashed mid-edit. `retry` checks approval
                    freshness by fingerprint before it publishes again, and a
                    tree left dirty there once failed terminally on a condition
                    it could have cleared (live finding 2026-09-18, GitHub
                    pilot). Committed leftover work changes the fingerprint, so
                    the freshness check invalidates the approval and the
                    candidate is validated again: settling can never launder an
                    unapproved change into publication.
        run: The run whose worktree may carry leftover work.
        reason: Short phrase naming the path, used in the message.
        """
        if not run.worktree or not self.worktrees.exists(run.run_id):
            return
        guard = (contextlib.nullcontext() if run.workflow == "direct"
                 else contextlib.suppress(IsolationError))
        with guard:
            if self.worktrees.is_dirty(run.run_id):
                self._checkpoint(
                    run, f"ADORE settle {reason} {run.active_task_id}"
                )

    @staticmethod
    def _published(run: RunState) -> bool:
        """
        Whether the run's current candidate already reached review.
        run: The run being retried.
        Returns: True when the verified candidate is the one last published.
        """
        return bool(run.candidate_fingerprint) and (
            run.published_fingerprint == run.candidate_fingerprint
        )

    def _enter_review(self, run: RunState) -> None:
        """Persist the post-publication review state and release execution."""
        run.lifecycle = "in-review"
        run.stage = "done"
        run.stage_failures = 0
        run.published_fingerprint = run.candidate_fingerprint
        self.store.save(run)
        self._status(run)
        with contextlib.suppress(IsolationError):
            self.backend.stop(run.container, expected=run.execution.get("resource") or None)

    def _mr_body(self, run: RunState, ticket: Ticket) -> str:
        """Render a traceable human-review MR/PR description."""
        if run.workflow == "direct":
            return (
                f"Delivery for ticket #{ticket.iid}.\n\n"
                + self._direct_candidate_body(run, _VERDICT_REVIEW)
                + "\n\nThis MR/PR was opened by ADORE "
                "and must be reviewed and merged by a human.\n\n"
                + self.identity.make_marker(run.run_id, "delivery")
            )
        return (
            f"Delivery for ticket #{ticket.iid}.\n\n"
            f"{self._verdict_lead(run, _VERDICT_REVIEW)}"
            f"AEGIS task: `{run.active_task_id}`\n\n"
            f"Candidate fingerprint: `{run.candidate_fingerprint}`\n\n"
            "This MR/PR was opened by ADORE and must be reviewed and merged by a human.\n\n"
            f"{self.identity.make_marker(run.run_id, 'delivery')}"
        )


    @staticmethod
    def _direct_evidence_ready(run: RunState) -> bool:
        """Summary alone is not completion and can never authorize publication."""
        evidence = run.validation_evidence
        return (
            evidence.get("implementation") == "completed"
            and type(evidence.get("changed_files")) is int and evidence["changed_files"] >= 0
            and bool(run.candidate_fingerprint) and bool(run.candidate_base_ref)
        )

    @staticmethod
    def _verdict_lead(run: RunState, limit: int) -> str:
        """
        What the verifier said about this candidate, as the start of a text for people, or "".
        The report of the agent is Markdown and could hide or imitate a verdict below it.
        limit: Largest length of the verdict.
        """
        record = verification.current_record(
            run.validation_evidence, run.candidate_fingerprint, run.candidate_base_ref)
        return f"{verification.verdict_text(record, limit)}\n\n" if record else ""

    def _direct_candidate_body(self, run: RunState, limit: int) -> str:
        """
        Render what the verifier said about this candidate, if anything, and the agent's report.
        limit: Largest length of the verifier's part.
        """
        evidence = run.validation_evidence
        return (
            f"{self._verdict_lead(run, limit)}"
            f"Agent summary (including its own checks):\n{evidence.get('summary', '')}\n\n"
            f"Changed files: {evidence.get('changed_files', '?')}\n\n"
            f"Candidate fingerprint: `{run.candidate_fingerprint}`\n\n"
            f"Target commit: `{run.candidate_base_ref}`"
        )

    def _commit_list(self, run: RunState) -> list[str]:
        """Return the exact ordered local commit series for presentation."""
        return self.worktrees.commit_series(run.run_id, run.base_ref)

    # Fail-loud recovery and required notification outbox

    def _stage_failure(
        self,
        run: RunState,
        code: str,
        evidence: Any,
        *,
        stage: str | None = None,
        failure: str = "",
    ) -> bool:
        """
        Atomically count one failed attempt and publish its incident.
        failure: Provider failure class of the attempt (`GateRun.failure`).
        Returns: True only when a fresh remediation attempt remains permitted.
        """
        failed_stage = stage or run.stage
        limit = self.config.recovery.max_stage_failures
        run.stage_failures += 1
        attempt = run.stage_failures
        event = {
            "ts": utc_now_iso(),
            "stage": failed_stage,
            "attempt": attempt,
            "limit": limit,
            "code": code,
            "evidence": _sanitize(evidence),
        }
        run.failure_history.append(event)
        self.store.save(run)
        self.store.journal(run.run_id, "stage-failed", **event,
                           **self._diagnosis_mark(code, failure))
        retry = attempt < limit
        intended = (
            "A fresh executor remediation attempt will be launched."
            if retry else
            "The configured attempt limit is reached; no further launch will occur."
        )
        body = (
            f"{self.identity.tag} Problem in stage `{failed_stage}` - attempt "
            f"{attempt}/{limit}.\n\n"
            f"Stable error code: `{code}`\n\n"
            f"Evidence:\n```text\n{_sanitize(evidence)}\n```\n\n"
            f"Next action: {intended}\n"
            f"{self.identity.make_marker(run.run_id, 'incident', stage=failed_stage)}"
        )
        if self._required_incident(run, body) is None:
            return False
        if retry:
            return True
        self._terminal_failure(
            run,
            code,
            f"stage {failed_stage} failed on attempt {attempt}/{limit}: {_sanitize(evidence)}",
        )
        return False

    def _fail_immediately(self, run: RunState, code: str, evidence: Any, *,
                          failure: str = "") -> None:
        """
        Fail without stage retries for integrity, policy or budget breaches.
        failure: Provider failure class behind it (`GateRun.failure`), if any.
        """
        self.store.journal(
            run.run_id,
            "immediate-failure",
            code=code,
            evidence=_sanitize(evidence),
            **self._diagnosis_mark(code, failure),
        )
        self._terminal_failure(run, code, _sanitize(evidence))

    def _terminal_failure(self, run: RunState, code: str, evidence: str) -> None:
        """Enter failed, stop execution, preserve worktree and post separately."""
        run.lifecycle = "failed"
        # Unbounded first: the 6000-character cut would drop the sentence at the start.
        run.outcome = f"{code}: {_head_and_tail(_sanitize(evidence, None), 2000)}"
        self.store.save(run)
        with contextlib.suppress(IsolationError):
            self.backend.stop(run.container, expected=run.execution.get("resource") or None)
        backend = run.execution["plan"]["backend"]
        stopped = ("A stop was requested for local execution" if backend == "local"
                   else "A stop was requested for the container")
        body = (
            f"{self.identity.tag} Run `{run.run_id}` failed loudly at stage "
            f"`{run.stage}`.\n\n"
            f"Terminal error code: `{code}`\n\n"
            f"{_sanitize(evidence)}\n\n"
            f"{stopped}, the worktree and evidence are preserved, and the "
            f"execution slot is released. After remediation use Retry in the web interface "
            f"or `adore retry {run.run_id}`.\n"
            f"{self.identity.make_marker(run.run_id, 'terminal-failure', code=code)}"
        )
        self._required_comment(run, "terminal-failure", body)
        self._status(run)
        self._record_metrics(run)
        self.log(f"{run.run_id}: failed loudly ({code})")

    def _fail_without_notification(self, run: RunState, code: str, evidence: Any) -> None:
        """
        Record a failure when the forge was unavailable before claim.
        No comment can be posted here - the forge write is what
                 failed - so the run would otherwise fail in silence and the
                 ticket would just sit there still wearing its ready label.
                 The most common cause is a lifecycle label that does not
                 exist in the repository yet, which GitHub and Gitea reject by
                 name, so the reason is logged to stdout and `adore.log`
                 instead of only to the run journal.
        """
        run.lifecycle = "failed"
        run.outcome = f"{code}: {_sanitize(evidence)}"
        self.store.save(run)
        self.store.journal(run.run_id, "failed", code=code, evidence=_sanitize(evidence))
        self.log(
            f"{run.run_id}: failed before claim ({code}); no ticket comment was "
            f"possible: {_sanitize(evidence, 500)}"
        )

    def _diagnosis_mark(self, code: str, failure: str = "") -> dict[str, bool]:
        """Journal field that lets the project's worker diagnose this failure by itself."""
        return {"diagnosis": True} if automatic_diagnosis(self.config, code, failure) else {}

    def _notification_transport_failure(
        self, run: RunState, code: str, evidence: Any, *, about_failure: bool = False
    ) -> None:
        """
        Stop code work when a required forge signaling operation fails.
        about_failure: The message reported a failure, which then decides about a diagnosis.
        """
        mark = self._diagnosis_mark(code)
        if mark and about_failure:
            reported = next((event for event in reversed(self.store.read_journal(run.run_id))
                             if event.get("event") in ("stage-failed", "immediate-failure")), {})
            mark = mark if reported.get("diagnosis") is True else {}
        if run.lifecycle not in {"handed-off", "handoff-pending"}:
            run.lifecycle = "failed"
            run.outcome = f"{code}: {_sanitize(evidence)}"
        self.store.save(run)
        self.store.journal(
            run.run_id,
            "notification-blocked",
            code=code,
            evidence=_sanitize(evidence),
            **mark,
        )
        with contextlib.suppress(IsolationError):
            self.backend.stop(run.container, expected=run.execution.get("resource") or None)
        self._record_metrics(run)

    def _required_incident(self, run: RunState, body: str) -> int | None:
        """Create or edit the one marker-owned incident on the active surface."""
        target = "mr" if run.mr_iid is not None else "ticket"
        if run.incident_comment_id is not None and run.incident_target == target:
            return self._required_comment(
                run,
                "incident",
                body,
                edit_id=run.incident_comment_id,
                target=target,
            )
        comment_id = self._required_comment(run, "incident", body, target=target)
        if comment_id is not None:
            run.incident_comment_id = comment_id
            run.incident_target = target
            self.store.save(run)
        return comment_id

    def _instruction_notice(self, run: RunState, notice: str) -> None:
        """Retain explicit value-free refusal evidence once for each local cause."""
        events = self.store.read_journal(run.run_id)
        if not any(event.get("event") == "instruction-refused" and
                   event.get("reason") == notice for event in events):
            self.store.journal(run.run_id, "instruction-refused", reason=notice)

    def _record_instruction_deliveries(self, run: RunState) -> None:
        """
        Reconcile durable Pi receipts into one journal event and stable outbox.
        run: Exclusively owned conductor state; no forge I/O occurs here.
        Note: Persist outbox before journal so an interrupted recording is recoverable.
        """
        try:
            rows, notices = InstructionInbox(self.store.run_dir(run.run_id)).read()
        except InstructionError as exc:
            self._instruction_notice(run, str(exc))
            return
        for notice in notices:
            self._instruction_notice(run, notice)
        recorded = {event.get("id") for event in self.store.read_journal(run.run_id)
                    if event.get("event") == "instruction-delivered"}
        for row in rows:
            if row["delivery"] is None or row["id"] in recorded:
                continue
            identity = row["id"]
            if not any(item.get("id") == identity for item in run.notification_outbox):
                mode = "now" if row["mode"] == "now" else "when finished"
                marker = self.identity.make_marker(run.run_id, "instruction", notification=identity)
                body = (f"Instruction from {row['user']['username']} via ADORE ({mode})\n\n"
                        + row["text"] + "\n" + marker)
                run.notification_outbox.append({
                    "id": identity, "kind": "instruction", "surface": "ticket",
                    "resource": run.ticket_iid, "edit_id": None, "body": body,
                    "attempts": 0, "next_attempt_at": utc_now_iso(), "last_error": "",
                })
                self.store.save(run)
            self.store.journal(run.run_id, "instruction-delivered", id=identity,
                               user=row["user"], mode=row["mode"], how=row["delivery"]["how"])
            recorded.add(identity)

    def _required_comment(
        self,
        run: RunState,
        kind: str,
        body: str,
        *,
        edit_id: int | None = None,
        target: str | None = None,
        force_ticket: bool = False,
    ) -> int | None:
        """Persist before write, deliver idempotently, and stop on failure."""
        surface = "ticket" if force_ticket else target or (
            "mr" if run.mr_iid is not None else "ticket"
        )
        resource = run.ticket_iid if surface == "ticket" else run.mr_iid
        if resource is None:
            surface = "ticket"
            resource = run.ticket_iid
        notification_id = uuid4().hex
        marker = self.identity.make_marker(
            run.run_id, kind, notification=notification_id
        )
        if marker not in body:
            body = f"{body.rstrip()}\n{marker}"
        record: dict[str, Any] = {
            "id": notification_id,
            "kind": kind,
            "surface": surface,
            "resource": resource,
            "edit_id": edit_id,
            "body": body,
            "attempts": 0,
            "next_attempt_at": utc_now_iso(),
            "last_error": "",
        }
        about_failure = kind in ("incident", "terminal-failure")
        run.notification_outbox.append(record)
        self.store.save(run)
        try:
            comment_id = self._deliver_outbox_record(run, record)
        except ForgeError as exc:
            if record.get("undeliverable"):
                run.notification_outbox = [
                    item for item in run.notification_outbox
                    if item.get("id") != record["id"]
                ]
                self.store.save(run)
                self._notification_transport_failure(
                    run, "NOTIFICATION_UNDELIVERABLE", exc, about_failure=about_failure
                )
                return None
            record["attempts"] = 1
            record["last_error"] = _sanitize(exc)
            record["next_attempt_at"] = self._next_retry_time(1)
            self.store.save(run)
            self._notification_transport_failure(
                run, "NOTIFICATION_DELIVERY", exc, about_failure=about_failure)
            return None
        if kind == "question":
            run.question_comment_id = comment_id
        run.notification_outbox = [
            item for item in run.notification_outbox if item.get("id") != record["id"]
        ]
        self.store.save(run)
        self.store.journal(
            run.run_id,
            "notification-delivered",
            kind=kind,
            surface=record["surface"],
            resource=record["resource"],
            comment_id=comment_id,
        )
        return comment_id

    def _deliver_outbox_record(self, run: RunState, record: dict[str, Any]) -> int:
        """Execute one already-persisted forge write."""
        surface = record["surface"]
        resource = int(record["resource"])
        edit_id = record.get("edit_id")
        body = str(record["body"])
        if surface == "mr":
            mr = self.forge.get_merge_request(resource)
            if mr is None:
                ticket = self.forge.get_ticket(run.ticket_iid)
                if ticket is None:
                    record["undeliverable"] = True
                    self.store.journal(
                        run.run_id,
                        "notification-undeliverable",
                        notification=record["id"],
                        reason="MR and source ticket are deleted",
                    )
                    raise ForgeError("MR and source ticket are deleted")
                record["surface"] = "ticket"
                record["resource"] = run.ticket_iid
                record["edit_id"] = None
                surface = "ticket"
                resource = run.ticket_iid
                edit_id = None
        if edit_id is None:
            comments = (
                self.forge.list_mr_comments(resource)
                if surface == "mr" else self.forge.list_comments(resource)
            )
            kind = "status-replay" if record["kind"] == "status" else record["kind"]
            marker = self.identity.make_marker(run.run_id, kind, notification=record["id"])
            for comment in comments:
                if any(marker in line for line in comment.body.splitlines()
                       if not line.lstrip().startswith(">")):
                    return comment.id
        if surface == "mr":
            if edit_id is not None:
                self.forge.edit_mr_comment(resource, int(edit_id), body)
                return int(edit_id)
            return self.forge.post_mr_comment(resource, body)
        if edit_id is not None:
            self.forge.edit_comment(resource, int(edit_id), body)
            return int(edit_id)
        return self.forge.post_comment(resource, body)

    def _retry_outbox(self, run: RunState) -> int:
        """Retry due notifications without provisioning or occupying a slot."""
        delivered = 0
        parked_replayed = False
        remaining: list[dict[str, Any]] = []
        for record in run.notification_outbox:
            due = iso_to_datetime(str(record.get("next_attempt_at", "")))
            now = iso_to_datetime(utc_now_iso())
            if due and now and due > now:
                remaining.append(record)
                continue
            try:
                if record.get("kind") == "status":
                    comment_id = self._deliver_status(run, record)
                else:
                    comment_id = self._deliver_outbox_record(run, record)
                if (record.get("kind") == "question" and run.parked_at
                        and (run.lifecycle == "parked-clarification" or
                             (run.lifecycle == "failed" and
                              run.outcome.startswith("NOTIFICATION_DELIVERY:")))):
                    run.question_comment_id = comment_id
                    run.lifecycle = "parked-clarification"
                    run.outcome = ""
                    parked_replayed = True
            except ForgeError as exc:
                if record.get("undeliverable"):
                    continue
                record["attempts"] = int(record.get("attempts", 0)) + 1
                record["last_error"] = _sanitize(exc)
                record["next_attempt_at"] = self._next_retry_time(record["attempts"])
                remaining.append(record)
                continue
            delivered += 1
            self.store.journal(
                run.run_id,
                "notification-replayed",
                notification=record["id"],
                comment_id=comment_id,
            )
        run.notification_outbox = remaining
        self.store.save(run)
        if parked_replayed and self._settle_parked(run):
            self._status(run)
        return delivered

    def _next_retry_time(self, attempt: int) -> str:
        """Calculate capped exponential outbox retry time as ISO UTC."""
        schedule = self.config.recovery.retry_backoff_seconds
        seconds = schedule[min(max(attempt - 1, 0), len(schedule) - 1)]
        now = iso_to_datetime(utc_now_iso())
        if now is None:
            return utc_now_iso()
        return (now + timedelta(seconds=seconds)).isoformat()

    def _push_branch(self, run: RunState) -> CommandResult:
        """
        Push the run branch, retrying a transient remote failure.
        The push is the most expensive moment in a run to lose: every
                    engineering stage has been paid for and the candidate has
                    passed the configured publication policy. Every fetch around it
                    already retries through `_transient`; the push did not, so a
                    single "Failed to authenticate user" from a credential
                    refresh ended a fully validated run (live finding
                    2026-09-18, Gitea pilot).

                    Retrying is safe because a push is idempotent in effect: the
                    same refs produce the same remote state. A genuine refusal -
                    a protected branch, a non-fast-forward - fails every attempt
                    and still ends the run loudly, only later. `push` returns its
                    outcome as DATA rather than raising, which is why this cannot
                    reuse `_transient`.
        run: The run whose branch to push.
        Returns: The last CommandResult, successful or not.
        """
        self._verify_run_resources(run)
        attempts = max(self.config.recovery.max_transient_retries, 1)
        schedule = self.config.recovery.retry_backoff_seconds
        result = self.worktrees.push(run.run_id, run.branch)
        attempt = 1
        while not result.ok and attempt < attempts:
            self.store.journal(
                run.run_id,
                "transient-failure",
                operation="push",
                attempt=attempt,
                limit=attempts,
                evidence=_sanitize(result.stderr or result.stdout),
            )
            self.sleep(schedule[min(attempt - 1, len(schedule) - 1)])
            result = self.worktrees.push(run.run_id, run.branch)
            attempt += 1
        if result.ok:
            run.checkpoint_remote_commit = self.worktrees.ref_head(run.branch)
            run.checkpoint_error = ""
            self.store.save(run)
        return result

    def _transient(self, run: RunState, operation: str, call: Callable[[], Any]) -> Any:
        """Retry infrastructure independently from the stage-failure counter."""
        attempts = self.config.recovery.max_transient_retries
        schedule = self.config.recovery.retry_backoff_seconds
        last: Exception | None = None
        for index in range(attempts):
            try:
                return call()
            except ExecutionRecoveryError:
                raise
            except (IsolationError, ForgeError) as exc:
                last = exc
                self.store.journal(
                    run.run_id,
                    "transient-failure",
                    operation=operation,
                    attempt=index + 1,
                    limit=attempts,
                    evidence=_sanitize(exc),
                )
                if index + 1 < attempts:
                    self.sleep(schedule[min(index, len(schedule) - 1)])
        if last is None:  # pragma: no cover - validated attempts are positive
            raise RuntimeError(f"transient operation {operation} did not execute")
        raise last

    # Poll reconciliation, clarification and review

    def _reconcile_runs(self, summary: dict[str, Any]) -> None:
        """
        Give every nonterminal state one bounded next action.
        A run whose own state or resources cannot be trusted is left exactly
                    as it is: nothing about it is guessed, repaired or discarded.
                    It is logged and named in summary["reconcile_failed"], and
                    neither the runs after it nor new admissions wait for it.
        """
        for candidate in self.store.list_runs():
            if self.store.owns_run_lock(candidate.run_id):
                continue
            if self.owned_run_id and candidate.run_id != self.owned_run_id:
                continue
            try:
                with self._run_control(candidate.run_id):
                    self._reconcile_one(self.store.load(candidate.run_id), summary)
            except LockHeldError:
                continue
            except (StateError, IsolationError) as exc:
                self.log(f"reconcile error ({candidate.run_id}): {_sanitize(exc)}")
                summary.setdefault("reconcile_failed", []).append(candidate.run_id)

    @_saved_execution
    def _reconcile_one(self, run: RunState, summary: dict[str, Any]) -> None:
        """Advance one exclusively owned lifecycle and its notifications."""
        self._record_instruction_deliveries(run)
        if self._handoff_at_boundary(run):
            return
        if run.lifecycle != "publishing" and self._cancel_if_requested(run):
            return
        if run.lifecycle == "parked-clarification" and not self._settle_parked(run):
            return
        if run.notification_outbox:
            summary["notifications"] += self._retry_outbox(run)
            run = self.store.load(run.run_id)
            if any(item.get("kind") != "instruction" for item in run.notification_outbox):
                return
            if run.lifecycle == "parked-clarification" and not self._settle_parked(run):
                return
        if run.lifecycle == "parked-clarification":
            self._reconcile_clarification(run, summary)
        elif run.lifecycle == "awaiting-approval":
            self._reconcile_approval(run, summary)
        elif run.lifecycle == "in-review":
            self._reconcile_review(run, summary)
        elif run.lifecycle == "publishing":
            self._fail_immediately(
                run,
                "STALE_PUBLISHING",
                "publication lost its conductor; inspect remote state before retry",
            )
        elif run.lifecycle == "working":
            self._reconcile_stale_working(run)
        elif (run.lifecycle == "failed" and self.config.delivery.publish_checkpoints
              and not run.notification_outbox and self.worktrees.exists(run.run_id)
              and not run.outcome.startswith(("REMOTE_CHECKPOINT_CONFLICT:",
                                              "REMOTE_CHECKPOINT_PROTOCOL:",
                                              "STALE_PUBLISHING:"))):
            # A rollout or an earlier transport failure may leave committed recovery
            # work local. Publish it without starting an executor or committing dirty files.
            if run.branch and run.checkpoint_remote_commit and not run.checkpoint_error:
                try:
                    local_head = self.worktrees.ref_head(run.branch)
                except IsolationError as exc:
                    self.log(f"failed-run checkpoint identity unavailable: {_sanitize(exc)}")
                    return
                if local_head == run.checkpoint_remote_commit:
                    return
            with contextlib.suppress(_CheckpointHalted):
                self._push_checkpoint(run)
            self._status(run)

    def _cancel_if_requested(self, run: RunState) -> bool:
        """Honor an authorized durable cancellation before more work."""
        if run.lifecycle in ("done", "failed", "cancelled",
                            "handoff-pending", "handed-off"):
            if self.store.cancel_requested(run.run_id):
                self.store.clear_cancel_request(run.run_id)
            return False
        if self.store.cancel_requested(run.run_id):
            self.cancel(run.run_id)
            return True
        return False

    def _reconcile_stale_working(self, run: RunState) -> None:
        """Convert a crashed conductor's stale slot into a visible failure."""
        dispatch_path = self.store.run_dir(run.run_id) / "dispatch.json"
        if ((dispatch_path.exists() or dispatch_path.is_symlink())
                and self.store.load_dispatch(run.run_id)["status"] == "queued"
                and run.execution_pending):
            return
        updated = iso_to_datetime(run.updated_at)
        now = iso_to_datetime(utc_now_iso())
        if updated and now and (now - updated).total_seconds() < _STALE_WORKING_GRACE_SECONDS:
            return
        if run.execution.get("status") == "running":
            run.execution["status"] = "interrupted"
        self._fail_immediately(
            run,
            "STALE_WORKING",
            "working state had no live conductor; explicit retry is required",
        )

    def _cancel_if_ticket_closed(self, run: RunState, ticket: Ticket) -> bool:
        """Cancel through the normal teardown path when the source closes."""
        if ticket.state == "opened":
            return False
        self.cancel(run.run_id, outcome="ticket closed")
        return True

    def _reconcile_approval(self, run: RunState, summary: dict[str, Any]) -> None:
        """Observe fresh approval or deleted resources without using a slot."""
        ticket = self.forge.get_ticket(run.ticket_iid)
        if ticket is None:
            self._fail_immediately(run, "TICKET_DELETED", "ticket deleted during approval")
            return
        if self._cancel_if_ticket_closed(run, ticket):
            return
        self._refresh_ticket_snapshot(run, ticket, context="approval")
        if not self.config.delivery.require_human_approval:
            if self._automatic_publication_ready(run, ticket):
                self._publish(run, ticket)
            return
        if not self._approval_ready(run, ticket):
            return
        summary["approved"] += 1
        self.store.journal(
            run.run_id,
            "approval-observed",
            label=self.config.delivery.approval_label,
            fingerprint=run.candidate_fingerprint,
        )
        self._publish(run, ticket)

    def _park(self, run: RunState, questions: str) -> None:
        """Post questions, park without consuming the stage counter, and stop."""
        # A question file is a response even if Pi exited with a nonzero code.
        pending = self.store.pending_clarification(run)
        if pending:
            run.last_seen_comment_id = pending[0]
        clean = _sanitize(questions)
        run.clarification_rounds += 1
        if run.clarification_rounds > self.config.clarification.max_rounds:
            self._fail_immediately(
                run,
                "CLARIFICATION_LIMIT",
                f"clarification rounds exceeded {self.config.clarification.max_rounds}",
            )
            return
        marker = self.identity.make_marker(
            run.run_id, "question", round=str(run.clarification_rounds)
        )
        body = (
            f"{self.identity.tag} Clarification required for stage `{run.stage}`.\n\n"
            f"{clean}\n\n"
            f"Reply on this ticket and add `{self.config.labels.lifecycle.answered}`. "
            "This question does not consume the stage error budget.\n"
            f"{marker}"
        )
        run.lifecycle = "parked-clarification"
        run.parked_at = utc_now_iso()
        run.parked_polls = 0
        comment_id = self._required_comment(run, "question", body, force_ticket=True)
        if comment_id is None:
            return
        self.store.save(run)
        self.store.journal(run.run_id, "parked", questions=clean)
        if self._settle_parked(run):
            self._status(run)

    def _settle_parked(self, run: RunState) -> bool:
        """Idempotently stop a parked backend and remove its question handoff."""
        # Zero means parking has not yet settled; positive values are persisted
        # only after cleanup, before the regular clarification poll increments.
        if run.parked_polls > 0:
            return True
        try:
            self.backend.stop(run.container, expected=run.execution.get("resource") or None)
            (Path(run.worktree) / self.questions_file).unlink(missing_ok=True)
        except (IsolationError, OSError) as exc:
            run.notification_outbox = [
                item for item in run.notification_outbox if item.get("kind") != "question"
            ]
            self._fail_immediately(
                run, "PARK_CLEANUP_FAILED",
                f"{exc}; clarification is inactive until the run is retried",
            )
            return False
        run.parked_polls = 1
        self.store.save(run)
        return True

    def _reconcile_clarification(self, run: RunState, summary: dict[str, Any]) -> None:
        """Resume from a human answer or fail visibly at its configured timeout."""
        ticket = self.forge.get_ticket(run.ticket_iid)
        if ticket is None:
            self._fail_immediately(run, "TICKET_DELETED", "ticket deleted while parked")
            return
        if self._cancel_if_ticket_closed(run, ticket):
            return
        if self.config.labels.lifecycle.clarify not in ticket.labels:
            self._status(run)
            if run.lifecycle != "parked-clarification":
                return
        comments = self.forge.list_comments(run.ticket_iid)
        answers = [
            item for item in comments
            if not item.system
            and item.id > (run.last_seen_comment_id or 0)
            and not self.identity.is_own_comment(item.body)
        ]
        answered = self.config.labels.lifecycle.answered in ticket.labels
        pending = self.store.pending_clarification(run)
        if not pending and answers and answered:
            # Bound formatting work before allocating per-line quotation prefixes.
            size = sum(len(item.author) + len(item.body) + 1 for item in answers)
            if size <= CLARIFICATION_BYTES:
                thread = self._render_thread(answers, limit=None)
                if content_hash(ticket.title, ticket.description) != run.content_hash:
                    note = self.prompts.render("review/ticket-content-changed.md")
                    thread = f"{thread}\n\n{note}".strip()
                if len(thread.encode("utf-8")) <= CLARIFICATION_BYTES:
                    pending = max(item.id for item in answers), thread
            if not pending:
                self.log(f"{run.run_id}: clarification exceeds {CLARIFICATION_BYTES} bytes; "
                         "shorten the answers before the clarification deadline")
        if pending:
            if not self._reserve_execution(run, clarification=pending):
                return
            self._refresh_ticket_snapshot(run, ticket, context="clarification-resume")
            run.lifecycle = "working"
            run.parked_at = ""
            run.parked_polls = 0
            self.store.save(run)
            self.store.journal(run.run_id, "resumed")
            with contextlib.suppress(ForgeError):
                self.forge.remove_labels(
                    run.ticket_iid,
                    [self.config.labels.lifecycle.answered, self.config.labels.lifecycle.clarify],
                )
            summary["resumed"] += 1
            self._conduct(run, ticket, pending[1])
            return
        parked = iso_to_datetime(run.parked_at)
        now = iso_to_datetime(utc_now_iso())
        timeout_seconds = self.config.clarification.answer_timeout_seconds()
        expired = bool(parked and now and (now - parked).total_seconds() >= timeout_seconds)
        if expired:
            summary["timed_out"] += 1
            self._fail_immediately(
                run,
                "CLARIFICATION_TIMEOUT",
                f"no answer within {self.config.clarification.answer_timeout}",
            )
            return

    def _reconcile_review(self, run: RunState, summary: dict[str, Any]) -> None:
        """Observe human merge/close or begin one bounded new-task revision."""
        if run.mr_iid is None:
            self._fail_immediately(run, "MR_ID_MISSING", "in-review run has no MR id")
            return
        mr = self.forge.get_merge_request(run.mr_iid)
        if mr is None:
            run.mr_missing_polls += 1
            self.store.save(run)
            if run.mr_missing_polls >= self.config.recovery.max_transient_retries:
                self._fail_immediately(run, "MR_DELETED", "MR/PR was deleted")
            return
        recovered = bool(run.mr_missing_polls)
        run.mr_missing_polls = 0
        if mr.state == "merged":
            cleanup_error = ""
            if self.config.delivery.remove_source_branch:
                try:
                    if (mr.iid != run.mr_iid
                            or not self._owned_branch(run)):
                        raise IsolationError("run branch or review ownership changed")
                    self._transient(run, "remove-source-branch", lambda: (
                        self.worktrees.remove_remote_branch(
                            run.branch, run.checkpoint_remote_commit,
                            self.config.delivery.target_branch,
                        )
                    ))
                    self.store.journal(run.run_id, "source-branch-removed", branch=run.branch)
                except IsolationError as exc:
                    cleanup_error = _sanitize(exc, 2000)
                    self.store.journal(
                        run.run_id, "source-branch-retained", branch=run.branch,
                        evidence=cleanup_error,
                    )
            run.lifecycle = "done"
            run.outcome = "merged by human"
            if cleanup_error:
                run.outcome += f"; branch retained: {cleanup_error}"
            self.store.save(run)
            self.store.journal(run.run_id, "done", outcome=run.outcome)
            self._status(run)
            self._record_metrics(run)
            try:
                self._teardown(run, remove_worktree=not cleanup_error)
            except IsolationError as exc:
                self.store.journal(run.run_id, "resource-cleanup-retained", evidence=_sanitize(exc))
            summary["done"] += 1
            return
        if mr.state == "closed":
            self._fail_immediately(run, "MR_CLOSED", "MR/PR closed without merge")
            return
        ticket = self.forge.get_ticket(run.ticket_iid)
        if ticket is None:
            self._fail_immediately(run, "TICKET_DELETED", "source ticket deleted in review")
            return
        if self._cancel_if_ticket_closed(run, ticket):
            return
        # Two triggers feed ONE governed revision path. An explicit human
        # request wins over an inferred one, so the label is checked first.
        requested = self.config.review.revise_label in mr.labels
        observed = self._observe_pipeline(run)
        pipeline_failed = observed == "failed"
        auto_repair = (
            pipeline_failed
            and not requested
            and self.config.review.on_pipeline_failure == "revise"
            and run.review_rounds < self.config.review.max_review_rounds
        )
        if observed and not auto_repair:
            self._record_pipeline(run, observed)
        if pipeline_failed and not auto_repair and not requested:
            # Either the mode is notify/ignore, or the round budget is spent:
            # say so on the MR and leave the run for a human.
            self._notify_pipeline_failure(run)
            self.store.save(run)
            return
        if not requested and not auto_repair:
            if recovered and not observed:
                self.store.save(run)
            return
        if run.review_rounds >= self.config.review.max_review_rounds:
            self._fail_immediately(
                run,
                "REVIEW_LIMIT",
                f"review rounds exceeded {self.config.review.max_review_rounds}",
            )
            return
        if not self._reserve_execution(run):
            # At capacity. An automatic repair stays unrecorded and is tried again.
            return
        if auto_repair:
            self._record_pipeline(run, observed)
        try:
            # Nobody asked for an automatic repair, so nobody vouched for the
            # discussion either: that round gets the pipeline brief alone.
            comments = self.forge.list_mr_comments(run.mr_iid) if requested else []
            self._transient(run, "revision-provision", lambda: self._provision(run))
            task_id = None
            if run.workflow == "aegis":
                execute = self._execute(run)
                client = AegisClient(
                    execute,
                    self.config.workflow.aegis_python,
                    self._io_dir(run.run_id),
                )
                client.probe()
                task_id = client.create_task(
                    f"Review round {run.review_rounds + 1}: {ticket.title}", "change"
                )
        except (ForgeError, IsolationError, AegisError) as exc:
            self._fail_immediately(run, "REVIEW_START_FAILED", exc)
            return
        self.store.journal(
            run.run_id,
            "revision-task-created",
            round=run.review_rounds + 1,
            task=task_id,
        )
        if requested:
            try:
                self.forge.remove_mr_labels(
                    run.mr_iid, [self.config.review.revise_label]
                )
            except ForgeError as exc:
                self._notification_transport_failure(run, "REVISE_LABEL_REMOVE", exc)
                return
        run.review_rounds += 1
        run.active_task_id = task_id
        if task_id is not None:
            run.task_ids.append(task_id)
            run.aegis_type = "change"
        run.stage = "build" if run.workflow == "direct" else "frame"
        run.stage_failures = 0
        run.validation_evidence = {}
        run.candidate_fingerprint = ""
        run.candidate_base_ref = ""
        run.approval_presented_at = ""
        run.approval_label_removed = False
        run.lifecycle = "working"
        # Clear the surfaced verdict: this revision produces new commits and so
        # a new pipeline run, whose result must be observed afresh.
        run.pipeline_reported = ""
        self.store.save(run)
        self.store.journal(
            run.run_id,
            "revision-started",
            round=run.review_rounds,
            task=task_id,
            trigger="revise-label" if requested else "pipeline-failed",
        )
        try:
            self._checkpoint(run, f"ADORE create revision {task_id}")
        except _CheckpointHalted:
            return  # already settled; not a reconcile error
        except IsolationError as exc:
            self._fail_immediately(run, "CHECKPOINT_FAILED", exc)
            return
        summary["revised"] += 1
        thread = self._render_thread(comments)
        if auto_repair:
            thread = "\n\n".join(part for part in (self._pipeline_brief(), thread) if part)
            self._announce_pipeline_repair(run)
        self._conduct(run, ticket, thread)

    def _announce_pipeline_repair(self, run: RunState) -> None:
        """
        Say on the draft that an automatic repair round has begun.
        Nobody asked for this round, so without a notice a reviewer
                    watching the MR/PR sees commits arrive with no explanation.
                    The ticket's status comment moves back to `working`, but
                    that is the wrong surface for someone following the draft.
                    Best-effort: losing the notice must not stop the repair.
        run: The run whose repair round is starting.
        """
        if run.mr_iid is None:
            return
        rounds = self.config.review.max_review_rounds
        marker = self.identity.make_marker(
            run.run_id, "pipeline-repair", round=str(run.review_rounds)
        )
        body = (
            f"{self.identity.tag} The forge pipeline reported `failed`, so ADORE "
            f"started an automatic repair round ({run.review_rounds}/{rounds}).\n\n"
            "New commits will appear on this branch once the agent completes "
            "its workflow and a human re-approves the candidate on the source "
            "ticket. ADORE still never merges. Set "
            "`[review] on_pipeline_failure = \"notify\"` to be asked first "
            f"instead.\n{marker}"
        )
        with contextlib.suppress(ForgeError):
            self.forge.post_mr_comment(run.mr_iid, body)

    def _pipeline_brief(self) -> str:
        """
        The instruction handed to an executor revising a red pipeline.
        ADORE cannot read job logs through the platform CLIs it wraps,
                 so the executor is pointed at the repository's own CI
                 definition and told to reproduce the failure in the container
                 rather than being handed a summary that might be stale.
        Returns: Thread text prepended to the review discussion.
        """
        return self.prompts.render("review/pipeline.md")

    def _observe_pipeline(self, run: RunState) -> str:
        """
        Read the draft's pipeline verdict, reporting only a CHANGE.
        Returns "" unless the verdict is new, because a run can sit
                    in review for days: acting on the current value every poll
                    would nag the reviewer, and would restart a repair round on
                    a failure already being repaired. The read is best-effort -
                    an in-review run is doing no code work, so a forge hiccup
                    on advisory information must not disturb it - and "unknown"
                    or "none" never become a signal.

                    `[review] on_pipeline_failure = "ignore"` skips the read
                    entirely, so a repository with no CI pays nothing.
        run: The in-review run whose MR/PR to inspect.
        Returns: The newly observed PIPELINE_STATES value, or "" when the
                    verdict is unchanged, unreadable, or not applicable.
        """
        if run.mr_iid is None or self.config.review.on_pipeline_failure == "ignore":
            return ""
        try:
            status = self.forge.pipeline_status(run.mr_iid)
        except ForgeError as exc:  # an adapter is contracted not to raise here
            self.log(f"{run.run_id}: pipeline status unavailable: {_sanitize(exc, 300)}")
            return ""
        if status in {"unknown", "none"} or status == run.pipeline_reported:
            return ""
        return status

    def _record_pipeline(self, run: RunState, status: str) -> None:
        """
        Remember a verdict as handled, so it is not acted on again.
        Kept apart from the read: a failure that should start a repair is
                    recorded only once the repair holds its execution slot.
                    Recorded earlier, a project at capacity would drop the
                    repair for good, because the next poll sees no change.
        """
        run.pipeline_reported = status
        self.store.save(run)
        self.store.journal(
            run.run_id, "pipeline-observed", status=status, mr=run.mr_iid
        )

    def _notify_pipeline_failure(self, run: RunState) -> None:
        """
        Post the one-time red-pipeline notice and take no action.
        Used when automatic repair is off, or when the review-round
                    budget is already spent. ADORE never merges, so the run
                    simply stays in review for a human. Best-effort: losing an
                    advisory comment must not fail a run that is doing no work.
        run: The in-review run whose MR/PR reported failure.
        """
        if run.mr_iid is None:
            return
        rounds = self.config.review.max_review_rounds
        exhausted = run.review_rounds >= rounds
        next_step = (
            f"The review-round budget is spent ({run.review_rounds}/{rounds}), so "
            "no further automatic repair will run."
            if exhausted else
            "Automatic repair is off for this profile "
            f"(`[review] on_pipeline_failure`). To request a governed revision, "
            f"add `{self.config.review.revise_label}`."
        )
        body = (
            f"{self.identity.tag} The forge pipeline on this MR/PR reports "
            f"`failed`.\n\n{next_step} ADORE never merges, so this run stays in "
            "review until a human merges it, closes it, or closes the source "
            "ticket.\n"
            f"{self.identity.make_marker(run.run_id, 'pipeline', status='failed')}"
        )
        with contextlib.suppress(ForgeError):
            self.forge.post_mr_comment(run.mr_iid, body)

    def _render_thread(self, comments: list[Comment], limit: int | None = 20) -> str:
        """
        Render the newest bounded non-system forge discussion for the prompt.
        Every comment gets a heading that names its author, and its lines are
                    quoted. Text inside one comment can then pass neither for
                    another person's comment nor for ADORE's own instructions.
        comments: Forge comments, oldest first.
        limit: Newest review comments to keep, or None for all new answers.
        Returns: The framed discussion, or "" when no human comment is left.
        """
        kept = [item for item in comments if not item.system]
        if limit is not None:
            kept = kept[-limit:]
        if not kept:
            return ""
        blocks = []
        for number, item in enumerate(kept, 1):
            # A display name is forge data too: keep it on the heading line.
            author = " ".join(item.author.split()) or "unknown author"
            lines = item.body.strip().splitlines() or [""]
            quoted = "\n".join(f"> {line}".rstrip() for line in lines)
            blocks.append(f"Comment {number} of {len(kept)}, by {author}:\n{quoted}")
        return self.prompts.render("review/discussion.md", comments="\n\n".join(blocks))

    def _read_questions(self, run: RunState) -> str:
        """Read and remove the executor question handoff file."""
        path = Path(run.worktree) / self.questions_file
        try:
            content = read_agent_file(path, _MAX_QUESTIONS_BYTES)
            if content is None:
                return ""
            text = content.decode("utf-8")
        except UnsafeFileError:
            # The text is posted on the ticket. A link here could point at any file
            # of the ADORE account, so its target is never read or named.
            path.unlink(missing_ok=True)
            return "Unable to read questions file: it is not a plain regular file."
        except (OSError, UnicodeError) as exc:
            return f"Unable to read questions file: {exc}"
        path.unlink(missing_ok=True)
        return text.strip()

    # Shared isolation, budget, status and metrics internals

    def _run_id(self, iid: int) -> str:
        """Derive the stable ticket-bound run identifier."""
        if iid in self._admission_run_ids:
            return self._admission_run_ids[iid][0]
        base = derive_run_id(self.config.platform.kind, self.config.platform.repo, iid)
        return self.store.latest_run_id(base)

    def _resource_run_id(self, run_id: str) -> str:
        """Bind host resources to this project's independently owned state root."""
        return run_id + ("-p" + self.resource_namespace if self.resource_namespace else "")

    def _container_name(self, run_id: str) -> str:
        """Avoid same-ticket container collisions across project profiles."""
        return self.identity.container_name(self._resource_run_id(run_id))

    def _branch_name(self, run_id: str, iid: int) -> str:
        """Render the configured task branch template."""
        template = self.config.worktree.branch_template
        branch = template.format(
            slug=self.identity.slug, run_id=self._resource_run_id(run_id), iid=iid)
        if self.resource_namespace and "{run_id}" not in template:
            branch += "-p" + self.resource_namespace
        return branch

    def _valid_admission_branch(self, name: str) -> bool:
        """Apply bounded existing Git-name and Python-rule validation to actual names."""
        return branch_naming_preview(
            "{run_id}", self.config.worktree.branch_rule, self.identity.slug, run_id=name,
        )["valid"]

    def _verify_run_resources(self, run: RunState) -> None:
        """
        Refuse foreign saved identities before checkpoint or resource effects.
        run: Saved run whose resources the conductor intends to mutate.
        Raises IsolationError: Missing or foreign branch, target or path ownership.
        """
        worktree = self.worktrees.path_for(run.run_id)
        if (not self._owned_branch(run)
                or run.branch == self.config.delivery.target_branch
                or run.container != self._container_name(run.run_id)
                or run.worktree and Path(run.worktree).resolve() != worktree.resolve()
                or not run.worktree and worktree.exists()):
            raise IsolationError("run resource ownership is unproven")
        if run.worktree:
            self.worktrees.verify_removal(run.run_id, run.branch)
        resource = run.execution.get("resource")
        if resource and resource.get("kind") == "local" and (
                resource.get("name") != run.container
                or resource.get("worktree") != run.worktree
                or Path(resource.get("io", "")) != self._io_dir(run.run_id)):
            raise IsolationError("native resource belongs to another run")

    def _owned_branch(self, run: RunState) -> bool:
        """Recognize only the configured base or one exact derived generation."""
        base = self._branch_name(run.run_id, run.ticket_iid)
        return re.fullmatch(re.escape(base) + r"(?:-g[0-9a-f]{12})?", run.branch) is not None

    def _io_dir(self, run_id: str) -> Path:
        """Return the host-side executor exchange directory."""
        return self.store.run_dir(run_id) / "io"

    def _plan_execution(self, run: RunState, *, admission_revision: str | None = None) -> None:
        """
        Resolve initial execution authority in memory before allocating a snapshot.
        The caller persists only after it can select the worktree's workflow.
                 Existing runs keep their pinned plan; provisioning verifies its receipts.
        Raises ExecutionRecoveryError: Initial execution authority cannot be resolved.
        """
        recipe = bool(self.config.execution.preparation)
        local = self.config.execution.backend == "local"
        packages = self.config.container.system_packages is True
        if packages and local:
            raise ExecutionRecoveryError("system_packages is available only in containers")
        if run.execution:
            return
        if admission_revision is None:
            # Only admission plans a new run, and it always pins the revision.
            raise ExecutionRecoveryError("a new execution plan needs its admission revision")
        try:
            if run.active_task_id:
                raise PreparationError(
                    "existing run has no execution plan; delete its run directory and start fresh")
            plan = resolve_plan(
                self.config,
                runner=getattr(self.worktrees, "runner", run_command),
                expected_revision=admission_revision if recipe else None,
            )
            if recipe:
                run.base_ref = plan["selection"].rsplit("@", 1)[1]
            run.execution = {
                "plan": plan, "resource": {}, "status": "pending" if recipe else "not-required",
                "attempts": 0, "steps": [], "history": [], "reprepare": False,
            }
        except (PreparationError, OSError, TypeError, ValueError) as exc:
            raise ExecutionRecoveryError(str(exc)) from exc

    def _discard_unadmitted_worktree(self, run: RunState) -> None:
        """
        Remove the worktree and branch this admission just created.
        Both are new and unpublished, so nothing else can own them. A failed
                    removal is logged and left for `adore cleanup`; the admission
                    error that led here is the one the caller reports.
        """
        try:
            self.worktrees.remove(run.run_id, delete_branch=run.branch)
        except IsolationError as exc:
            self.log(f"unadmitted worktree of {run.run_id} was not removed: {_sanitize(exc)}")

    def _allocate_worktree(self, run: RunState, *, admission_revision: str | None = None) -> Path:
        """Allocate the exact pinned snapshot without saving a provisional workflow."""
        self._plan_execution(run, admission_revision=admission_revision)
        if (admission_revision is None and not self.config.execution.preparation
                and not self.worktrees.exists(run.run_id)):
            self.worktrees.fetch()
        worktree = self.worktrees.create(
            run.run_id, run.branch, admission_revision or run.base_ref or "HEAD",
            **({"new_branch": True} if not run.worktree else {}),
        )
        run.worktree = str(worktree)
        return worktree

    def _provision(self, run: RunState) -> None:
        """Provision the pinned target and prepare once per verified resource."""
        self._verify_run_resources(run)
        recipe = bool(self.config.execution.preparation)
        local = self.config.execution.backend == "local"
        packages = self.config.container.system_packages is True
        if packages and local:
            raise ExecutionRecoveryError("system_packages is available only in containers")
        record = run.execution
        try:
            plan = record["plan"]
            if (
                plan["policy"] != execution_policy(self.config)
                or plan["selection"] != self.config.execution.preparation
                or not recipe and not local
                and plan["image"] != self.config.container.image
            ):
                raise PreparationError(
                    "execution profile drift; restore pinned settings or start a fresh run"
                )
            if (
                recipe
                and self.config.container.image
                and (
                    "image" in self.config.raw.get("container", {})
                    or self.config.container.image != EXECUTOR_BASE_IMAGE
                )
                and self.config.container.image != plan["image"]
            ):
                raise PreparationError("container.image conflicts with pinned preparation")
            plan_file = self.store.run_dir(run.run_id) / "execution-plan.json"
            serialized = json.dumps(plan, sort_keys=True, ensure_ascii=False, indent=2).encode()
            if plan_file.exists():
                if plan_file.is_symlink():
                    raise PreparationError("execution plan is linked")
                differs = (read_record(plan_file) != plan if local
                           else plan_file.read_bytes() != serialized)
                if differs:
                    raise PreparationError("immutable execution plan differs from state")
            else:
                with plan_file.open("xb") as handle:
                    handle.write(serialized)
        except (PreparationError, OSError, TypeError, ValueError, KeyError) as exc:
            raise ExecutionRecoveryError(str(exc)) from exc
        if recipe:
            for attempt in [
                *record["history"],
                {"attempt": record["attempts"], "steps": record["steps"]},
            ]:
                for step in attempt["steps"]:
                    evidence = (
                        self.store.run_dir(run.run_id)
                        / "preparation"
                        / f"attempt-{attempt['attempt']}"
                        / f"step-{step['index'] + 1}.json"
                    )
                    try:
                        if evidence.is_symlink() or evidence.stat().st_size > 1_000_000:
                            raise ValueError
                        stored = strict_json_loads(evidence.read_text(encoding="utf-8"))
                        if (
                            not isinstance(stored, dict)
                            or set(stored) != set(step) | {"stdout", "stderr"}
                            or any(stored[key] != value for key, value in step.items())
                            or any(
                                not isinstance(stored[key], str)
                                or len(stored[key].encode()) > 65536
                                for key in ("stdout", "stderr")
                            )
                        ):
                            raise ValueError
                    except (OSError, ValueError, TypeError) as exc:
                        raise ExecutionRecoveryError(
                            "immutable preparation evidence missing or corrupt"
                        ) from exc
            if record["reprepare"]:
                self.backend.remove(run.container, expected=record["resource"] or None)
                if record["attempts"]:
                    record["history"].append(
                        {
                            "attempt": record["attempts"],
                            "status": record["status"],
                            "resource": record["resource"],
                            "steps": record["steps"],
                        }
                    )
                record.update(resource={}, steps=[], status="pending", reprepare=False)
                self.store.save(run)
            elif record["status"] in {"running", "failed", "interrupted", "cancelled"}:
                raise ExecutionRecoveryError(
                    "preparation incomplete; inspect evidence then retry --reprepare"
                )
            elif record["resource"]:
                observed = self.backend.resource_identity(run.container)
                if any(
                    observed[key] != record["resource"][key] for key in ("container_id", "image_id")
                ):
                    raise ExecutionRecoveryError(
                        "prepared resource changed; explicit recovery required"
                    )
            image_id = self.backend.image_identity(plan["image"])
            if record["resource"] and image_id != record["resource"]["image_id"]:
                raise ExecutionRecoveryError(
                    "prepared image identity changed; explicit recovery required"
                )
        if not local and not recipe:
            image_id = self.backend.image_identity(plan["image"])
            if record["resource"]:
                observed = self.backend.resource_identity(run.container)
                if (any(observed[key] != record["resource"][key]
                        for key in ("container_id", "image_id"))
                        or image_id != record["resource"]["image_id"]):
                    raise ExecutionRecoveryError(
                        "execution resource changed; start a fresh run")
        worktree = self._allocate_worktree(run)
        env = self._container_env(run)
        if local and record["resource"]:
            self.backend.bind(run.container, env, record["resource"])
        provisioned = self.backend.provision(
            run.container,
            self.worktrees.repo_path,
            worktree,
            self._io_dir(run.run_id),
            env,
            image=plan["image"] if not local else None,
        )
        if not local:
            observed = self.backend.resource_identity(run.container)
            resource = {key: observed[key] for key in ("container_id", "image_id")}
            if (observed["status"] != "running" or resource["image_id"] != image_id
                    or record["resource"] and resource != record["resource"]
                    or not record["resource"] and provisioned != "created"):
                raise ExecutionRecoveryError("provisioned target identity cannot be trusted")
            record["resource"] = resource
            self.store.save(run)
        elif local:
            resource = self.backend.resource_identity(run.container)
            if record["resource"] and resource != record["resource"]:
                raise ExecutionRecoveryError("local native target identity changed")
            record["resource"] = resource
            self.store.save(run)
        if packages:
            self.backend.authorize_system_packages(run.container, expected=record["resource"])
            self.store.journal(run.run_id, "system-package-permission",
                               container_id=record["resource"]["container_id"], enabled=True)
        self.backend.verify_required_tools(
            run.container, self.config.container.required_tool_checks, env=env
        )
        if recipe and record["status"] != "success":
            self._prepare_execution(run)
        self.store.save(run)

    def _execute(self, run: RunState):
        """Bind gates and AEGIS commands to verified backend-native paths."""
        resource = run.execution["resource"]
        if not resource:
            raise ExecutionRecoveryError("execution target has not been provisioned")
        return self.backend.bind(run.container, self._container_env(run), resource)

    def _prepare_execution(self, run: RunState) -> None:
        """Execute sequential bounded setup, with durable fail-closed evidence."""
        record = run.execution
        if record["attempts"] >= self.config.execution.preparation_max_attempts:
            raise ExecutionRecoveryError("preparation attempt limit reached")
        record["attempts"] += 1
        record.update(status="running", steps=[])
        self.store.save(run)  # Durable before the first project side effect.
        started = time.monotonic()
        finished = Event()

        def interrupt_on_cancel() -> None:
            """Stop only the verified recipe target after a durable cancel."""
            while not finished.wait(0.2):
                try:
                    if not self.store.cancel_requested(run.run_id):
                        continue
                    self.backend.interrupt(run.container, expected=record["resource"])
                except (StateError, IsolationError) as exc:
                    self.log(f"preparation cancellation failed: {_sanitize(exc)}")
                return

        watcher = Thread(target=interrupt_on_cancel, daemon=True)
        watcher.start()
        try:
            for index, step in enumerate(record["plan"]["steps"]):
                if self.store.cancel_requested(run.run_id):
                    record["status"] = "cancelled"
                    raise ExecutionRecoveryError("preparation cancelled")
                elapsed = run.active_work_seconds(utc_now_iso())
                remaining = min(
                    self.config.execution.preparation_total_timeout_seconds
                    - (time.monotonic() - started),
                    self.config.budgets.max_wall_clock_seconds - elapsed,
                    self.config.execution.preparation_step_timeout_seconds,
                )
                if remaining <= 0 or self._budget_exceeded(run):
                    raise ExecutionRecoveryError("preparation run budget exhausted")
                self.store.journal(
                    run.run_id,
                    "preparation-step-started",
                    index=index,
                    name=step["name"],
                    attempt=record["attempts"],
                )
                protocol_error = None
                try:
                    outcome = run_preparation_step(
                        self._execute(run),
                        self._io_dir(run.run_id),
                        record["attempts"],
                        index,
                        step,
                        timeout=remaining,
                        secrets=self.secrets,
                    )
                except PreparationResultError as exc:
                    outcome, protocol_error = exc.outcome, exc

                outcome["cancelled"] = self.store.cancel_requested(run.run_id)
                archive = (
                    self.store.run_dir(run.run_id) / "preparation" / f"attempt-{record['attempts']}"
                )
                archive.mkdir(parents=True, exist_ok=True)
                with (archive / f"step-{index + 1}.json").open("x", encoding="utf-8") as handle:
                    json.dump(outcome, handle, ensure_ascii=False, indent=2)
                record["steps"].append(
                    {k: v for k, v in outcome.items() if k not in {"stdout", "stderr"}}
                )
                self.store.save(run)
                self.store.journal(
                    run.run_id,
                    "preparation-step-finished",
                    index=index,
                    exit_code=outcome["exit_code"],
                    timed_out=outcome["timed_out"],
                    cancelled=outcome["cancelled"],
                    attempt=record["attempts"],
                )
                if protocol_error:
                    record["status"] = "cancelled" if outcome["cancelled"] else "interrupted"
                    raise protocol_error
                if outcome["exit_code"] or outcome["timed_out"] or outcome["cancelled"]:
                    record["status"] = "cancelled" if outcome["cancelled"] else "failed"
                    raise ExecutionRecoveryError(
                        "preparation step failed; inspect evidence then retry --reprepare"
                    )
            record["status"] = "success"
            self.store.save(run)
            self.store.journal(
                run.run_id,
                "preparation-succeeded",
                fingerprint=record["plan"]["fingerprint"],
                attempt=record["attempts"],
            )
        except (IsolationError, OSError) as exc:
            if record["status"] == "running":
                record["status"] = (
                    "cancelled" if self.store.cancel_requested(run.run_id) else "interrupted"
                )
            self.store.save(run)
            with contextlib.suppress(IsolationError):
                self.backend.interrupt(run.container, expected=record["resource"])
            raise ExecutionRecoveryError(str(exc)) from exc
        finally:
            finished.set()
            watcher.join(timeout=21)

    def _container_env(self, run: RunState) -> dict[str, str]:
        """Compose the constrained executor environment."""
        if self.config.execution.backend == "local":
            env = self.backend.executor_environment()
            env.update({key: value for key, value in self.secrets.items()
                        if key in secret_names(self.config.executor,
                                               self.config.execution.backend)})
            return env
        env = build_container_env(
            self.worktrees.admin_dir_name(run.run_id),
            self.config.agent.name,
            self.config.agent.email,
        )
        env.update(self.config.container.runtime_env)
        env.update(self.secrets)
        env.update(self.backend.executor_environment())
        return env

    def _cost_spent(self, run: RunState) -> float:
        """Sum durable per-launch executor cost records."""
        return sum(
            float(event.get("cost_usd", 0) or 0)
            for event in self.store.read_journal(run.run_id)
            if event.get("event") == "usage"
            and isinstance(event.get("cost_usd", 0), (int, float))
        )

    def _refresh_budgets(self, run: RunState) -> bool:
        """
        Reread only budgets at an execution boundary, retaining all job evidence.
        run: Current job to fail closed on unavailable or changed input.
        Returns: True when the selected source remains valid and only budgets changed.
        """
        if self.config.source_path is None:
            return True  # Directly injected configurations have no on-disk source.
        try:
            current = load_config(self.config.source_path)
            if validate_budgets(current):
                raise ValueError("invalid budgets")
            previous = self._job_project_config or self.config
            if self._job_run_id == run.run_id:
                previous = job_execution_config(previous, run.execution["plan"])
                current = job_execution_config(current, run.execution["plan"])
            before, after = previous.to_dict(), current.to_dict()
            before.pop("budgets")
            after.pop("budgets")
            raw_before, raw_after = dict(previous.raw), dict(current.raw)
            raw_before.pop("budgets", None)
            raw_after.pop("budgets", None)
            for value in (before, after, raw_before, raw_after):
                polling = dict(value.get("polling", {}))
                polling.pop("max_concurrent_runs", None)
                value["polling"] = polling
            # JSON preserves scalar types where Python equality conflates
            # False with 0 or True with 1. Raw binding also rejects unknown keys.
            if any(json.dumps(left, sort_keys=True, allow_nan=False)
                   != json.dumps(right, sort_keys=True, allow_nan=False)
                   for left, right in ((before, after), (raw_before, raw_after))):
                raise ValueError("non-budget configuration changed")
        except (OSError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
            self._fail_immediately(
                run, "BUDGET_CONFIG_INVALID",
                "Cannot refresh budgets: restore a valid configuration with unchanged "
                "non-budget settings before retrying this job.",
            )
            return False
        self.config.budgets = current.budgets
        return True

    def _launch_available(self, run: RunState) -> bool:
        """A completed task may still need a new validation or a return to work."""
        limit = self.config.budgets.max_iterations
        if run.iterations < limit:
            return True
        self._fail_immediately(run, "BUDGET_EXHAUSTED",
                               f"iteration budget reached ({run.iterations}/{limit})")
        return False

    def _file_count(self, run: RunState, *, final: bool = False) -> int:
        """Retry only Git reads. An unresolved integration permits repair, never handoff."""
        def measure() -> int:
            if not final and self.worktrees.merge_in_progress(run.run_id):
                return 0
            return self.worktrees.changed_files(run.run_id, run.base_ref)

        try:
            count = self._transient(run, "changed-files", measure)
        except IsolationError as exc:
            raise ExecutionRecoveryError(f"file measurement failed: {exc}") from exc
        if type(count) is not int or count < 0:
            raise ExecutionRecoveryError("invalid changed-file count")
        return count

    def _budget_exceeded(self, run: RunState, *, include_launch: bool = True,
                         measured: int | None = None, launches: int = 1) -> str:
        """
        Return an exhausted budget; completion does not authorize another launch.
        launches: How many launches the next step takes.
        """
        budgets = self.config.budgets
        if include_launch and run.iterations + launches > budgets.max_iterations:
            needed = f"; the next step takes {launches} launches" if launches > 1 else ""
            return f"iteration budget reached ({run.iterations}/{budgets.max_iterations}){needed}"
        if run.active_work_seconds(utc_now_iso()) >= budgets.max_wall_clock_seconds:
            return f"active work clock reached {budgets.max_wall_clock_seconds}s"
        if budgets.max_cost_usd > 0:
            cost_spent = self._cost_spent(run)
            if cost_spent >= budgets.max_cost_usd:
                return f"cost budget reached (${cost_spent:.2f})"
        if measured is None and run.base_ref and self.worktrees.exists(run.run_id):
            measured = self._file_count(run, final=run.stage == "done")
        if measured is not None and measured > budgets.max_files_touched:
            return f"file budget exceeded ({measured}/{budgets.max_files_touched})"
        return ""

    def _ticket_from_snapshot(self, run: RunState) -> Ticket:
        """Rebuild prompt context from the latest persisted ticket snapshot."""
        data = self.store.load_ticket(run.run_id)
        return Ticket(
            iid=run.ticket_iid,
            title=str(data.get("title", "")),
            description=str(data.get("description", "")),
            labels=list(data.get("labels", [])),
            author=str(data.get("author", "")),
            web_url=str(data.get("web_url", "")),
        )

    def _status_body(self, run: RunState) -> str:
        """Render current lifecycle and checkpoint evidence for the ticket."""
        body = self.identity.status_comment(
            run.run_id, run.lifecycle, run.stage, utc_now_iso()
        )
        backend = run.execution["plan"]["backend"]
        body += f"\nExecution backend: {backend}"
        if (self.config.delivery.publish_checkpoints or run.checkpoint_remote_commit
                or run.checkpoint_error):
            body += (
                f"\n\nWork in progress; checkpoint visibility does not approve delivery.\n"
                f"Branch: {self._checkpoint_branch_link(run)}\n"
                f"Last verified remote checkpoint: `{run.checkpoint_remote_commit or 'none'}`\n"
                + (f"Remote checkpoint stale: {_sanitize(run.checkpoint_error)}\n"
                   if run.checkpoint_error else "")
            )
        return body

    def _deliver_status(self, run: RunState, record: dict[str, Any]) -> int:
        """Deliver current status and labels, retaining identity before label writes."""
        comment_id = self._deliver_outbox_record(run, record)
        marker = self.identity.make_marker(
            run.run_id, "status-replay", notification=record["id"]
        )
        self.forge.edit_comment(
            run.ticket_iid, comment_id, f"{marker}\n{self._status_body(run)}"
        )
        run.status_comment_id = comment_id
        record["edit_id"] = comment_id
        self.store.save(run)
        self._status_labels(run)
        return comment_id

    def _status(self, run: RunState) -> None:
        """Persist and deliver lifecycle status and labels idempotently."""
        notification_id = uuid4().hex
        marker = self.identity.make_marker(
            run.run_id, "status-replay", notification=notification_id
        )
        record = {
            "id": notification_id,
            "kind": "status",
            "surface": "ticket",
            "resource": run.ticket_iid,
            "edit_id": run.status_comment_id,
            "body": f"{marker}\n{self._status_body(run)}",
            "attempts": 0,
            "next_attempt_at": utc_now_iso(),
            "last_error": "",
        }
        run.notification_outbox.append(record)
        self.store.save(run)
        try:
            self._deliver_status(run, record)
        except ForgeError as exc:
            record["attempts"] = 1
            record["last_error"] = _sanitize(exc)
            record["next_attempt_at"] = self._next_retry_time(1)
            if run.lifecycle in {"cancelled", "done", "failed", "handed-off", "handoff-pending"}:
                self.store.save(run)
                self.store.journal(
                    run.run_id, "notification-blocked", code="STATUS_NOTIFICATION",
                    evidence=_sanitize(exc), terminal_lifecycle=run.lifecycle,
                )
                return
            self._notification_transport_failure(run, "STATUS_NOTIFICATION", exc)
            return
        run.notification_outbox = [
            item for item in run.notification_outbox if item.get("id") != notification_id
        ]
        self.store.save(run)

    def _status_labels(self, run: RunState) -> None:
        """Map schema-1 lifecycle to existing ticket labels."""
        lifecycle = self.config.labels.lifecycle
        known = [
            lifecycle.ready,
            lifecycle.working,
            lifecycle.clarify,
            lifecycle.review,
            lifecycle.failed,
            lifecycle.done,
        ]
        selected = {
            "working": lifecycle.working,
            "publishing": lifecycle.working,
            "parked-clarification": lifecycle.clarify,
            "awaiting-approval": lifecycle.working,
            "in-review": lifecycle.review,
            "failed": lifecycle.failed,
            "done": lifecycle.done,
        }.get(run.lifecycle)
        if selected:
            self.forge.add_labels(run.ticket_iid, [selected])
        self.forge.remove_labels(
            run.ticket_iid, [item for item in known if item != selected]
        )

    def _teardown(self, run: RunState, *, remove_worktree: bool) -> None:
        """Remove execution resources while retaining local state evidence."""
        self._verify_run_resources(run)
        pinned_native = run.execution["plan"]["backend"] == "local"
        if pinned_native and not run.execution.get("resource"):
            # Admission resolves the native plan before provisioning. Absence
            # of its control directory proves that there is no scope to stop.
            control = self.store.run_dir(run.run_id) / "local-control"
            try:
                control.lstat()
            except FileNotFoundError:
                pass
            else:
                raise IsolationError("unrecorded native control prevents cancellation cleanup")
        elif pinned_native:
            # The saved plan decides: the project may have switched backend since.
            self.backend.remove(run.container, expected=run.execution.get("resource") or None)
        else:
            self.containers.release_owned(
                run.container, self.worktrees.repo_path, self.worktrees.path_for(run.run_id),
                self._io_dir(run.run_id), expected=run.execution.get("resource") or None,
            )
        if remove_worktree:
            try:
                self.worktrees.remove(run.run_id, delete_branch=run.branch)
            except IsolationError as exc:
                self.log(f"{run.run_id}: worktree husk retained for cleanup: {exc}")

    def _journal_usage(self, run: RunState, context: str, result: GateRun) -> None:
        """Persist one launch's telemetry status plus observed usage."""
        captured = self.config.metrics.capture_tokens
        observed_tokens = (result.tokens_reported
                           if result.tokens_reported is not None
                           else bool(result.tokens_in or result.tokens_out))
        observed_cost = result.cost_reported or result.cost_usd > 0
        model = result.model or self.config.executor.model or None
        self.store.journal(
            run.run_id,
            "usage-observation",
            schema=1,
            event_id=f"{run.run_id}:{run.iterations}",
            attempt=run.iterations,
            stage=context,
            review_round=run.review_rounds,
            executor=EXECUTOR_NAME,
            model=model,
            token_status=("disabled" if not captured else
                          "reported" if observed_tokens else "unavailable"),
            cost_status=("disabled" if not captured else
                         "reported" if observed_cost else "unavailable"),
            tokens_in=result.tokens_in if captured and observed_tokens else None,
            tokens_out=result.tokens_out if captured and observed_tokens else None,
              cache_read_tokens=(result.cache_read_tokens
                                 if captured and observed_tokens else None),
              cache_write_tokens=(result.cache_write_tokens
                                  if captured and observed_tokens else None),
              input_includes_cache=True,
            cost_usd=result.cost_usd if captured and observed_cost else None,
        )
        if self.config.metrics.capture_tokens and observed_tokens and (
            result.tokens_in or result.tokens_out or result.cost_usd
        ):
            self.store.journal(
                run.run_id,
                "usage",
                event_id=f"{run.run_id}:{run.iterations}",
                attempt=run.iterations,
                context=context,
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                  cache_read_tokens=result.cache_read_tokens,
                  cache_write_tokens=result.cache_write_tokens,
                  input_includes_cache=True,
                cost_usd=result.cost_usd,
                cost_reported=result.cost_reported or result.cost_usd > 0,
                executor=EXECUTOR_NAME,
                model=model,
                review_round=run.review_rounds,
            )

    def _journal_artifacts(self, run: RunState, context: str, result: GateRun) -> None:
        """Link immutable per-launch executor evidence into the audit log."""
        # Every completed attempt supersedes earlier output, including unavailable capture.
        self.store.journal(
            run.run_id,
            "executor-artifacts",
            context=context,
            artifacts=result.artifact_dirs,
            diagnostics=record_diagnostics(self.store.run_dir(run.run_id), run.run_id,
                                           run.iterations, context, result),
        )

    def _record_metrics(self, run: RunState) -> None:
        """Record terminal metrics without letting metrics break a run."""
        if not self.config.metrics.enabled:
            return
        try:
            files = 0
            if run.base_ref and self.worktrees.exists(run.run_id):
                with contextlib.suppress(IsolationError):
                    files = self.worktrees.changed_files(run.run_id, run.base_ref)
            summary = metrics.summarize_run(self.store, run.run_id, files)
            metrics.record_summary(
                self.config.metrics.db_path,
                summary,
                self.config.metrics.export_jsonl,
            )
        except Exception as exc:  # noqa: BLE001 - metrics are explicitly best-effort
            self.log(f"{run.run_id}: metrics recording failed: {exc}")
