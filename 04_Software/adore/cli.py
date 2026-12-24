"""Command-line interface over the ADORE runtime package."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
import contextlib
from dataclasses import asdict
import json
from pathlib import Path
import re
import sys
from threading import Event
import tomllib

from adore import __version__, metrics
from adore.branding import PACKAGE_NAME, PRODUCT_NAME
from adore.clone_cleanup import clone_decision, project_clone_decision
from adore.config import Config, load_config, validate_config
from adore.config_edit import ConfigEditLockedError, config_edit_lock
from adore.deletion_audit import DeletionAudit, DeletionAuditError
from adore.diagnosis import DiagnosisError, DiagnosisResult, diagnose
from adore.forge import ForgeError
from adore.isolation import IsolationError
from adore.local_execution import LocalPrerequisiteError, local_probe_failure
from adore.local_process import LocalExecutionError
from adore.orchestrator import LockHeldError, Orchestrator
from adore.preparation import PreparationError, preview_plan, public_plan
from adore.process_log import ProcessLogger, process_log_path
from adore.profiles import ProfileError, ProfileStore, resolve_config_path
from adore.prompts import PromptError
from adore.start_result import emit_restart_result, emit_retry_result, emit_start_result
from adore.state import StateError, StateStore
from adore.util import force_rmtree, parse_duration, run_command
from adore.wizard import ConsoleAsker, ScriptedAsker, WizardError, run_wizard

EXIT_OK = 0
EXIT_ERROR = 1

# config-key path components that would carry a secret VALUE; config.toml only
# ever holds the NAMES of secrets ([executor] env_keys), so `config set` on one
# of these is refused and the operator is pointed at .env.
_SECRET_KEY_RE = re.compile(
    r"(?:^|[._-])(?:token|secret|password|passwd|api[_-]?key|apikey|credential"
    r"|private[_-]?key)s?(?:$|[._-])",
    re.IGNORECASE,
)
# ADORE's own settings whose names look like credentials but hold no secret.
_NOT_SECRET_KEYS = frozenset({"metrics.capture_tokens"})


def _is_secret_key(dotted_key: str) -> bool:
    """Whether a dotted config key names a secret (see _SECRET_KEY_RE)."""
    return dotted_key not in _NOT_SECRET_KEYS and bool(_SECRET_KEY_RE.search(dotted_key))


def _build_parser() -> argparse.ArgumentParser:
    """
    Build the top-level argument parser and subcommands.
    Returns: Configured argparse.ArgumentParser.
    """
    parser = argparse.ArgumentParser(prog=PACKAGE_NAME, description=PRODUCT_NAME)
    parser.add_argument(
        "--version", action="version", version=f"{PACKAGE_NAME} {__version__}"
    )
    parser.add_argument("-c", "--config", default=None,
                        help="Path to config.toml (overrides --profile / active profile)")
    parser.add_argument("--profile", metavar="NAME",
                        help="Use a runtime-project profile's config")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="Run the poller")
    run.add_argument("--loop", action="store_true", help="Long-running loop")
    run.add_argument("--once", action="store_true", help="Single poll pass")
    run.add_argument("--dry-run", action="store_true", help="Show actions without side effects")
    run.add_argument("--ticket", type=int, metavar="IID",
                     help="Run one eligible ticket (with --once); readiness still applies")
    run.add_argument("--workflow", choices=("aegis", "direct"),
                     help="Workflow for --once --ticket; otherwise use the project default")

    run.add_argument("--admit-only", action="store_true",
                     help="Reserve one job without launching its executor (requires --once)")
    conduct = sub.add_parser("conduct", help="Conduct exactly one reserved, owned run")
    conduct.add_argument("run_id")
    conduct.add_argument("--config-revision", required=True,
                         help="SHA-256 of the exact project configuration bytes")

    sub.add_parser("status", help="Show overall state")
    pi = sub.add_parser("pi", help="Manage the pinned native Pi installation")
    pi.add_argument("action", choices=("install", "verify"))
    sub.add_parser("runs", help="List schema-1 working/parked/approval/review runs")
    sub.add_parser("pause", help="Stop picking new tickets")
    sub.add_parser("resume", help="Allow picking new tickets")
    sub.add_parser("cleanup", help="Remove this project's finished and orphaned run resources")

    for name in ("retry", "cancel", "logs", "handoff"):
        p = sub.add_parser(name, help=f"{name} a run")
        p.add_argument("run_id")
        if name == "retry":
            p.add_argument(
                "--reprepare",
                action="store_true",
                help=("Acknowledge full recipe replay in a fresh owned container "
                      "with retained worktree"),
            )

    explain = sub.add_parser(
        "diagnose", help="Ask the project's model why a failed run failed")
    explain.add_argument("run_id")

    delete = sub.add_parser("delete", help="Hard-remove a run including state")
    delete.add_argument("run_id")
    delete.add_argument("--force", action="store_true")
    delete.add_argument("--owned-resources", action="store_true",
                        help="Release proven owned native resources despite settings drift")
    restart = sub.add_parser("restart", help="Restart a confirmed failed or cancelled job")
    restart.add_argument("run_id")
    restart.add_argument("--workflow", choices=("aegis", "direct"),
                         help="Workflow for the new job; otherwise use the project default")
    restart.add_argument("--force", action="store_true")
    restart.add_argument("--admit-only", action="store_true",
                         help="Return after durable admission for the web run worker")
    restart.add_argument("--expected-revision", required=True,
                         help="SHA-256 of the confirmed failed run state")

    reset = sub.add_parser("reset", help="Force a run back to a stage")
    reset.add_argument("run_id")
    reset.add_argument("--to", required=True,
                       help="Target stage (an AEGIS stage or 'publishing')")
    reset.add_argument("--force", action="store_true",
                       help="Required: resetting re-runs work (cost, churn)")

    stats = sub.add_parser("stats", help="Show statistics")
    stats.add_argument("--since", help='Window, e.g. "30d" or "12h"')
    stats.add_argument("--by", choices=["priority", "outcome"])
    stats.add_argument("--html", action="store_true",
                       help="Write the static HTML dashboard")
    stats.add_argument("--rebuild", action="store_true",
                       help="Re-summarize all terminal runs into the database")

    report = sub.add_parser("report", help="Show a run report")
    report.add_argument("run_id")

    export = sub.add_parser("export", help="Export metrics")
    export.add_argument("--csv", action="store_true")

    cfg = sub.add_parser("config", help="Config helpers")
    cfg.add_argument("action", choices=["show", "validate", "plan", "set"])
    cfg.add_argument("key", nargs="?")
    cfg.add_argument("value", nargs="?")

    init = sub.add_parser("init", help="Assisted setup: create a runtime-project profile")
    init.add_argument("name", nargs="?", help="Profile name (asked if omitted)")
    init.add_argument("--force", action="store_true", help="Overwrite an existing profile")
    init.add_argument("--answers", metavar="FILE",
                      help="TOML file of answers for non-interactive setup (field key = value)")

    prof = sub.add_parser("profile", help="Manage runtime-project profiles")
    prof_sub = prof.add_subparsers(dest="profile_action", required=True)
    prof_sub.add_parser("list", help="List profiles")
    for action in ("show", "use"):
        p = prof_sub.add_parser(action, help=f"{action} a profile")
        p.add_argument("name")
    p_rename = prof_sub.add_parser("rename", help="Rename a profile")
    p_rename.add_argument("old")
    p_rename.add_argument("new")
    p_delete = prof_sub.add_parser("delete", help="Delete a profile and its state")
    p_delete.add_argument("name")
    p_delete.add_argument("--force", action="store_true")
    p_delete.add_argument("--remove-resources", action="store_true",
                          help="Also remove the project's containers and worktrees, "
                               "keeping human-owned ones")
    p_delete.add_argument("--remove-clone", action="store_true",
                          help="With --remove-resources, also remove the local clone when "
                               "it is ADORE's own under <ADORE home>/repos")
    p_path = prof_sub.add_parser("path", help="Print a profile's config.toml path")
    p_path.add_argument("name", nargs="?", help="Defaults to the active profile")

    return parser


def _load(args: argparse.Namespace) -> Config | None:
    """
    Resolve and load the config (explicit -c > --profile > active
                profile > ./config.toml) and load it.
    Sets args.config to the resolved path so handlers display it,
                and records a use on the resolved profile (use_count /
                last_used_at). Resolution and load errors print a readable hint.
    args: Parsed arguments (args.config, args.profile).
    Returns: The Config, or None after printing a readable error.
    """
    store = ProfileStore()
    try:
        path, profile = resolve_config_path(
            getattr(args, "config", None), getattr(args, "profile", None), store=store
        )
    except ProfileError as exc:
        print(f"error: {exc}")
        print("hint: list profiles with `adore profile list`")
        return None
    args.config = str(path)
    from adore.web.worker_context import current_context

    context = current_context()
    if context is not None:
        context.validate_configuration(path)
    try:
        config = load_config(path)
    except FileNotFoundError:
        print(f"error: config file not found: {path}")
        if profile:
            print(f"hint: profile {profile!r} has no config.toml; "
                  f"re-create it with `adore init {profile} --force`")
        else:
            print("hint: copy config.example.toml to config.toml, or create a "
                  "profile with `adore init <name>`")
        return None
    except tomllib.TOMLDecodeError as exc:
        print(f"error: {path} is not valid TOML: {exc}")
        return None
    except (TypeError, AttributeError) as exc:
        # Names are derived while loading; a value of the wrong TOML type fails there.
        print(f"error: {path} has a setting of the wrong TOML type: {exc}")
        print("hint: compare it with the Configuration Reference")
        return None
    if profile:
        with contextlib.suppress(ProfileError):
            store.touch(profile)
    return config


def _store(config: Config) -> StateStore:
    """
    Build the state store from config.
    config: Loaded configuration.
    Returns: The StateStore for this deployment.
    """
    store = StateStore(config.state.store_root, config.agent.slug)
    from adore.web.worker_context import current_context

    context = current_context()
    if context is not None:
        store.before_write = context.authorize
    return store


def _env_file_for_config(config_path: str | Path) -> Path:
    """
    Resolve the secret file used for an engine command.
    Prefer `.env` beside the resolved config/profile. If it is not
                present, use cwd `.env`; `Orchestrator.from_config` still gives
                the process environment final precedence.
    config_path: Resolved config path selected by `_load`.
    Returns: Preferred existing path, or the cwd fallback path.
    """
    beside_config = Path(config_path).expanduser().resolve().parent / ".env"
    cwd_fallback = Path.cwd() / ".env"
    return beside_config if beside_config.is_file() else cwd_fallback


_DELETABLE_RUN_LIFECYCLES = {"done", "failed", "cancelled", "handed-off", "handoff-pending"}


@contextlib.contextmanager
def _operator_lock(store: StateStore) -> Iterator[None]:
    """
    Hold the single-conductor lock around an operator mutation.
    store: State store whose lock protects the selected profile.
    Raises LockHeldError: When a live or unknown holder owns the lock.
    """
    if not store.acquire_lock():
        info = store.lock_info()
        pid = info.get("pid") if info else None
        holder = f"pid {pid}" if isinstance(pid, int) else "an unknown holder"
        raise LockHeldError(
            f"the web worker, poller or another operator holds the lock ({holder}); "
            "pause the project in web Project Summary (Pause monitoring), then wait "
            "for the current bounded job to finish; a CLI poller must also be stopped"
        )
    try:
        yield
    finally:
        store.release_lock()


# COMMAND HANDLERS


def _toml_scalar_literal(value: str) -> str:
    """
    Render a CLI value string as a TOML scalar literal.
    Inference order: `true`/`false` -> bool; an integer -> int; a
                number with a decimal point or exponent -> float; anything else
                -> a quoted basic string (so version-like `1.2.3` stays a
                string). Callers document that the type is inferred from the
                value text.
    value: Raw value from the command line.
    Returns: A TOML literal safe to splice into the config text.
    """
    text = value.strip()
    if text in ("true", "false"):
        return text
    if re.fullmatch(r"[+-]?\d+", text):
        return str(int(text))
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?", text) and (
        "." in text or "e" in text.lower()
    ):
        return repr(float(text))
    escaped = (
        value.replace("\\", "\\\\").replace('"', '\\"')
        .replace("\n", "\\n").replace("\t", "\\t").replace("\r", "\\r")
    )
    return f'"{escaped}"'


def _inline_comment(line: str) -> str:
    """
    Return a line's trailing `# ...` comment, or "" if none.
    Quote-aware so a `#` inside a string value is not mistaken for a
                comment. Basic heuristic (enough for scalar config lines); it
                never splits inside single- or double-quoted text.
    line: A config line.
    Returns: The comment substring starting at `#`, or "".
    """
    quote = ""
    for index, char in enumerate(line):
        if quote:
            if char == quote:
                quote = ""
        elif char in ('"', "'"):
            quote = char
        elif char == "#":
            return line[index:]
    return ""


def _newline(text: str) -> str:
    """A config text's line ending: CR LF when it has one, else LF."""
    return "\r\n" if "\r\n" in text else "\n"


