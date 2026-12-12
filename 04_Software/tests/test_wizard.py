"""Tests for the `adore init` wizard - driven offline with a scripted asker"""

from __future__ import annotations

from collections.abc import Sequence
import json
from pathlib import Path
import re
import subprocess
import tomllib

from adore import wizard
from adore.config import load_config, validate_config
from adore.profiles import ProfileStore
from adore.util import CommandResult
from adore.wizard import (
    ConsoleAsker,
    FieldSpec,
    ScriptedAsker,
    WizardError,
    _validate_or_raise,
    ask,
    run_wizard,
)
import pytest

FIXED_NOW = "2026-07-05T00:00:00Z"


@pytest.fixture(autouse=True)
def isolated_branch_rule_process(monkeypatch):
    """
    Keep wizard assembly tests independent of host Python startup latency.
    Trusted fixture rules still match the actual generated branch; the
             real bounded process and corrupt-output contract are exercised by
             test_branch_naming.py, with the product's one-second limit intact.
    """
    def evaluate(argv, **kwargs):
        """Simulate only the known JSON-in/boolean-out regex boundary."""
        assert argv[1:4] == ["-I", "-S", "-c"]
        assert kwargs["timeout"] == 1 and kwargs["capture_output"]
        rule, name = json.loads(kwargs["input"])
        return subprocess.CompletedProcess(
            argv, 0, json.dumps(re.match(rule, name) is not None), "")
    monkeypatch.setattr("adore.config.subprocess.run", evaluate)


class FakeRunner:
    """Command runner double: present tools authenticate cleanly."""

    def __init__(self, present: dict[str, CommandResult]) -> None:
        self.present = present

    def __call__(self, argv: Sequence[str], *, cwd=None, timeout=None, env=None) -> CommandResult:
        key = " ".join(str(part) for part in argv)
        for prefix, result in self.present.items():
            if key.startswith(prefix):
                return result
        return CommandResult(argv=list(argv), exit_code=127, stderr="not found")


def _runner() -> FakeRunner:
    ok = CommandResult(exit_code=0, stdout="ok")
    return FakeRunner({
        "git --version": ok,
        "glab --version": ok,
        "glab auth status": ok,
        "docker --version": ok,
    })


def _store(tmp_path: Path) -> ProfileStore:
    return ProfileStore(tmp_path / "home", now=lambda: FIXED_NOW)


def _answers(clone: Path, **overrides: object) -> dict[str, object]:
    """
    A complete, valid happy-path answer set (fields with defaults
                are omitted so defaults are exercised).
    clone: An existing directory to use as the local clone path.
    overrides: Field overrides (e.g. a queue for a re-prompt test).
    Returns: The answers mapping.
    """
    answers: dict[str, object] = {
        "description": "test project",
        "kind": "gitlab",
        "repo": "grp/sub/proj",
        "repo_path": str(clone),
        "has_push_rule": "yes",
        "branch_rule": r"^(feature|bugfix|release|hotfix)/.*$",
        "branch_template": "feature/{slug}-{iid}",
        "runtime": "docker",
        "provider": "openai", "model": "gpt-6.1-terra",
        "auth_mode": "api-key",
        "reviewers": "reviewer.one, reviewer.two",
        "budgets_choice": "recommended",
        "polling_mode": "once",
        "state_location": "profile",
        "confirm": "yes",
    }
    answers.update(overrides)
    return answers


def _clone(tmp_path: Path) -> Path:
    clone = tmp_path / "clone"
    (clone / ".git").mkdir(parents=True)
    return clone


# PUBLIC API / TESTS - happy path


def test_wizard_writes_a_valid_minimal_profile(tmp_path: Path) -> None:
    """
    The golden test: a full scripted run writes a profile whose
             config.toml loads and passes validate_config, with the expected
             metadata and a profile-owned state root.
    """
    store = _store(tmp_path)
    asker = ScriptedAsker(_answers(_clone(tmp_path)))
    profile = run_wizard(store, asker=asker, out=lambda _line: None,
                         runner=_runner(), os_key="linux", name="sample")

    assert store.exists("sample")
    written = store.config_path("sample").read_text(encoding="utf-8")
    # The regeneration hint must be a command the CLI accepts.
    assert "`adore init sample --force`" in written and "--profile" not in written
    config = load_config(store.config_path("sample"))
    assert validate_config(config) == []                     # <-- the golden assertion
    assert config.platform.repo == "grp/sub/proj"
    assert config.container.runtime == "docker"
    assert config.worktree.branch_rule.startswith("^(feature")
    assert config.delivery.reviewers == ["reviewer.one", "reviewer.two"]
    assert config.delivery.approval_label == "agent-approved"
    assert config.recovery.max_stage_failures == 3
    assert config.recovery.retry_backoff_seconds == [5, 30, 120]
    assert config.budgets.max_iterations == 40
    assert config.budgets.max_files_touched == 500
    assert config.state.store_root.endswith("state")         # profile-owned (D2)
    assert profile.platform == "gitlab" and profile.repo == "grp/sub/proj"


def test_wizard_writes_pi_without_agent_choice_or_host_sign_in(tmp_path: Path) -> None:
    """The wizard asks for no agent, writes [executor] model and refuses host-auth."""
    store = _store(tmp_path)
    clone = _clone(tmp_path)
    asked: list[str] = []
    answers = _answers(clone)
    answers.pop("model")
    asker = ScriptedAsker(answers, interactive=False)
    original = asker.read

    def record(spec):
        asked.append(spec.key)
        return original(spec)

    asker.read = record
    run_wizard(store, asker=asker, out=lambda _line: None,
               runner=_runner(), os_key="linux", name="pi")
    assert "executor_cli" not in asked and "auth_mode" not in asked
    document = tomllib.loads(store.config_path("pi").read_text(encoding="utf-8"))
    assert document["executor"] == {
        "provider": "openai", "model": "gpt-6.2-sol", "thinking": "high", "env_keys": [],
    }
    asker = ScriptedAsker(_answers(
        clone, execution_backend="local", auth_mode="host-auth"
    ), interactive=False)
    with pytest.raises(WizardError, match="auth_mode"):
        run_wizard(store, asker=asker, out=lambda _line: None,
                   runner=_runner(), os_key="linux", name="pi-host-auth")
    assert not store.exists("pi-host-auth")


def test_wizard_azure_scope_answers_do_not_replace_the_host_os(tmp_path: Path) -> None:
    """The Azure scope questions leave the host OS recorded for the profile intact."""
    store = _store(tmp_path)
    asker = ScriptedAsker(_answers(
        _clone(tmp_path), kind="azure_devops", repo="payments-api",
        organization="https://dev.azure.com/contoso", project="Payments",
        area_path="Payments\\Backend",
        reviewers="11111111-2222-3333-4444-555555555555",
    ))
    printed: list[str] = []
    profile = run_wizard(store, asker=asker, out=printed.append,
                         runner=_runner(), os_key="linux", name="azure")

    assert profile.host_os == "linux"
    assert validate_config(load_config(store.config_path("azure"))) == []
    # The environment report runs before the Azure scope is known, so it does
    # not claim that the sign-in is missing.
    report = "\n".join(printed)
    assert "[--] az auth: not checked here" in report
    assert "[CHECK] az auth" not in report and "AZURE_DEVOPS_EXT_PAT" not in report


def test_wizard_podman_adds_userns_keepid(tmp_path: Path) -> None:
    """Choosing a podman runtime auto-adds run_args=["--userns=keep-id"]."""
    store = _store(tmp_path)
    asker = ScriptedAsker(_answers(_clone(tmp_path), runtime="podman"))
    run_wizard(store, asker=asker, out=lambda _l: None, runner=_runner(),
               os_key="linux", name="p")
    config = load_config(store.config_path("p"))
    assert config.container.run_args == ["--userns=keep-id"]
    assert validate_config(config) == []


def test_wizard_writes_custom_recovery_and_approval(tmp_path: Path) -> None:
    """Fail-loud thresholds and approval label are assisted settings."""
    store = _store(tmp_path)
    asker = ScriptedAsker(_answers(
        _clone(tmp_path),
        max_stage_failures="4",
        max_transient_retries="2",
        retry_backoff_seconds="1,10",
        approval_label="human-approved",
    ))
    run_wizard(store, asker=asker, out=lambda _l: None, runner=_runner(),
               os_key="linux", name="recovery")
    config = load_config(store.config_path("recovery"))
    assert config.recovery.max_stage_failures == 4
    assert config.recovery.max_transient_retries == 2
    assert config.recovery.retry_backoff_seconds == [1, 10]
    assert config.delivery.approval_label == "human-approved"