def _set_toml_scalar(text: str, dotted_key: str, value: str, *, literal: str | None = None) -> str:
    """
    Set one scalar key in TOML text, preserving comments/other lines.
    `dotted_key` is `<table...>.<name>` (for example
                `budgets.max_iterations` or `labels.lifecycle.ready`). An
                existing key's value is replaced in place (its indentation
                kept); a key absent from an existing table is inserted just
                after the table header; an absent table is appended at the end.
                Everything else - comments, blank lines, other keys - is left
                untouched, byte for byte. A replaced line keeps its own line
                ending and an added line takes the text's (see _newline). Only
                scalars are supported.
    text: Current config file text.
    dotted_key: Dotted table+key path.
    value: Raw value (type inferred by _toml_scalar_literal).
    literal: Exact TOML literal to write instead of inferring one
                (callers pass a validated, already quoted string).
    Returns: The updated config text.
    Raises ValueError: When the key is not a `<table>.<name>` path.
    """
    parts = [part for part in dotted_key.split(".") if part]
    if len(parts) < 2:
        raise ValueError(
            f"key must be <section...>.<name> (e.g. budgets.max_iterations): "
            f"{dotted_key!r}"
        )
    *table_parts, key = parts
    table = ".".join(table_parts)
    scalar = literal if literal is not None else _toml_scalar_literal(value)
    changed = _splice_toml_scalar(text, table, key, f"{key} = {scalar}")
    _require_only_key_changed(text, changed, table_parts, key, scalar)
    return changed


_TOML_HEADER_RE = re.compile(
    r"\s*(\[\[?)\s*([A-Za-z0-9_\-]+(?:\s*\.\s*[A-Za-z0-9_\-]+)*)\s*(\]\]?)\s*(?:#.*)?"
)


def toml_table_header(line: str) -> str | None:
    """
    Name the table a TOML header line opens, whatever its spacing or comment.
    line: One line of TOML text, with or without its line ending.
    Returns: `name` for `[name]`, `[[name]]` for an array-of-tables header,
                or None when the line is not a bare-key header.
    """
    match = _TOML_HEADER_RE.fullmatch(line.rstrip("\r\n"))
    if match is None or len(match.group(1)) != len(match.group(3)):
        return None
    name = ".".join(part.strip() for part in match.group(2).split("."))
    return name if match.group(1) == "[" else f"[[{name}]]"


def _splice_toml_scalar(text: str, table: str, key: str, new_line: str) -> str:
    """Replace or insert `new_line` for `key` in `[table]`, touching no other line."""
    newline = _newline(text)
    # Split on LF only: each line keeps its own CR, so joining with LF gives
    # every untouched line back byte for byte.
    lines = text.split("\n")
    header_idx = next(
        (i for i, line in enumerate(lines) if toml_table_header(line) == table), None
    )
    if header_idx is None:
        prefix = "" if text == "" or text.endswith("\n") else newline
        return f"{text}{prefix}{newline}[{table}]{newline}{new_line}{newline}"

    block_end = next(
        (j for j in range(header_idx + 1, len(lines)) if toml_table_header(lines[j]) is not None),
        len(lines),
    )
    spelled = "|".join(re.escape(form) for form in (key, f'"{key}"', f"'{key}'"))
    key_re = re.compile(rf"^(\s*)(?:{spelled})\s*=")
    for k in range(header_idx + 1, block_end):
        body = lines[k].removesuffix("\r")
        match = key_re.match(body)
        if match:
            comment = _inline_comment(body)
            suffix = f"  {comment}" if comment else ""
            lines[k] = f"{match.group(1)}{new_line}{suffix}{lines[k][len(body):]}"
            return "\n".join(lines)
    if header_idx == len(lines) - 1:  # unterminated header: the new line ends the file
        lines[header_idx] += newline.removesuffix("\n")
        lines.append(new_line)
    else:
        lines.insert(header_idx + 1, new_line + newline.removesuffix("\n"))
    return "\n".join(lines)


def _require_only_key_changed(
    before: str, after: str, table_parts: list[str], key: str, scalar: str
) -> None:
    """
    Refuse a text edit unless its only parsed effect is the requested value.
    A spelling the line editor does not handle (a dotted key, an inline
                table, a quoted header) would otherwise add a duplicate key or
                change another table's key; this turns every such case into
                a refusal instead of a wrong file.
    Raises ValueError: When either text is not TOML or anything else changed.
    """
    try:
        expected = tomllib.loads(before)
        changed = tomllib.loads(after)
        wanted = tomllib.loads(f"v = {scalar}")["v"]
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"cannot edit this config's spelling of the key: {exc}") from exc
    node = expected
    for part in table_parts:
        node = node.setdefault(part, {})
        if not isinstance(node, dict):
            raise ValueError("cannot edit this config's spelling of the key")
    node[key] = wanted
    if changed != expected:
        raise ValueError("cannot edit this config's spelling of the key")


def _config_set(args: argparse.Namespace) -> int:
    """
    Handle `adore config set <section.key> <value>`.
    Resolves the config file with the same precedence as every other
                command (explicit -c > --profile > active profile > ./config.toml),
                refuses secret-looking keys (they belong in .env), edits one
                scalar preserving comments, then writes ONLY when the whole
                resulting config still loads and validates. The write is atomic.
    args: Parsed arguments (key, value, config, profile).
    Returns: Process exit code.
    """
    if not args.key or args.value is None:
        print("usage: adore config set <section.key> <value>")
        return EXIT_ERROR
    if _is_secret_key(args.key):
        print("error: secrets never go in config.toml; put the value in .env and "
              "reference its NAME via [executor] env_keys")
        return EXIT_ERROR
    try:
        path, _profile = resolve_config_path(
            getattr(args, "config", None), getattr(args, "profile", None),
            store=ProfileStore(),
        )
    except ProfileError as exc:
        print(f"error: {exc}")
        return EXIT_ERROR
    try:
        with config_edit_lock(path):
            return _config_set_locked(args, path)
    except ConfigEditLockedError as exc:
        print(f"error: {exc}")
        return EXIT_ERROR


def _config_set_locked(args: argparse.Namespace, path: Path) -> int:
    """Validate and atomically write one scalar under the edit lock."""
    args.config = str(path)
    try:
        original = path.read_bytes().decode("utf-8")  # bytes: keep line endings
    except FileNotFoundError:
        print(f"error: config file not found: {path}")
        return EXIT_ERROR
    except OSError as exc:
        print(f"error: cannot read {path}: {exc}")
        return EXIT_ERROR
    try:
        updated = _set_toml_scalar(original, args.key, args.value)
    except ValueError as exc:
        print(f"error: {exc}")
        return EXIT_ERROR
    # Validate by loading the candidate from a temp file first; only replace the
    # real config when it still parses AND validates. tmp + replace is atomic.
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_bytes(updated.encode("utf-8"))
    except OSError as exc:
        print(f"error: cannot write {tmp}: {exc}")
        return EXIT_ERROR
    try:
        try:
            candidate = load_config(tmp)
            issues = validate_config(candidate)
        except tomllib.TOMLDecodeError as exc:
            print(f"error: the edit produced invalid TOML: {exc}")
            return EXIT_ERROR
        except Exception as exc:  # noqa: BLE001 - any load failure => reject
            print(f"error: the edit produced an unusable config: {exc}")
            return EXIT_ERROR
        if issues:
            print(f"refusing to write {args.key}: {len(issues)} config issue(s):")
            for issue in issues:
                print(f"  - {issue}")
            return EXIT_ERROR
        if candidate.execution.preparation or candidate.execution.backend == "local":
            try:
                preview_plan(candidate, runner=run_command)
            except PreparationError as exc:
                print(f"refusing execution selection: {exc}")
                return EXIT_ERROR
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    print(f"{path}: set {args.key} = {args.value.strip()}")
    return EXIT_OK


def _cmd_config(args: argparse.Namespace) -> int:
    """
    Handle `adore config show|validate|set`.
    args: Parsed arguments.
    Returns: Process exit code.
    """
    if args.action == "set":
        return _config_set(args)
    config = _load(args)
    if config is None:
        return EXIT_ERROR
    if args.action == "show":
        print(json.dumps(config.to_dict(), indent=2, ensure_ascii=False))
        return EXIT_OK
    issues = validate_config(config)
    if issues:
        print(f"{args.config}: {len(issues)} issue(s)")
        for issue in issues:
            print(f"  - {issue}")
        return EXIT_ERROR
    if args.action == "plan" or config.execution.preparation:
        try:
            plan = preview_plan(config, runner=run_command)
        except PreparationError as exc:
            print(f"error: {exc}")
            return EXIT_ERROR
        if args.action == "plan":
            print(json.dumps(public_plan(plan), indent=2, ensure_ascii=False))
            return EXIT_OK
    print(f"{args.config}: OK")
    return EXIT_OK


def _cmd_status(args: argparse.Namespace) -> int:
    """
    Handle `adore status`: config health, lock, pause, run counts.
    args: Parsed arguments.
    Returns: Process exit code.
    """
    config = _load(args)
    if config is None:
        return EXIT_ERROR
    issues = validate_config(config)
    store = _store(config)
    runs = store.list_runs()
    invalid = store.invalid_runs()
    by_lifecycle: dict[str, int] = {}
    for run in runs:
        by_lifecycle[run.lifecycle] = by_lifecycle.get(run.lifecycle, 0) + 1
    lock = store.lock_info()

    print(f"{config.agent.name} status")
    print(f"  config : {args.config} ({'OK' if not issues else f'{len(issues)} issue(s)'})")
    print(f"  store  : {store.root}")
    print(f"  paused : {'yes' if store.is_paused() else 'no'}")
    print(f"  lock   : {'held (pid ' + str(lock.get('pid', '?')) + ')' if lock else 'free'}")
    breakdown = ", ".join(f"{count} {name}" for name, count in sorted(by_lifecycle.items()))
    print(f"  runs   : {len(runs)} total" + (f" ({breakdown})" if breakdown else ""))
    if invalid:
        print(f"  CORRUPT: {len(invalid)} run(s) with unreadable state: {', '.join(invalid)}")
        print("           these runs are skipped; inspect or remove them manually")
    return EXIT_OK