# PUBLIC API / TESTS - re-prompting on invalid input


def test_wizard_reprompts_on_invalid_repo_path(tmp_path: Path) -> None:
    """
    A non-existent clone path is rejected and re-prompted (the queue's
             second answer, a real dir, is accepted).
    """
    store = _store(tmp_path)
    clone = _clone(tmp_path)
    asker = ScriptedAsker(_answers(clone, repo_path=[str(tmp_path / "nope"), str(clone)]))
    run_wizard(store, asker=asker, out=lambda _l: None, runner=_runner(),
               os_key="linux", name="r")
    assert asker.reads.count("repo_path") == 2               # asked twice
    assert store.exists("r")


def test_wizard_reprompts_on_bad_regex_then_template_mismatch(tmp_path: Path) -> None:
    """
    An uncompilable push-rule regex re-prompts; then a branch template
             that the rule would reject re-prompts until it matches.
    """
    store = _store(tmp_path)
    clone = _clone(tmp_path)
    asker = ScriptedAsker(_answers(
        clone,
        branch_rule=["(unclosed", r"^feature/.*$"],          # bad regex, then good
        branch_template=["main/{iid}", "feature/{iid}"],     # rejected, then accepted
    ))
    run_wizard(store, asker=asker, out=lambda _l: None, runner=_runner(),
               os_key="linux", name="b")
    assert asker.reads.count("branch_rule") == 2
    assert asker.reads.count("branch_template") == 2
    config = load_config(store.config_path("b"))
    assert validate_config(config) == []
    assert config.worktree.branch_template == "feature/{iid}"


# PUBLIC API / TESTS - existing profile / abort / non-interactive


def test_wizard_refuses_existing_profile_without_force(tmp_path: Path) -> None:
    """An existing profile is not overwritten unless --force is given."""
    store = _store(tmp_path)
    store.create("taken")
    asker = ScriptedAsker(_answers(_clone(tmp_path)))
    with pytest.raises(WizardError):
        run_wizard(store, asker=asker, out=lambda _l: None, runner=_runner(),
                   os_key="linux", name="taken")


def test_wizard_abort_writes_nothing(tmp_path: Path) -> None:
    """Answering "no" to the final confirm aborts and saves no profile."""
    store = _store(tmp_path)
    asker = ScriptedAsker(_answers(_clone(tmp_path), confirm="no"))
    with pytest.raises(WizardError):
        run_wizard(store, asker=asker, out=lambda _l: None, runner=_runner(),
                   os_key="linux", name="x")
    assert not store.exists("x")


def test_wizard_non_interactive_is_reproducible_and_fails_fast(tmp_path: Path) -> None:
    """
    The non-interactive path is deterministic (same answers + fixed
             clock -> identical config.toml) and fails fast on a bad answer
             instead of looping.
    """
    store = _store(tmp_path)
    clone = _clone(tmp_path)
    first = ScriptedAsker(_answers(clone), interactive=False)
    run_wizard(store, asker=first, out=lambda _l: None, runner=_runner(),
               os_key="linux", name="det")
    bytes_1 = store.config_path("det").read_bytes()

    second = ScriptedAsker(_answers(clone), interactive=False)
    run_wizard(store, asker=second, out=lambda _l: None, runner=_runner(),
               os_key="linux", name="det", force=True)
    assert store.config_path("det").read_bytes() == bytes_1   # reproducible

    bad = ScriptedAsker(_answers(clone, runtime="apache"), interactive=False)
    with pytest.raises(WizardError):                          # no re-prompt loop
        run_wizard(store, asker=bad, out=lambda _l: None, runner=_runner(),
                   os_key="linux", name="bad", force=True)


# PUBLIC API / TESTS - conditional branches (host / budgets / agent)


def test_wizard_gitlab_uses_cli_host_guidance_without_dead_prompts(
    tmp_path: Path,
) -> None:
    """
    GitLab/GitHub routing stays with the CLI's active/default host;
             the wizard neither collects nor records ineffective host data.
    """
    store = _store(tmp_path)
    asker = ScriptedAsker(_answers(_clone(tmp_path)))
    output: list[str] = []
    profile = run_wizard(store, asker=asker, out=output.append, runner=_runner(),
                         os_key="linux", name="corp")
    assert profile.host == ""
    assert {"hosting", "host_url", "visibility"}.isdisjoint(asker.reads)
    assert any("active/default authenticated host" in line for line in output)
    assert any("adore profile path corp" in line for line in output)