def _cmd_runs(args: argparse.Namespace) -> int:
    """
    Handle `adore runs`: list persisted runs as a table.
    args: Parsed arguments.
    Returns: Process exit code.
    """
    config = _load(args)
    if config is None:
        return EXIT_ERROR
    store = _store(config)
    runs = store.list_runs()
    invalid = store.invalid_runs()
    if not runs and not invalid:
        print("no runs")
        return EXIT_OK
    if runs:
        header = f"{'RUN-ID':<40} {'TICKET':>6} {'STAGE':<14} {'LIFECYCLE':<10} UPDATED"
        print(header)
        for run in runs:
            print(
                f"{run.run_id:<40} {run.ticket_iid:>6} {run.stage:<14} "
                f"{run.lifecycle:<10} {run.updated_at}"
            )
    for run_id in invalid:
        print(f"{run_id:<40} {'?':>6} {'?':<14} {'CORRUPT':<10} state.json unreadable")
    return EXIT_OK


def _cmd_pause(args: argparse.Namespace, *, paused: bool) -> int:
    """
    Handle `adore pause` / `adore resume`.
    args: Parsed arguments.
    paused: True to pause, False to resume.
    Returns: Process exit code.
    """
    config = _load(args)
    if config is None:
        return EXIT_ERROR
    store = _store(config)
    if paused:
        store.pause()
        print("paused: no new tickets will be picked (in-flight runs continue)")
    else:
        store.resume()
        print("resumed: ticket pickup is allowed again")
    return EXIT_OK


def _engine(args: argparse.Namespace) -> tuple[Config, Orchestrator] | None:
    """
    Load + validate config, then build the engine.
    Engine commands refuse to start on an invalid config -
                `validate at startup` is the design contract (12a).
    args: Parsed arguments.
    Returns: (config, orchestrator), or None after a printed error.
    """
    config = _load(args)
    if config is None:
        return None
    issues = validate_config(config)
    if issues:
        print(f"error: {args.config} has {len(issues)} issue(s); "
              "run `adore config validate`")
        return None
    options = {"cleanup_only": True} if (
        args.command == "delete" and getattr(args, "owned_resources", False)
    ) else {}
    engine = Orchestrator.from_config(
        config, env_file=_env_file_for_config(args.config), **options,
    )
    profiles = ProfileStore()
    matches = [item for item in profiles.list_profiles()
               if profiles.config_path(item.name).resolve() == Path(args.config).resolve()]
    if len(matches) == 1:
        bound_profile = matches[0]
        def admission_guard() -> None:
            """Recheck the exact profile under admission after archive/delete barriers."""
            try:
                current = profiles.load(bound_profile.name)
            except (ProfileError, OSError) as exc:
                raise LockHeldError("project admission target is unavailable") from exc
            if current.project_id != bound_profile.project_id or current.archived:
                raise LockHeldError("project admission is stopped or its identity changed")
        engine.admission_guard = admission_guard
    database = profiles.home / "web.db"
    if database.is_file() and len(matches) == 1:
        from adore.web.store import WebStore

        web = WebStore(database)
        project_id = matches[0].project_id

        def run_available(run_id: str) -> bool:
            """Preserve live or uncertain web owners for standalone operators."""
            web.recover_interrupted(project_id=project_id, role="run")
            return not web.worker_heartbeats(role="run", project_id=project_id,
                                             run_id=run_id)

        engine.run_available = run_available
        engine.on_delete = lambda run_id, remove_source: web.forget_run_usage(
            project_id, run_id, remove_source=remove_source,
        )
    from adore.web.worker_context import current_context

    context = current_context()
    if context is not None:
        context.bind_engine(engine)
    return config, engine


def _not_started_code(summary: dict) -> str:
    """
    Name the stable reason a single-ticket pass started no job.
    summary: Poll summary whose `picked` is None.
    Returns: pickup_paused, at_capacity, aegis_probe_failed or not_eligible.
    """
    if summary.get("paused"):
        return "pickup_paused"
    if summary.get("at_capacity"):
        return "at_capacity"
    if summary.get("payload_error"):
        return "aegis_probe_failed"
    return "not_eligible"


def _cmd_run(args: argparse.Namespace) -> int:
    """
    Handle `adore run [--loop|--once|--dry-run]`.
    Default mode comes from [polling] mode; flags override. A
                `--once --ticket N` pass that starts no job ends with the line
                `error: ticket #N not started: <code>`, which the web worker
                reads as the operation's reason.
    args: Parsed arguments.
    Returns: Process exit code.
    """
    def finish(code: int, reason: str) -> int:
        """Append secret-free terminal evidence for a manual worker request."""
        if args.ticket is not None and not args.dry_run:
            emit_start_result(args.ticket, code, reason)
        return code

    if args.workflow is not None and (args.ticket is None or not args.once or args.loop):
        print("error: --workflow requires --once --ticket without --loop")
        return finish(EXIT_ERROR, "invalid_request")
    if args.admit_only and (not args.once or args.loop or args.dry_run):
        print("error: --admit-only requires --once without --loop or --dry-run")
        return finish(EXIT_ERROR, "invalid_request")
    if args.ticket is not None and (args.ticket < 1 or not args.once or args.loop):
        print("error: --ticket requires a positive IID and --once")
        return finish(EXIT_ERROR, "invalid_request")
    profile_store = ProfileStore()
    try:
        _path, profile_name = resolve_config_path(
            getattr(args, "config", None), getattr(args, "profile", None),
            store=profile_store,
        )
        if profile_name and profile_store.load(profile_name).archived:
            print(f"error: profile {profile_name!r} is archived; restore it before pickup")
            return finish(EXIT_ERROR, "project_archived")
    except ProfileError as exc:
        print(f"error: {exc}")
        return finish(EXIT_ERROR, "configuration_invalid")
    try:
        built = _engine(args)
    except LocalPrerequisiteError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return finish(EXIT_ERROR, "engine_setup_failed")
    except Exception:  # noqa: BLE001 - manual result must not expose setup secrets
        if args.ticket is None:
            raise
        return finish(EXIT_ERROR, "engine_setup_failed")
    if built is None:
        return finish(EXIT_ERROR, "configuration_invalid")
    config, engine = built
    logger = ProcessLogger(process_log_path(config.state.store_root))
    engine.log = logger.emit
    poll_options = {"ticket_iid": args.ticket} if args.ticket is not None else {}
    if args.workflow is not None:
        poll_options["workflow"] = args.workflow
    if args.admit_only:
        poll_options["admit_only"] = True
    if args.dry_run:
        summary = engine.poll_once(dry_run=True, **poll_options)
        logger.emit(json.dumps(summary))
        return EXIT_OK
    loop = args.loop or (config.polling.mode == "loop" and not args.once)
    if loop:
        return engine.run_loop()
    try:
        summary = engine.poll_once(**poll_options)
    except LockHeldError as exc:
        store = _store(config)
        logger.emit(f"error: {exc} ({store.lock_path})")
        logger.emit("hint: stop or wait for a live holder; `adore cleanup` reclaims "
                    "only a provably stale local lock")
        if args.ticket is not None:
            logger.emit(f"error: ticket #{args.ticket} not started: conductor_busy")
        return finish(EXIT_ERROR, "lock_held")
    except Exception as exc:  # noqa: BLE001 - one pass must not traceback
        # `run --loop` survives an unexpected fault and keeps polling, so a
        # single pass must not be noisier than the daemon for the same cause:
        # `--once` is what cron and Task Scheduler call, where a traceback is
        # just a nonzero exit with an ugly log. The run itself is already
        # failed and journaled by the engine.
        logger.emit(f"error: {exc}")
        reason = ("repository_unavailable" if isinstance(exc, ForgeError) else
                  "state_unavailable" if isinstance(exc, StateError) else "engine_fault")
        return finish(EXIT_ERROR, reason)
    logger.emit(json.dumps(summary))
    if args.ticket is not None and summary["picked"] is None:
        logger.emit(f"error: ticket #{args.ticket} not started: {_not_started_code(summary)}")
        return finish(EXIT_ERROR, summary.get("start_reason", "not_eligible"))
    return finish(EXIT_OK, "started")


def _cmd_conduct(args: argparse.Namespace) -> int:
    """
    Build a fresh conductor/executor/backend for one revision-bound run.
    args: Parsed run identity and exact configuration revision.
    Returns: Zero for an owned handled run; one for refused or unavailable authority.
    """
    if not re.fullmatch(r"[a-f0-9]{64}", args.config_revision):
        print("error: invalid configuration revision")
        return EXIT_ERROR
    try:
        built = _engine(args)
        if built is None:
            return EXIT_ERROR
        _config, engine = built
        logger = ProcessLogger(process_log_path(engine.store.run_dir(args.run_id)))
        engine.log = logger.emit
        return EXIT_OK if engine.conduct_run(args.run_id,
                                              config_revision=args.config_revision) else EXIT_ERROR
    except (LockHeldError, StateError, OSError, ValueError):
        print("error: run ownership, state or configuration revision unavailable")
        return EXIT_ERROR


def _cmd_run_op(args: argparse.Namespace) -> int:
    """
    Handle per-run operations: cancel, retry, logs, delete.
    args: Parsed arguments (args.run_id set).
    Returns: Process exit code.
    """
    def finish(code: int, reason: str, picked: int | None = None,
               retained: bool = False) -> int:
        """Bind Retry and Restart outcomes to the requested job."""
        if args.command == "retry":
            emit_retry_result(args.run_id, code, reason)
        elif args.command == "restart":
            emit_restart_result(args.run_id, args.expected_revision or "", code, reason,
                                picked, retained)
        return code

    try:
        built = _engine(args)
    except (LocalExecutionError, PermissionError) as exc:
        if args.command in {"delete", "restart"}:
            print("error: native setup or identity changed; restore settings or use "
                  "`adore delete <run-id> --force --owned-resources` for proven owned "
                  "resources; no job state was deleted")
            return finish(EXIT_ERROR, "engine_setup_failed")
        if args.command != "retry":
            raise
        cause = local_probe_failure(exc, "engine-setup-failed")
        reason = ("executable_missing" if cause in {"node-missing", "pi-missing"}
                  else cause.replace("-", "_"))
        return finish(EXIT_ERROR, reason)
    except Exception:  # noqa: BLE001 - Retry must return a closed setup outcome
        if args.command in {"delete", "restart"}:
            print("error: cannot prepare cleanup; check project configuration and host access")
            return finish(EXIT_ERROR, "engine_setup_failed")
        if args.command != "retry":
            raise
        return finish(EXIT_ERROR, "engine_setup_failed")
    if built is None:
        return finish(EXIT_ERROR, "configuration_invalid")
    config, engine = built
    store = _store(config)
    if args.command == "handoff":
        try:
            store.request_handoff(args.run_id)
            with contextlib.nullcontext():
                ok = engine.handoff(args.run_id)
                print("handed off; inspect remote checkpoint and local evidence"
                      if ok else "handoff pending; ownership has not transferred")
                return EXIT_OK if ok else EXIT_ERROR
        except LockHeldError:
            print("handoff queued; current bounded session must finish before human editing")
            return EXIT_OK
        except (StateError, OSError) as exc:
            print(f"error: cannot request handoff: {exc}")
            return EXIT_ERROR
    if args.command == "logs":
        events = store.read_journal(args.run_id)
        if not events:
            print(f"no journal for run {args.run_id}")
            return EXIT_ERROR
        for event in events:
            details = {k: v for k, v in event.items() if k not in ("ts", "event")}
            suffix = f" {json.dumps(details, ensure_ascii=False)}" if details else ""
            print(f"{event.get('ts', '?')} {event.get('event', '?')}{suffix}")
        return EXIT_OK
    # delete: destructive - confirm via --force (design 8c guardrail)
    if args.command in {"delete", "restart"}:
        if not store.exists(args.run_id):
            print(f"no such run: {args.run_id}")
            return finish(EXIT_ERROR, "run_unavailable")
        if not args.force:
            print("delete removes ALL run state irrecoverably; re-run with --force")
            return finish(EXIT_ERROR, "force_required")
    deleted = False
    try:
        if args.command == "cancel":
            ok = engine.cancel(args.run_id)
            if not ok:
                print(f"no such run: {args.run_id}")
                return EXIT_ERROR
            try:
                stopped = store.load(args.run_id)
                if stopped.lifecycle == "cancelled" and stopped.outcome == "cancelled":
                    print("cancelled")
                    return EXIT_OK
                if store.cancel_requested(args.run_id):
                    print("cancellation requested; awaiting confirmed stop")
                    return EXIT_OK
            except (StateError, OSError):
                pass
            print("cancellation outcome unconfirmed; inspect job state")
            return EXIT_ERROR
        if args.command == "retry":
            try:
                before = store.load(args.run_id)
            except FileNotFoundError:
                print(f"cannot retry: {args.run_id}")
                return finish(EXIT_ERROR, "run_unavailable")
            ok = (engine.retry(args.run_id, reprepare=True) if args.reprepare
                  else engine.retry(args.run_id))
            if not ok:
                reason = (getattr(engine, "last_retry_reason", "") or
                          ("notification_pending" if before.notification_outbox else
                          "not_failed" if before.lifecycle != "failed" else
                          "reprepare_unavailable" if args.reprepare else "run_unavailable"))
                print(f"cannot retry: {args.run_id} ({reason})")
                return finish(EXIT_ERROR, reason)
            after = store.load(args.run_id)
            if after.lifecycle == "failed":
                print(f"retry failed: {after.outcome}")
                return finish(EXIT_ERROR, "retry_failed")
            print("retried")
            return finish(EXIT_OK, "retried")
        if args.command == "restart":
            summary = engine.restart(args.run_id, args.expected_revision,
                                   **({"workflow": args.workflow} if args.workflow else {}),
                                   **({"admit_only": True} if args.admit_only else {}))
            print(json.dumps(summary))
            picked = summary.get("picked")
            code = EXIT_OK if picked is not None else EXIT_ERROR
            return finish(code, "restarted" if code == EXIT_OK else "not_started",
                          picked if code == EXIT_OK else None,
                          code == EXIT_OK and summary.get("unproven_branch_retained") is True)
        # Validate all durable identity/evidence before touching owned resources.
        store.load(args.run_id)
        profiles = ProfileStore()
        if profiles.invalid_profiles():
            raise StateError("project identity is corrupt")
        matches = [item for item in profiles.list_profiles()
                   if profiles.config_path(item.name).resolve() == Path(args.config).resolve()]
        if len(matches) > 1:
            raise StateError("project identity is ambiguous")
        project = matches[0] if matches else None
        ledger = DeletionAudit(profiles.home)
        receipt = ledger.begin(
            project.name if project else "",
            project.project_id if project else None,
            args.run_id,
        )
        engine.delete(args.run_id, owned_resources=args.owned_resources)
        deleted = True
        ledger.confirm(receipt)
        print(f"deleted {args.run_id}")
        return EXIT_OK
    except LockHeldError as exc:
        print(f"error: {exc}")
        return finish(EXIT_ERROR, "lock_held")
    except DeletionAuditError as exc:
        if deleted:
            print(
                "error: job deleted but deletion audit confirmation is uncertain; inspect History"
            )
        else:
            print(f"error: {exc}")
        return EXIT_ERROR
    except (StateError, OSError) as exc:
        if args.command in {"delete", "restart"}:
            print(
                f"error: cleanup incomplete ({type(exc).__name__}); inspect retained "
                "job state and permissions before retrying"
            )
            return finish(EXIT_ERROR, "cleanup_failed")
        if args.command != "retry":
            raise
        print(f"retry state unavailable: {type(exc).__name__}")
        return finish(EXIT_ERROR, "state_unavailable")
    except ForgeError:
        if args.command in {"delete", "restart"}:
            print("error: repository access failed; check repository connection before retrying")
            return finish(EXIT_ERROR, "repository_unavailable")
        if args.command != "retry":
            raise
        return finish(EXIT_ERROR, "repository_unavailable")
    except (LocalExecutionError, IsolationError) as exc:
        if args.command not in {"delete", "restart"}:
            if args.command != "retry":
                raise
            return finish(EXIT_ERROR, "engine_fault")
        print(
            f"error: cleanup refused: {type(exc).__name__}; restore saved settings or use "
            "`adore delete <run-id> --force --owned-resources` for proven owned resources. "
            "Foreign resources and changed remote branches are retained; inspect Job details."
        )
        return finish(EXIT_ERROR, "cleanup_refused")
    except Exception:  # noqa: BLE001 - no untrusted exception text in web results
        if args.command in {"delete", "restart"}:
            print("error: restart could not be confirmed; refresh Jobs or Tickets to check "
                  "whether a new job was created" if args.command == "restart" else
                  "error: cleanup could not be confirmed; inspect retained job evidence")
            return finish(EXIT_ERROR, "engine_fault")
        if args.command != "retry":
            raise
        return finish(EXIT_ERROR, "engine_fault")