def test_wizard_gitea_asks_login_instead_of_hosting(tmp_path: Path) -> None:
    """
    The gitea path keeps its tea login selector (tea binds host + token
             to a login) and writes it to [platform] login.
    """
    store = _store(tmp_path)
    asker = ScriptedAsker(_answers(_clone(tmp_path), kind="gitea",
                                   login="home", repo="owner/repo"))
    profile = run_wizard(store, asker=asker, out=lambda _l: None, runner=_runner(),
                         os_key="linux", name="gitea-proj")
    config = load_config(store.config_path("gitea-proj"))
    assert validate_config(config) == []
    assert config.platform.kind == "gitea"
    assert config.platform.login == "home"
    assert profile.platform == "gitea" and profile.host == ""
    assert asker.reads.count("login") == 1
    assert {"hosting", "host_url", "visibility"}.isdisjoint(asker.reads)


def test_wizard_custom_budgets_are_written(tmp_path: Path) -> None:
    """The custom-budgets branch asks the four values and writes them."""
    store = _store(tmp_path)
    asker = ScriptedAsker(_answers(
        _clone(tmp_path), budgets_choice="custom", max_iterations="9",
        max_wall_clock_seconds="1200", max_cost_usd="2.5", max_files_touched="15",
    ))
    run_wizard(store, asker=asker, out=lambda _l: None, runner=_runner(),
               os_key="linux", name="cb")
    config = load_config(store.config_path("cb"))
    assert config.budgets.max_iterations == 9
    assert config.budgets.max_wall_clock_seconds == 1200
    assert config.budgets.max_cost_usd == 2.5
    assert config.budgets.max_files_touched == 15
    assert validate_config(config) == []


def test_wizard_custom_agent_name_sets_slug(tmp_path: Path) -> None:
    """
    A non-default bot name is written and its slug is derived, so the
             branch template still validates against the push rule.
    """
    store = _store(tmp_path)
    asker = ScriptedAsker(_answers(_clone(tmp_path), agent_name="MyBot",
                                   branch_template="feature/{slug}-{iid}"))
    run_wizard(store, asker=asker, out=lambda _l: None, runner=_runner(),
               os_key="linux", name="ag")
    config = load_config(store.config_path("ag"))
    assert config.agent.name == "MyBot" and config.agent.slug == "mybot"
    assert validate_config(config) == []


def test_wizard_non_interactive_missing_required_fails(tmp_path: Path) -> None:
    """
    A required field absent from the answers (no default) fails fast in
             non-interactive mode instead of looping, and saves nothing.
    """
    store = _store(tmp_path)
    answers = _answers(_clone(tmp_path))
    del answers["repo"]                                       # required, no default
    asker = ScriptedAsker(answers, interactive=False)
    with pytest.raises(WizardError):
        run_wizard(store, asker=asker, out=lambda _l: None, runner=_runner(),
                   os_key="linux", name="mr")
    assert not store.exists("mr")


# PUBLIC API / TESTS - the interactive ConsoleAsker + ask() primitive


def test_console_asker_reads_value_and_empty_is_default() -> None:
    """
    ConsoleAsker returns the typed value; an empty line means the
             default is used by ask().
    """
    typed = ConsoleAsker(input_fn=lambda _p: " docker ", out=lambda _l: None)
    assert ask(FieldSpec("rt", "Runtime?", default="podman"),
               typed, lambda _l: None) == "docker"
    empty = ConsoleAsker(input_fn=lambda _p: "", out=lambda _l: None)
    assert ask(FieldSpec("rt", "Runtime?", default="podman"),
               empty, lambda _l: None) == "podman"


def test_console_asker_reprompts_on_invalid_choice() -> None:
    """
    ask() re-prompts an interactive asker until the choice is valid,
             printing the error each time.
    """
    replies = iter(["apache", "docker"])
    seen: list[str] = []
    asker = ConsoleAsker(input_fn=lambda _p: next(replies), out=seen.append)
    value = ask(FieldSpec("rt", "Runtime?", choices=("docker", "podman")),
                asker, seen.append)
    assert value == "docker"
    assert any("choose one of" in line for line in seen)