def _cmd_stats(args: argparse.Namespace) -> int:
    """
    Handle `adore stats [--since] [--by] [--html] [--rebuild]`.
    args: Parsed arguments.
    Returns: Process exit code.
    """
    config = _load(args)
    if config is None:
        return EXIT_ERROR
    store = _store(config)
    if args.rebuild:
        try:
            with _operator_lock(store):
                rebuilt = [metrics.summarize_run(store, run.run_id)
                           for run in store.list_runs()
                           if metrics.is_terminal(run.lifecycle)]
                for summary in rebuilt:
                    metrics.record_summary(config.metrics.db_path, summary,
                                           config.metrics.export_jsonl)
        except LockHeldError as exc:
            print(f"error: {exc}")
            return EXIT_ERROR
        except metrics.MetricsError as exc:
            print(f"error: metrics evidence corrupt: {exc}")
            return EXIT_ERROR
        print(f"rebuilt {len(rebuilt)} run summarie(s)")
    since = None
    if args.since:
        try:
            since = parse_duration(args.since)
        except ValueError:
            print(f'error: invalid --since window: {args.since!r} (use e.g. "30d")')
            return EXIT_ERROR
    summaries = metrics.load_summaries(config.metrics.db_path, since)
    if args.html:
        path = metrics.render_html(summaries, config.metrics.html_out)
        print(f"wrote {path} ({len(summaries)} run(s))")
        return EXIT_OK
    if not summaries:
        print("no recorded runs (try `adore stats --rebuild`)")
        return EXIT_OK
    groups = metrics.aggregate(summaries, args.by or "")
    header = (f"{'GROUP':<14} {'RUNS':>4} {'MERGED':>6} {'FAILED':>6} "
              f"{'AVG-SPAN':>9} {'LAUNCHES':>8} {'TOK-IN':>9} {'TOK-OUT':>8} "
              f"{'COST':>8}")
    print(header)
    for name, row in groups.items():
        print(f"{name:<14} {row['runs']:>4} {row['merged']:>6} "
              f"{row['failed']:>6} {row['avg_span_s']:>8}s {row['launches']:>8} "
              f"{row['tokens_in']:>9} {row['tokens_out']:>8} "
              f"{row['cost_usd']:>8}")
    return EXIT_OK


def _cmd_report(args: argparse.Namespace) -> int:
    """
    Handle `adore report <run-id>`: live summary from the journal.
    args: Parsed arguments.
    Returns: Process exit code.
    """
    config = _load(args)
    if config is None:
        return EXIT_ERROR
    store = _store(config)
    if not store.exists(args.run_id):
        print(f"no such run: {args.run_id}")
        return EXIT_ERROR
    try:
        summary = metrics.summarize_run(store, args.run_id)
    except metrics.MetricsError as exc:
        print(f"error: metrics evidence corrupt: {exc}")
        return EXIT_ERROR
    print(json.dumps(asdict(summary), indent=2, ensure_ascii=False))
    return EXIT_OK


def _cmd_export(args: argparse.Namespace) -> int:
    """
    Handle `adore export --csv`: CSV of all summaries to stdout.
    args: Parsed arguments.
    Returns: Process exit code.
    """
    config = _load(args)
    if config is None:
        return EXIT_ERROR
    summaries = metrics.load_summaries(config.metrics.db_path)
    print(metrics.export_csv(summaries), end="")
    return EXIT_OK


def _cmd_init(args: argparse.Namespace) -> int:
    """
    Handle `adore init [name] [--force] [--answers FILE]`.
    Runs the assisted-config wizard (interactive by default, or
                non-interactive from a TOML answers file) and saves a validated
                runtime-project profile under the ADORE config home.
    args: Parsed arguments.
    Returns: Process exit code.
    """
    store = ProfileStore()
    if args.answers:
        try:
            with open(args.answers, "rb") as handle:
                answers = tomllib.load(handle)
        except FileNotFoundError:
            print(f"error: --answers file not found: {args.answers}")
            return EXIT_ERROR
        except tomllib.TOMLDecodeError as exc:
            print(f"error: --answers file is not valid TOML: {exc}")
            return EXIT_ERROR
        asker: ConsoleAsker | ScriptedAsker = ScriptedAsker(answers, interactive=False)
    else:
        asker = ConsoleAsker()
    try:
        run_wizard(store, asker=asker, name=args.name, force=args.force)
    except WizardError as exc:
        print(f"init failed: {exc}")
        return EXIT_ERROR
    return EXIT_OK


def _cmd_profile(args: argparse.Namespace) -> int:
    """
    Handle `adore profile list|show|use|rename|delete|path`.
    args: Parsed arguments (args.profile_action + operands).
    Returns: Process exit code.
    """
    store = ProfileStore()
    action = args.profile_action
    if action == "list":
        return _profile_list(store)
    if action == "show":
        return _profile_show(store, args.name)
    if action == "use":
        try:
            store.set_active(args.name)
        except ProfileError as exc:
            print(f"error: {exc}")
            return EXIT_ERROR
        print(f"active profile: {args.name}")
        return EXIT_OK
    if action == "rename":
        try:
            store.rename(args.old, args.new)
        except ProfileError as exc:
            print(f"error: {exc}")
            return EXIT_ERROR
        print(f"renamed {args.old} -> {args.new}")
        return EXIT_OK
    if action == "delete":
        if not store.exists(args.name):
            print(f"no such profile: {args.name}")
            return EXIT_ERROR
        if not args.force:
            print("delete removes the profile and its state irrecoverably; "
                  "re-run with --force")
            return EXIT_ERROR
        if getattr(args, "remove_clone", False) and not getattr(args, "remove_resources", False):
            print("error: --remove-clone requires --remove-resources")
            return EXIT_ERROR
        if getattr(args, "remove_resources", False):
            return _delete_profile_with_resources(store, args)
        try:
            profile = store.load(args.name)
            state = StateStore(profile.store_root or store.default_store_root(args.name))
            with state.project_barrier():
                if any(run.lifecycle not in _DELETABLE_RUN_LIFECYCLES
                       for run in state.list_runs()):
                    raise LockHeldError("unfinished runs block profile deletion")
                store.delete(args.name)
        except (LockHeldError, StateError) as exc:
            print(f"error: {exc}")
            return EXIT_ERROR
        print(f"deleted profile {args.name}")
        return EXIT_OK
    # path
    name = args.name or store.get_active()
    if not name:
        print("no profile given and no active profile (`adore profile use <name>`)")
        return EXIT_ERROR
    if not store.exists(name):
        print(f"no such profile: {name}")
        return EXIT_ERROR
    print(store.config_path(name))
    return EXIT_OK


def _delete_profile_with_resources(store: ProfileStore, args: argparse.Namespace) -> int:
    """
    Remove a project's ADORE resources, then delete its profile.
    Human-owned worktrees/containers and a state folder outside the
                profile directory are kept and reported. Nothing is deleted when
                the configuration is invalid, the conductor lock is held, run
                state is corrupt or any run is unfinished. With --remove-clone
                the local clone is checked first (an unsafe clone deletes
                nothing), rechecked after the purge, and removed after the
                profile; a clone that became unsafe or cannot be removed is
                kept and reported.
    store: Profile store holding the profile.
    args: Parsed `profile delete` arguments.
    Returns: Process exit code.
    """
    engine_args = argparse.Namespace(**{**vars(args), "config": None, "profile": args.name})
    built = _engine(engine_args)
    if built is None:
        return EXIT_ERROR
    config, engine = built
    remove_clone = bool(getattr(args, "remove_clone", False))
    clone = None
    try:
        with engine.store.project_barrier():
            if engine.store.invalid_runs():
                print("error: corrupt run state; inspect it before deleting the project")
                return EXIT_ERROR
            unfinished = [run.run_id for run in engine.store.list_runs()
                          if run.lifecycle not in _DELETABLE_RUN_LIFECYCLES]
            if unfinished:
                print(f"error: unfinished runs block deletion: {', '.join(sorted(unfinished))}")
                return EXIT_ERROR
            if remove_clone:
                clone = project_clone_decision(store, args.name, config,
                                               engine.store.list_runs())
                if not clone.removable:
                    print(f"error: the local clone cannot be removed ({clone.reason}): "
                          f"{clone.path}")
                    return EXIT_ERROR
            report = engine.purge_resources()
            if clone is not None:
                # Reinspect without pruning unproven shared registrations.
                clone = clone_decision(store, args.name, config.worktree.repo_path,
                                       config.platform.repo)
            profile_dir = store.profile_dir(args.name).resolve()
            state_root = Path(engine.store.root).resolve()
            retained = None if state_root.is_relative_to(profile_dir) else str(state_root)
            try:
                store.delete(args.name)
            except OSError as exc:
                print(json.dumps({"deleted": None, **report, "state_retained": retained,
                                  "clone_removed": None, "clone_retained": None,
                                  "error": f"profile removal failed: {exc}"},
                                 indent=2, ensure_ascii=False))
                return EXIT_ERROR
            removed, kept = None, None
            if clone is not None and clone.removable:
                # force_rmtree tolerates errors; only a folder that is really gone counts.
                force_rmtree(clone.path)
                if Path(clone.path).exists():
                    kept = {"path": clone.path, "reason": "removal-failed"}
                else:
                    removed = clone.path
            elif clone is not None:
                kept = {"path": clone.path, "reason": clone.reason}
            print(json.dumps({"deleted": args.name, **report, "state_retained": retained,
                              "clone_removed": removed, "clone_retained": kept},
                             indent=2, ensure_ascii=False))
            return EXIT_OK
    except (LockHeldError, StateError, IsolationError) as exc:
        print(f"error: {exc}")
        return EXIT_ERROR


def _profile_metrics(profile) -> dict:
    """
    One profile's run statistics from its metrics DB.
    Honors a custom `[metrics] db_path`; falls back to
                `<store_root>/metrics.db`. A missing DB or an unreadable config
                yields zero-stats (never an error) so `list`/`show` stay robust.
    profile: The Profile.
    Returns: The stats mapping from `metrics.profile_stats`.
    """
    db_path = ""
    try:
        db_path = load_config(profile.config_path).metrics.db_path
    except (FileNotFoundError, tomllib.TOMLDecodeError, OSError, ValueError):
        db_path = ""
    if not db_path and profile.store_root:
        db_path = str(Path(profile.store_root) / "metrics.db")
    return metrics.profile_stats(db_path)


def _profile_list(store: ProfileStore) -> int:
    """
    Handle `adore profile list`: a table of profiles + run stats.
    store: The profile store.
    Returns: Process exit code.
    """
    profiles = store.list_profiles()
    invalid = store.invalid_profiles()
    if not profiles and not invalid:
        print("no profiles (create one with `adore init <name>`)")
        return EXIT_OK
    active = store.get_active()
    header = (f"{'':1} {'NAME':<18} {'PLATFORM':<8} {'REPO':<28} {'RUNTIME':<20} "
              f"{'RUNS':>4} {'MERGED':>6} {'LAST-USED':<10} USES")
    print(header)
    for profile in profiles:
        mark = "*" if profile.name == active else " "
        stats = _profile_metrics(profile)
        print(f"{mark} {profile.name:<18} {profile.platform:<8} {profile.repo[:28]:<28} "
              f"{profile.runtime[:20]:<20} {stats['runs']:>4} {stats['merged']:>6} "
              f"{(profile.last_used_at[:10] or '-'):<10} {profile.use_count}")
    for name in invalid:
        print(f"  {name:<18} {'?':<8} {'CORRUPT profile.json':<28}")
    return EXIT_OK


def _profile_show(store: ProfileStore, name: str) -> int:
    """
    Handle `adore profile show <name>`: metadata + config path.
    store: The profile store.
    name: Profile name.
    Returns: Process exit code.
    """
    try:
        profile = store.load(name)
    except ProfileError as exc:
        print(f"error: {exc}")
        return EXIT_ERROR
    active = store.get_active()
    print(json.dumps(asdict(profile), indent=2, ensure_ascii=False))
    print(f"active : {'yes' if active == name else 'no'}")
    print(f"config : {store.config_path(name)}")
    stats = _profile_metrics(profile)
    print("stats  :")
    print(f"  runs={stats['runs']} merged={stats['merged']} failed={stats['failed']} "
          f"success_rate={stats['success_rate']}% launches={stats['launches']}")
    print(f"  tokens_in={stats['tokens_in']} tokens_out={stats['tokens_out']} "
          f"cost_usd={stats['cost_usd']} avg_span_s={stats['avg_span_s']}")
    print(f"  last_run={stats['last_run'] or '-'}")
    return EXIT_OK