def test_console_asker_accepts_numbered_choice() -> None:
    """Numbered choices are resolved to the configured string value."""
    seen: list[str] = []
    asker = ConsoleAsker(input_fn=lambda _p: "2", out=seen.append)
    value = ask(FieldSpec("rt", "Runtime?", choices=("docker", "podman")),
                asker, seen.append)

    assert value == "podman"
    assert "    1. docker" in seen
    assert "    2. podman" in seen


# PUBLIC API / TESTS - the never-save-invalid safety net


def test_validate_or_raise_rejects_invalid_config(tmp_path: Path) -> None:
    """
    The write-then-validate guard raises on a config that would fail
             validation, so an invalid profile is never committed.
    """
    bad_doc = "[platform]\nkind = 'bitbucket'\n"              # invalid kind, no repo
    with pytest.raises(WizardError):
        _validate_or_raise(bad_doc, lambda _l: None)


def test_wizard_defaults_omit_the_workflow_section(tmp_path: Path) -> None:
    """
    Accepting every workflow-label default writes no [workflow] table
             at all: the emitted config stays minimal and the defaults live in
             one place (decision D4).
    """
    clone = _clone(tmp_path)
    store = ProfileStore(tmp_path / "home")
    run_wizard(store, asker=ScriptedAsker(_answers(clone)), out=lambda _: None,
               runner=_runner(), os_key="linux", name="p")
    text = store.config_path("p").read_text(encoding="utf-8")
    assert "[workflow]" not in text
    assert "[labels.lifecycle]" not in text


def test_wizard_writes_custom_workflow_labels(tmp_path: Path) -> None:
    """
    Custom ready / fix / change labels land in the config as
             the label map ADORE resolves the AEGIS run kind and profile from,
             and the result validates.
    """
    clone = _clone(tmp_path)
    store = ProfileStore(tmp_path / "home")
    answers = _answers(clone, ready_label="ai-ready", fix_label="defect",
                       change_label="tweak")
    run_wizard(store, asker=ScriptedAsker(answers), out=lambda _: None,
               runner=_runner(), os_key="linux", name="p")
    text = store.config_path("p").read_text(encoding="utf-8")
    assert "ready = 'ai-ready'" in text
    assert "'defect' = 'fix'" in text and "'tweak' = 'change'" in text

    config = load_config(store.config_path("p"))
    assert validate_config(config) == []
    assert config.labels.lifecycle.ready == "ai-ready"
    assert config.workflow.kind_labels == {"defect": "fix", "tweak": "change"}


def test_wizard_reports_a_missing_aegis_payload(tmp_path: Path) -> None:
    """Missing AEGIS is direct-workflow information, not a setup defect."""
    clone = _clone(tmp_path)
    store = ProfileStore(tmp_path / "home")
    lines: list[str] = []
    base_runner = _runner()

    def probe(argv, **kwargs):
        """Missing payloads cannot trigger even a failed AEGIS command."""
        assert ".agentic/aegis.py" not in argv
        return base_runner(argv, **kwargs)

    run_wizard(store, asker=ScriptedAsker(_answers(clone)), out=lines.append,
               runner=probe, os_key="linux", name="p")
    printed = "\n".join(lines)
    assert "  [INFO] No AEGIS found: tickets run in the direct workflow" in lines
    assert "[CHECK] AEGIS payload" not in printed and "JSON schema 1" not in printed
    assert store.config_path("p").is_file()  # never blocks
    assert validate_config(load_config(store.config_path("p"))) == []


@pytest.mark.parametrize("interpreter", ["python", "python3"])
@pytest.mark.parametrize("available", [True, False])
def test_wizard_probes_with_effective_interpreter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, interpreter: str, available: bool,
) -> None:
    """Real candidate validation supplies probe Python; failures never gate saving."""
    clone = _clone(tmp_path)
    wrapper = clone / ".agentic" / "aegis.py"
    wrapper.parent.mkdir()
    wrapper.write_text("# fake companion\n", encoding="utf-8")
    if interpreter != "python":
        original = wizard._assemble_sections

        def assemble(**kwargs):
            """Arrange an existing config key, without adding a wizard answer."""
            sections = original(**kwargs)
            for header, values in sections:
                if header == "workflow":
                    values["aegis_python"] = interpreter
                    break
            else:
                sections.append(("workflow", {"aegis_python": interpreter}))
            return sections

        monkeypatch.setattr(wizard, "_assemble_sections", assemble)

    calls: list[list[str]] = []
    base_runner = _runner()

    def probe(argv, **kwargs):
        """Fake external probes, preserving argv and candidate-read ordering."""
        if len(argv) > 1 and argv[1] == ".agentic/aegis.py":
            assert kwargs["cwd"] == str(clone)
            assert "confirm" in asker.reads
            calls.append(list(argv))
            if not available:
                return CommandResult(exit_code=127, stderr="not found")
            if argv[-1] == "--version":
                return CommandResult(exit_code=0, stdout="aegis 0.16.2")
            return CommandResult(exit_code=0, stdout=json.dumps({
                "schema": 1, "command": "status", "tasks": [], "unreadable": [],
            }))
        return base_runner(argv, **kwargs)

    store = _store(tmp_path)
    asker = ScriptedAsker(_answers(clone))
    lines: list[str] = []
    run_wizard(store, asker=asker, out=lines.append, runner=probe, os_key="linux", name="p")
    config = load_config(store.config_path("p"))
    assert validate_config(config) == []
    assert config.workflow.aegis_python == interpreter
    expected = [[interpreter, ".agentic/aegis.py", "--version"]]
    if available:
        expected.append([interpreter, ".agentic/aegis.py", "status", "--all", "--json"])
        assert "  [OK] AEGIS payload (schema 1)" in lines
    else:
        assert "  [CHECK] AEGIS payload" in lines
        printed = "\n".join(lines)
        assert f"{interpreter} is not available to run the AEGIS companion CLI" in printed
        assert "JSON schema 1" in printed
    assert calls == expected


def test_wizard_reports_unsupported_present_payload_without_direct_fallback(tmp_path: Path) -> None:
    """A broken installed contract is CHECK, not absence or a profile-save block."""
    clone = _clone(tmp_path)
    wrapper = clone / ".agentic" / "aegis.py"
    wrapper.parent.mkdir()
    wrapper.write_text("# fake companion\n", encoding="utf-8")
    base_runner = _runner()
    calls = []

    def probe(argv, **kwargs):
        """An unsupported version must stop probing before status."""
        if ".agentic/aegis.py" in argv:
            calls.append(list(argv))
            return CommandResult(stdout="aegis 1.0.0")
        return base_runner(argv, **kwargs)

    store = _store(tmp_path)
    lines = []
    run_wizard(store, asker=ScriptedAsker(_answers(clone)), out=lines.append,
               runner=probe, os_key="linux", name="unsupported")
    assert calls == [["python", ".agentic/aegis.py", "--version"]]
    assert "  [CHECK] AEGIS payload" in lines
    assert any("aegis 1.0.0" in line for line in lines)
    assert not any("No AEGIS found" in line for line in lines)
    assert validate_config(load_config(store.config_path("unsupported"))) == []


def test_wizard_reprompts_on_malformed_branch_template(tmp_path: Path) -> None:
    """A template with an unclosed brace asks again instead of ending in a traceback."""
    store = _store(tmp_path)
    clone = _clone(tmp_path)
    asker = ScriptedAsker(_answers(
        clone, branch_template=["{iid}-{slug", "feature/{iid}"],
    ))
    run_wizard(store, asker=asker, out=lambda _l: None, runner=_runner(),
               os_key="linux", name="b")
    assert asker.reads.count("branch_template") == 2
    assert load_config(store.config_path("b")).worktree.branch_template == "feature/{iid}"


def test_toml_string_keeps_a_multi_line_answer_valid() -> None:
    """Line breaks and control characters are escaped, so the written file still parses."""
    for value in ("plain", "it's", "two" + chr(10) + "lines", "tab" + chr(9) + 'and "quote"'):
        assert tomllib.loads("key = " + wizard._toml_string(value))["key"] == value


def test_wizard_refuses_a_profile_name_that_is_a_path(tmp_path: Path) -> None:
    """A name given on the command line cannot place the profile outside its folder."""
    store = _store(tmp_path)
    asker = ScriptedAsker(_answers(_clone(tmp_path)))
    with pytest.raises(WizardError, match="plain name"):
        run_wizard(store, asker=asker, out=lambda _l: None, runner=_runner(),
                   os_key="linux", name="../../outside")
    assert not (tmp_path / "outside").exists()