def _cmd_reset(args: argparse.Namespace) -> int:
    """
    Handle `adore reset <run-id> --to <stage> --force`.
    Destructive (re-runs completed work), so it requires --force
                per the design 8c guardrail. The run is left retry-able. It
                moves ADORE's own pointer only: AEGIS still owns the governed
                run's stage, and conduction re-reads the active task journal.
    args: Parsed arguments.
    Returns: Process exit code.
    """
    if not args.force:
        print("reset discards progress and re-runs completed work "
              "(executor cost, ticket churn); re-run with --force")
        return EXIT_ERROR
    built = _engine(args)
    if built is None:
        return EXIT_ERROR
    config, engine = built
    store = _store(config)
    try:
        with _operator_lock(store):
            if not engine.reset(args.run_id, args.to):
                print(f"cannot reset {args.run_id} to {args.to!r} "
                      "(unknown run or invalid stage)")
                return EXIT_ERROR
    except LockHeldError as exc:
        print(f"error: {exc}")
        return EXIT_ERROR
    print(f"{args.run_id}: stage set to {args.to}; run `adore retry "
          f"{args.run_id}` to continue from there")
    return EXIT_OK


def _cmd_cleanup(args: argparse.Namespace) -> int:
    """
    Handle `adore cleanup`: stale lock + this project's run resources.
    Works only on the selected project's runs. Active and failed
                runs stay for resume/retry, human-owned runs stay with their
                owner, and corrupt runs keep their resources and are reported,
                never deleted. Done, cancelled, stale and state-less runs of
                this project lose their containers, proxies, networks and
                worktrees.
    args: Parsed arguments.
    Returns: Process exit code.
    """
    built = _engine(args)
    if built is None:
        return EXIT_ERROR
    _, engine = built
    report = engine.cleanup()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if report["corrupt_runs"]:
        print("note: corrupt run state is never auto-deleted; inspect it, "
              "then use `adore delete <run-id> --force`")
    return EXIT_OK


def _cmd_diagnose(args: argparse.Namespace) -> int:
    """
    Handle `adore diagnose`: explain a failed run and save the answer with it.
    Reads the run without its lock and never builds the engine, so the run
                can be retried meanwhile. Works while [diagnosis] enabled is false.
                A worker that started it ends it as `cancelled` when it stops.
    args: Parsed arguments (run_id).
    Returns: 0 only when a completed diagnosis was printed.
    """
    from adore.web.processes import follow_owner

    config = _load(args)
    if config is None:
        return EXIT_ERROR
    issues = validate_config(config)
    if issues:
        print(f"error: {args.config} has {len(issues)} issue(s); "
              "run `adore config validate`")
        return EXIT_ERROR
    store = _store(config)
    stop = Event()
    follow_owner(stop)
    try:
        result = diagnose(config, store, args.run_id, run_command,
                          _env_file_for_config(args.config), cancelled=stop.is_set)
        path = store.diagnosis_path(args.run_id)
    except (DiagnosisError, StateError, PromptError, OSError) as exc:
        _print_text(f"error: {exc}")
        return EXIT_ERROR
    lines, completed = _diagnosis_lines(args.run_id, path, result)
    _print_text("\n".join(lines))
    return EXIT_OK if completed else EXIT_ERROR


def _diagnosis_lines(run_id: str, path: Path, result: DiagnosisResult) -> tuple[list[str], bool]:
    """
    Describe one diagnosis for the console.
    path: Where the record is saved.
    Returns: The lines, and whether the job still exists and has an answer.
    """
    record = result.record
    detail = f": {result.detail}" if result.detail else ""
    failed = f"error: diagnosis not available ({record['reason']}){detail}"
    if result.saved == "deleted":
        gone = f"error: job {run_id} no longer exists; nothing was saved"
        return [failed, gone] if record["answer"] is None else [gone], False
    where = f"saved: {path}" if result.saved == "saved" else (
        "not saved: the job already has a diagnosis of a newer failure")
    note = [] if result.current else [
        "note: the job changed meanwhile; this diagnosis belongs to an earlier failure"]
    if record["answer"] is None:
        return [failed, *note, where], False
    answer, usage = record["answer"], record["usage"]
    tokens_in = usage["input"] + usage["cache_read"] + usage["cache_write"]
    rows = [
        ("failure", f"{record['failure']['code']} at {record['failure']['at']}"),
        ("category", f"{answer['category']} (confidence {answer['confidence']})"),
        ("cause", answer["cause"]),
        *(("evidence", item) for item in answer["evidence"]),
        *(("next step", f"{step['action']} - {step['text']}") for step in answer["next_steps"]),
        ("model", f"{record['model']} ({tokens_in} tokens in, {usage['output']} out)"),
    ]
    # Continuation lines are indented, so the model's text cannot look like another row.
    return [f"Diagnosis of {run_id}",
            *(f"  {label:<10}: " + text.replace("\n", "\n" + " " * 14) for label, text in rows),
            *note, where], True


def _print_text(text: str) -> None:
    """Print text from a model or a job; characters the console lacks become `?`."""
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, "replace").decode(encoding))


def _main(argv: list[str] | None = None) -> int:
    """
    Program entry point for the `adore` command.
    argv: Optional argument vector (defaults to sys.argv).
    Returns: Process exit code (0 = success, 1 = error).
    """
    parser = _build_parser()
    args = parser.parse_args(argv)
    from adore.web.worker_context import current_context

    context = current_context()
    if context is not None:
        context.validate_command(args)
    if args.command == "pi":
        from adore.pi_installation import PiInstallationError, install_pi, verify_pi

        try:
            if args.action == "install":
                install_pi(progress=lambda message: print(message, flush=True))
            else:
                pi = verify_pi()
                print(f"Managed Pi {pi.prefix.name} verified at {pi.prefix}.")
        except (PiInstallationError, OSError) as exc:
            print(f"Managed Pi: {exc}", file=sys.stderr)
            return EXIT_ERROR
        return 0
    if args.command == "config":
        return _cmd_config(args)
    if args.command == "status":
        return _cmd_status(args)
    if args.command == "runs":
        return _cmd_runs(args)
    if args.command == "pause":
        return _cmd_pause(args, paused=True)
    if args.command == "resume":
        return _cmd_pause(args, paused=False)
    if args.command == "run":
        return _cmd_run(args)
    if args.command == "conduct":
        return _cmd_conduct(args)
    if args.command in ("cancel", "retry", "logs", "delete", "restart", "handoff"):
        return _cmd_run_op(args)
    if args.command == "diagnose":
        return _cmd_diagnose(args)
    if args.command == "stats":
        return _cmd_stats(args)
    if args.command == "report":
        return _cmd_report(args)
    if args.command == "export":
        return _cmd_export(args)
    if args.command == "reset":
        return _cmd_reset(args)
    if args.command == "cleanup":
        return _cmd_cleanup(args)
    if args.command == "init":
        return _cmd_init(args)
    if args.command == "profile":
        return _cmd_profile(args)
    parser.error(f"unknown command: {args.command}")
    return EXIT_ERROR  # pragma: no cover - parser.error exits


def main(argv: list[str] | None = None) -> int:
    """Dispatch standalone CLI or attach an explicit web-worker claim first."""
    from adore.web.ownership import WebStoreError
    from adore.web.worker_context import attached_context

    try:
        with attached_context():
            return _main(argv)
    except WebStoreError:
        print("error: worker ownership lost or request authority revoked", file=sys.stderr)
        return EXIT_ERROR
