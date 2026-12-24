"""Tests for typed config loading, derived names, and validation."""

from __future__ import annotations

from pathlib import Path

from adore.config import Config, egress_policy, load_config, validate_config, verifier_model
from adore.pi_providers import secret_names
import pytest

MINIMAL_VALID = """
[platform]
kind = "gitlab"
repo = "group/project"

[worktree]
repo_path = "../runtime-project"

[executor]
provider = "openai"
model = "gpt-5.4-fast"

[delivery]
reviewers = ["dan.pasare"]
"""


def _write_config(tmp_path: Path, text: str) -> Path:
    """
    Write a config.toml into the test dir.
    tmp_path: pytest tmp dir.
    text: TOML content.
    Returns: The config file path.
    """
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    return path


# PUBLIC API / TESTS


def test_pickup_and_review_defaults_and_explicit_overrides(tmp_path: Path) -> None:
    """Shared defaults apply only when the operator omits the values."""
    config = load_config(_write_config(tmp_path, MINIMAL_VALID))
    assert config.readiness.require_acceptance_criteria is False
    assert config.readiness.require_priority_label is True
    assert config.review.max_review_rounds == 5
    assert validate_config(config) == []
    explicit = MINIMAL_VALID + (
        "\n[readiness]\nrequire_acceptance_criteria = true\n"
        "\n[review]\nmax_review_rounds = 2\n"
    )
    override = load_config(_write_config(tmp_path, explicit))
    assert override.readiness.require_acceptance_criteria is True
    assert override.review.max_review_rounds == 2
    assert validate_config(override) == []
    invalid = load_config(_write_config(
        tmp_path, explicit.replace("max_review_rounds = 2", "max_review_rounds = 0")
    ))
    assert any("max_review_rounds" in issue for issue in validate_config(invalid))
    sample = load_config(Path(__file__).parents[1] / "config.example.toml")
    assert sample.readiness.require_acceptance_criteria is False
    assert sample.review.max_review_rounds == 5


def test_minimal_config_is_valid_with_defaults(tmp_path: Path) -> None:
    """A minimal file loads, defaults apply, and validation passes."""
    config = load_config(_write_config(tmp_path, MINIMAL_VALID))
    assert validate_config(config) == []
    assert config.agent.name == "ADORE"
    assert config.polling.poll_interval_seconds == 60
    assert config.labels.lifecycle.ready == "agent-ready"
    assert config.labels.selection.priority_order() == ["P1", "P2", "P3"]
    assert config.budgets.max_cost_usd == 0.0
    assert config.budgets.max_files_touched == 500


@pytest.mark.parametrize("value, valid", [
    (True, True), (False, True), ("false", False), (0, False),
])
def test_publication_approval_policy_boolean_boundary(tmp_path, value, valid):
    """Approval is required by default and invalid policy fails validation."""
    config = load_config(_write_config(tmp_path, MINIMAL_VALID))
    assert config.delivery.require_human_approval is True
    config.delivery.require_human_approval = value
    assert any("require_human_approval" in issue for issue in validate_config(config)) is not valid


@pytest.mark.parametrize("reviewers", ["alice", [1], ["--repo"], ["two names"]])
def test_reviewer_config_requires_account_list(tmp_path, reviewers):
    """Human-authored reviewer configuration fails closed before forge invocation."""
    config = load_config(_write_config(tmp_path, MINIMAL_VALID))
    config.delivery.reviewers = reviewers
    assert any("reviewers" in issue for issue in validate_config(config))


def test_pi_is_the_only_executor_and_needs_only_a_provider_and_model(tmp_path: Path) -> None:
    """[executor] provider and model are valid; the Pi launch template is the default."""
    config = load_config(_write_config(tmp_path, MINIMAL_VALID))
    assert validate_config(config) == []
    assert (config.executor.provider, config.executor.model) == ("openai", "gpt-5.4-fast")
    assert config.executor.env_keys == []


def test_derived_names_follow_the_slug(tmp_path: Path) -> None:
    """
    slug, store_root, questions file, and metrics paths derive from
             the agent name when unset.
    """
    config = load_config(_write_config(tmp_path, '[agent]\nname = "Robo"\n' + MINIMAL_VALID))
    assert config.agent.slug == "robo"
    assert config.agent.email == "robo-bot@local"
    assert config.state.store_root == ".robo"
    assert config.executor.questions_file == "ROBO_QUESTIONS.md"
    assert config.metrics.db_path == ".robo/metrics.db"


def test_explicit_values_are_never_overridden(tmp_path: Path) -> None:
    """Explicit store_root/questions_file win over derivation."""
    text = (
        MINIMAL_VALID.replace("[executor]\n", '[executor]\nquestions_file = "ASK.md"\n')
        + '\n[state]\nstore_root = ".custom"\n'
    )
    config = load_config(_write_config(tmp_path, text))
    assert config.state.store_root == ".custom"
    assert config.executor.questions_file == "ASK.md"


def test_validation_reports_bad_enums_and_missing_repo(tmp_path: Path) -> None:
    """Bad enum values and a missing repo each yield one issue."""
    text = """
[platform]
kind = "bitbucket"

[state]
channel = "smoke-signals"

[executor]
model = "m"

[delivery]
reviewers = ["r"]
"""
    issues = validate_config(load_config(_write_config(tmp_path, text)))
    assert any("[platform] kind" in issue for issue in issues)
    assert any("[platform] repo" in issue for issue in issues)
    assert any("[state] unknown key 'channel': remove it from config.toml" in issue
               for issue in issues)
    assert any("[worktree] repo_path" in issue for issue in issues)


def test_platform_gitea_repo_shape_and_login_rules(tmp_path: Path) -> None:
    """
    kind "gitea" is valid with an OWNER/REPO slug and an optional tea
             login; a nested repo path fails closed (Gitea has no subgroups),
             and a login on glab/gh platforms is rejected (their auth binds to
             the host, so a silently ignored login would mislead).
    """
    good = MINIMAL_VALID.replace(
        'kind = "gitlab"\nrepo = "group/project"',
        'kind = "gitea"\nrepo = "owner/repo"\nlogin = "home"',
    )
    config = load_config(_write_config(tmp_path, good))
    assert validate_config(config) == []
    assert config.platform.login == "home"

    nested = MINIMAL_VALID.replace(
        'kind = "gitlab"\nrepo = "group/project"',
        'kind = "gitea"\nrepo = "owner/group/repo"',
    )
    issues = validate_config(load_config(_write_config(tmp_path, nested)))
    assert any("OWNER/REPO" in issue for issue in issues)

    login_on_gitlab = MINIMAL_VALID.replace(
        'kind = "gitlab"\nrepo = "group/project"',
        'kind = "gitlab"\nrepo = "group/project"\nlogin = "home"',
    )
    issues = validate_config(load_config(_write_config(tmp_path, login_on_gitlab)))
    assert any("login is only supported for gitea" in issue for issue in issues)


def test_validation_requires_a_model_and_rejects_unknown_executor_keys(tmp_path: Path) -> None:
    """A missing model and an unknown executor key are reported without guessing defaults."""
    text = """
[platform]
repo = "g/p"

[executor]
unexpected_option = "invalid"

[delivery]
reviewers = ["r"]
"""
    issues = validate_config(load_config(_write_config(tmp_path, text)))
    assert "[executor] model is required" in issues
    assert any("unknown key" in issue and "unexpected_option" in issue for issue in issues)


def test_validation_catches_bad_durations(tmp_path: Path) -> None:
    """Unparseable durations are rejected."""
    text = MINIMAL_VALID + """
[clarification]
answer_timeout = "three days"

[delivery.extra]
"""
    issues = validate_config(load_config(_write_config(tmp_path, text)))
    assert any("answer_timeout" in issue for issue in issues)


@pytest.mark.parametrize("draft", ["true", "false"])
def test_delivery_draft_accepts_both_booleans(tmp_path: Path, draft: str) -> None:
    """Both requested review states are valid human configuration."""
    text = MINIMAL_VALID.replace(
        'reviewers = ["dan.pasare"]', f'reviewers = ["dan.pasare"]\ndraft = {draft}'
    )
    config = load_config(_write_config(tmp_path, text))
    assert validate_config(config) == []
    assert config.delivery.draft is (draft == "true")


@pytest.mark.parametrize("draft", ['"false"', '"true"', "0", "1", "[]"])
def test_delivery_draft_rejects_non_booleans(tmp_path: Path, draft: str) -> None:
    """Truthy values cannot bypass the review-state boolean contract."""
    text = MINIMAL_VALID.replace(
        'reviewers = ["dan.pasare"]', f'reviewers = ["dan.pasare"]\ndraft = {draft}'
    )
    assert any("draft" in issue for issue in validate_config(
        load_config(_write_config(tmp_path, text))
    ))


def test_per_gate_timeout_defaults_and_is_validated(tmp_path: Path) -> None:
    """
    per_gate_timeout_seconds defaults to 3000 and is an independent
             positive knob from max_wall_clock_seconds (the whole-run ceiling).
    """
    config = load_config(_write_config(tmp_path, MINIMAL_VALID))
    assert config.budgets.per_gate_timeout_seconds == 3000
    assert config.budgets.max_wall_clock_seconds == 28800
    bad = MINIMAL_VALID + "\n[budgets]\nper_gate_timeout_seconds = 0\n"
    issues = validate_config(load_config(_write_config(tmp_path, bad)))
    assert any("per_gate_timeout_seconds" in issue for issue in issues)


def test_file_budget_rejects_zero(tmp_path: Path) -> None:
    """
    Human-configured file budgets fail closed at zero; the positive
             default is covered by the minimal-config happy path.
    """
    bad = MINIMAL_VALID + "\n[budgets]\nmax_files_touched = 0\n"
    issues = validate_config(load_config(_write_config(tmp_path, bad)))
    assert any("max_files_touched" in issue for issue in issues)


def test_validation_accepts_positive_answer_timeout(
        tmp_path: Path) -> None:
    """Positive answer deadlines are accepted; zero and malformed durations are refused."""
    text = MINIMAL_VALID + '\n[clarification]\nanswer_timeout = "12h"\n'
    assert validate_config(load_config(_write_config(tmp_path, text))) == []
    for timeout in ('0s', 'invalid'):
        bad = text.replace('answer_timeout = "12h"', f'answer_timeout = "{timeout}"')
        assert any('answer_timeout' in issue for issue in validate_config(
            load_config(_write_config(tmp_path, bad))))


def test_validation_flags_unknown_sections(tmp_path: Path) -> None:
    """A typo'd section name is reported instead of silently ignored."""
    issues = validate_config(load_config(_write_config(tmp_path, MINIMAL_VALID + "\n[polling2]\n")))
    assert any("unknown section: [polling2]" in issue for issue in issues)


def test_defaults_without_file_sections() -> None:
    """A bare Config carries the documented defaults."""
    config = Config()
    assert config.container.image == "adore-executor-base:1.0.0"
    assert config.container.egress.allowlist == []
    assert config.executor.internet is False
    assert config.executor.web.search == "exa"
    assert config.container.required_tool_checks == []
    assert config.clarification.max_rounds == 10


def test_validation_rejects_bad_polling_and_slug(tmp_path: Path) -> None:
    """
    Invalid slug, non-positive interval, and malformed quiet_hours
             windows are each reported.
    """
    text = MINIMAL_VALID + """
[agent]
slug = "Bad Slug"

[polling]
poll_interval_seconds = 0
quiet_hours = ["late night"]
"""
    issues = validate_config(load_config(_write_config(tmp_path, text)))
    assert any("[agent] slug" in issue for issue in issues)
    assert any("poll_interval_seconds" in issue for issue in issues)
    assert any("quiet_hours" in issue for issue in issues)


def test_validation_checks_container_run_args(tmp_path: Path) -> None:
    """
    run_args entries must be single option tokens; a bare word or a
             token with spaces (would corrupt the run argv) is reported,
             while a valid option like --userns=keep-id passes.
    """
    text = MINIMAL_VALID + """
[container]
run_args = ["--userns=keep-id", "rm", "--memory 2g"]
"""
    issues = validate_config(load_config(_write_config(tmp_path, text)))
    run_args_issues = [issue for issue in issues if "run_args" in issue]
    assert len(run_args_issues) == 2  # "rm" and "--memory 2g"; keep-id is fine
    assert any("'rm'" in issue for issue in run_args_issues)


def test_container_selinux_relabel_accepts_shared_and_defaults_off(
    tmp_path: Path,
) -> None:
    """
    selinux_relabel defaults to off and accepts "shared", the mode an
             SELinux-enforcing host needs so container_t can read the bind
             mounts.
    """
    default = load_config(_write_config(tmp_path, MINIMAL_VALID))
    assert default.container.selinux_relabel == "off"
    assert not validate_config(default)
    text = MINIMAL_VALID + """
[container]
selinux_relabel = "shared"
"""
    config = load_config(_write_config(tmp_path, text))
    assert config.container.selinux_relabel == "shared"
    assert not validate_config(config)


def test_container_selinux_relabel_rejects_the_private_label(
    tmp_path: Path,
) -> None:
    """
    The private SELinux `Z` label is refused, and the message says
             why: it labels content per container, so the repository clone
             every run shares would be locked to whichever container mounted
             it first.
    """
    text = MINIMAL_VALID + """
[container]
selinux_relabel = "Z"
"""
    issues = validate_config(load_config(_write_config(tmp_path, text)))
    relabel_issues = [issue for issue in issues if "selinux_relabel" in issue]
    assert len(relabel_issues) == 1
    assert "shared" in relabel_issues[0]
    assert "clone" in relabel_issues[0]


def test_container_runtime_env_defaults_and_validation(tmp_path: Path) -> None:
    """
    [container] runtime_env is a non-secret customization surface:
             uv copy-link mode defaults on, while managed git env cannot be
             overridden by human config.
    """
    base = """
[platform]
kind = "gitlab"
repo = "group/project"

[worktree]
repo_path = "../runtime-project"

[executor]
provider = "openai"
model = "gpt-5.4-fast"

[delivery]
reviewers = ["dan.pasare"]
"""
    config = load_config(_write_config(tmp_path, base))
    assert config.container.runtime_env["UV_LINK_MODE"] == "copy"
    assert validate_config(config) == []

    overridden = base + """
[container.runtime_env]
GIT_DIR = "/tmp/nope"
"""
    issues = validate_config(load_config(_write_config(tmp_path, overridden)))
    assert any("runtime_env.GIT_DIR is managed by ADORE" in issue for issue in issues)


def test_container_required_tool_checks_validation(tmp_path: Path) -> None:
    """
    required_tool_checks accepts shell-free command strings and
             rejects malformed or shell-controlled entries.
    """
    valid = MINIMAL_VALID + """
[container]
required_tool_checks = ["make --version", "terraform --version"]
"""
    config = load_config(_write_config(tmp_path, valid))
    assert config.container.required_tool_checks == [
        "make --version",
        "terraform --version",
    ]
    assert validate_config(config) == []

    invalid = MINIMAL_VALID + """
[container]
required_tool_checks = ["", "--version", "make --version && rm -rf /", "unterminated 'quote"]
"""
    issues = validate_config(load_config(_write_config(tmp_path, invalid)))
    assert sum("required_tool_checks" in issue for issue in issues) == 4
    assert any("must not be empty" in issue for issue in issues)
    assert any("must start with a tool name" in issue for issue in issues)
    assert any("shell control" in issue for issue in issues)
    assert any("not parseable" in issue for issue in issues)


def _with_executor(text: str) -> str:
    """
    MINIMAL_VALID with extra lines in its [executor] table.
    text: TOML lines for [executor] (a following table may come after them).
    Returns: The configuration text.
    """
    return MINIMAL_VALID.replace('model = "gpt-5.4-fast"\n', 'model = "gpt-5.4-fast"\n' + text)


def _with_provider(provider: str, model: str, extra: str = "") -> str:
    """
    MINIMAL_VALID with another provider and model.
    provider: `[executor] provider`.
    model: `[executor] model`.
    extra: TOML appended after the [executor] table.
    Returns: The configuration text.
    """
    return MINIMAL_VALID.replace(
        'provider = "openai"\nmodel = "gpt-5.4-fast"\n',
        f'provider = "{provider}"\nmodel = "{model}"\n{extra}')


def test_internet_defaults_off_with_exa_search(tmp_path: Path) -> None:
    """
    Without the keys internet access is off and search is Exa;
             every search choice loads unchanged with internet on.
    """
    defaulted = load_config(_write_config(tmp_path, MINIMAL_VALID))
    assert defaulted.executor.internet is False
    assert defaulted.executor.web.search == "exa"
    assert validate_config(defaulted) == []
    for search in ("exa", "brave", "tavily", "none"):
        config = load_config(_write_config(tmp_path, _with_executor(
            f'internet = true\n\n[executor.web]\nsearch = "{search}"\n')))
        assert config.executor.internet is True
        assert config.executor.web.search == search
        assert validate_config(config) == []


def test_internet_and_search_values_are_validated(tmp_path: Path) -> None:
    """A non-boolean switch and an unknown search provider are refused by name."""
    config = load_config(_write_config(tmp_path, _with_executor(
        'internet = "yes"\n\n[executor.web]\nsearch = "google"\nextra = 1\n')))
    issues = validate_config(config)
    assert any(issue.startswith("[executor] internet must be true or false") for issue in issues)
    assert any(issue.startswith("[executor.web] search must be") for issue in issues)
    assert any("[executor.web] unknown key 'extra'" in issue for issue in issues)


def test_container_egress_rejects_bad_allowlist_entries(tmp_path: Path) -> None:
    """
    The extra allowlist fails closed on unsafe host patterns; an
             empty one is the default.
    """
    invalid = load_config(_write_config(tmp_path, MINIMAL_VALID + """
[container.egress]
allowlist = ["https://api.openai.com", "gitlab.example.com/path", "bad host", "ok.com;rm"]
"""))
    issues = validate_config(invalid)
    assert sum("allowlist entries" in issue for issue in issues) == 4


def test_egress_policy_off_admits_only_the_provider_hosts(tmp_path: Path) -> None:
    """
    Internet off derives allowlist-proxy egress with the provider's
             hosts plus the configured extra hosts; on derives open egress.
    """
    off = load_config(_write_config(tmp_path, MINIMAL_VALID + """
[container.egress]
allowlist = ["pypi.org"]
"""))
    policy = egress_policy(off)
    assert policy.mode == "allowlist-proxy"
    assert policy.allowlist == ["api.openai.com", "pypi.org"]
    assert policy.proxy_image == off.container.egress.proxy_image
    assert policy.no_proxy == off.container.egress.no_proxy

    anthropic = load_config(_write_config(
        tmp_path, _with_provider("anthropic", "claude-sonnet-4-5")))
    assert egress_policy(anthropic).allowlist == ["api.anthropic.com"]
    chatgpt = load_config(_write_config(tmp_path, _with_provider("chatgpt", "gpt-5.6-luna")))
    assert egress_policy(chatgpt).allowlist == ["chatgpt.com"]
    custom = load_config(_write_config(tmp_path, _with_provider(
        "custom", "qwen3-coder",
        '\n[executor.endpoint]\nbase_url = "http://192.168.1.20:1234/v1"\n')))
    assert egress_policy(custom).allowlist == ["192.168.1.20"]

    on = load_config(_write_config(tmp_path, _with_executor("internet = true\n")))
    opened = egress_policy(on)
    assert opened.mode == "open"
    assert opened.allowlist == []


def test_search_key_reaches_only_an_internet_on_run(tmp_path: Path) -> None:
    """
    BRAVE_API_KEY / TAVILY_API_KEY are launch secrets only with
             internet on and that search provider.
    """
    def names(text: str) -> list[str]:
        return secret_names(load_config(_write_config(tmp_path, _with_executor(text))).executor)

    assert "BRAVE_API_KEY" in names('internet = true\n\n[executor.web]\nsearch = "brave"\n')
    assert "TAVILY_API_KEY" in names('internet = true\n\n[executor.web]\nsearch = "tavily"\n')
    off = names('internet = false\n\n[executor.web]\nsearch = "brave"\n')
    exa = names("internet = true\n")
    for listed in (off, exa):
        assert "BRAVE_API_KEY" not in listed and "TAVILY_API_KEY" not in listed
    assert "OPENAI_API_KEY" in exa
    brave = load_config(_write_config(tmp_path, _with_executor(
        'internet = true\n\n[executor.web]\nsearch = "brave"\n'))).executor
    # Pi installed on the server loads no web tools, so it never gets the key.
    assert "BRAVE_API_KEY" in secret_names(brave, "local")
    assert "BRAVE_API_KEY" in secret_names(brave, "container")


def test_container_egress_proxy_env_is_managed(tmp_path: Path) -> None:
    """Humans cannot override ADORE-managed proxy env through runtime_env."""
    text = MINIMAL_VALID + """
[container.runtime_env]
HTTPS_PROXY = "http://example.invalid:3128"
"""
    issues = validate_config(load_config(_write_config(tmp_path, text)))
    assert any("runtime_env.HTTPS_PROXY is managed by ADORE" in issue for issue in issues)


def test_workflow_defaults_are_valid_and_documented(tmp_path: Path) -> None:
    """
    An absent [workflow] section is valid and yields the documented
             defaults: feature runs and the bug/fix/change label map.
    """
    config = load_config(_write_config(tmp_path, MINIMAL_VALID))
    assert validate_config(config) == []
    assert config.workflow.default_kind == "feature"
    assert config.workflow.mode == "auto"
    assert config.workflow.kind_labels == {"bug": "fix", "fix": "fix",
                                           "change": "change"}
    assert config.workflow.aegis_python == "python"
    assert config.workflow.stage_timeout_overrides == {}
    assert config.recovery.max_stage_failures == 3
    assert config.recovery.max_transient_retries == 3
    assert config.recovery.retry_backoff_seconds == [5, 30, 120]


def test_workflow_rejects_kinds_aegis_does_not_conduct(tmp_path: Path) -> None:
    """
    Only feature/fix/change may be started by ADORE. An unknown kind
             and the interactive "adoption" kind are both rejected, in
             default_kind and in the label map.
    """
    issues = validate_config(load_config(_write_config(tmp_path, MINIMAL_VALID + """
[workflow]
mode = "aegis"
default_kind = "refactor"
kind_labels = { bug = "fix", legacy = "adoption", odd = "nonsense", dead = "bug" }
""")))
    assert any("mode must be auto or direct" in issue for issue in issues)
    assert any("default_kind must be one of" in issue for issue in issues)
    assert any("kind_labels.legacy must name an AEGIS run kind" in issue
               for issue in issues)
    assert any("kind_labels.odd must name an AEGIS run kind" in issue
               for issue in issues)
    assert any("kind_labels.dead must name an AEGIS run kind" in issue
               for issue in issues)

    adoption = validate_config(load_config(_write_config(tmp_path, MINIMAL_VALID + """
[workflow]
default_kind = "adoption"
""")))
    assert any("default_kind must be one of" in issue for issue in adoption)


def test_stage_timeout_overrides_must_name_stages_and_positive_seconds(
    tmp_path: Path,
) -> None:
    """
    An override key that is not an AEGIS stage, or a non-positive
             value, is rejected rather than silently ignored.
    """
    issues = validate_config(load_config(_write_config(tmp_path, MINIMAL_VALID + """
[workflow.stage_timeout_overrides]
build = 5400
publication = 900
validate = 0
design = "long"
""")))
    assert any("stage_timeout_overrides.publication is not an AEGIS stage" in i
               for i in issues)
    assert any("stage_timeout_overrides.validate must be an integer" in i
               for i in issues)
    assert any("stage_timeout_overrides.design must be an integer" in i
               for i in issues)
    assert not any("stage_timeout_overrides.build" in i for i in issues)


def test_stage_timeout_overrides_accept_current_stages_and_reject_unknown(
    tmp_path: Path,
) -> None:
    """
    Timeout overrides accept the current five-stage domain.
    Unknown stage names are rejected before execution.
    """
    accepted = validate_config(load_config(_write_config(tmp_path, MINIMAL_VALID + """
[workflow.stage_timeout_overrides]
frame = 600
specify = 600
design = 600
build = 5400
validate = 3600
""")))
    assert not any("stage_timeout_overrides" in i for i in accepted)
    refused = validate_config(load_config(_write_config(tmp_path, MINIMAL_VALID + """
[workflow.stage_timeout_overrides]
unsupported_stage = 900
""")))
    message = next(i for i in refused if "stage_timeout_overrides.unsupported_stage" in i)
    assert "is not an AEGIS stage (frame, specify, design, build, validate)" in message


def test_recovery_and_approval_settings_fail_closed(tmp_path: Path) -> None:
    """Retry limits, backoff and approval identity are validated."""
    text = MINIMAL_VALID.replace(
        'reviewers = ["dan.pasare"]',
        'reviewers = ["dan.pasare"]\napproval_label = "agent-ready"',
    ) + """
[recovery]
max_stage_failures = 0
max_transient_retries = 0
retry_backoff_seconds = []
"""
    issues = validate_config(load_config(_write_config(tmp_path, text)))
    assert any("max_stage_failures must be an integer in 1..10" in item for item in issues)
    assert any("max_transient_retries must be an integer in 1..10" in item for item in issues)
    assert any("retry_backoff_seconds has invalid collection" in item for item in issues)
    assert any("approval_label must be distinct" in item for item in issues)


@pytest.mark.parametrize("section", ["polling", "labels", "container", "budgets"])
def test_section_that_is_not_a_table_is_reported(tmp_path: Path, section: str) -> None:
    """A single value in place of a section is an issue, not a silent set of defaults."""
    text = f"{section} = 5\n" + MINIMAL_VALID
    issues = validate_config(load_config(_write_config(tmp_path, text)))
    assert issues == [f"[{section}] must be a table of settings, not a single value"]


def test_value_of_the_wrong_type_is_an_issue_not_a_crash(tmp_path: Path) -> None:
    """Validation answers with an issue naming the cause, never with a traceback."""
    text = MINIMAL_VALID + '[polling]\npoll_interval_seconds = "60"\n'
    issues = validate_config(load_config(_write_config(tmp_path, text)))
    assert len(issues) == 1 and "poll_interval_seconds must be an integer" in issues[0]


def test_executor_cannot_receive_forge_credentials(tmp_path: Path) -> None:
    """Executor env allowlists reject host forge credential names."""
    text = MINIMAL_VALID.replace(
        "[executor]\n",
        '[executor]\nenv_keys = ["OPENAI_API_KEY", "GITHUB_TOKEN", "GITLAB_TOKEN"]\n')
    issues = validate_config(load_config(_write_config(tmp_path, text)))
    assert any("must not expose forge credentials" in item for item in issues)


@pytest.mark.parametrize("name", [
    "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GITLAB_ACCESS_TOKEN", "OAUTH_TOKEN",
    "gh_token",
])
def test_executor_cannot_receive_any_forge_cli_credential(tmp_path: Path, name: str) -> None:
    """Every variable a forge CLI reads a credential from is refused, in any case."""
    text = MINIMAL_VALID.replace("[executor]\n", f'[executor]\nenv_keys = ["{name}"]\n')
    issues = validate_config(load_config(_write_config(tmp_path, text)))
    assert any("must not expose forge credentials" in item and name in item for item in issues)


@pytest.mark.parametrize("cap", ["0", "0.0", "6.5", "-1", "nan", "inf", "true", '\"free\"'])
def test_cost_cap_zero_is_explicit_opt_out_and_invalid_inputs_fail_closed(tmp_path, cap):
    """Only finite nonnegative numeric cost caps pass configuration validation."""
    text = MINIMAL_VALID + "\n[budgets]\nmax_cost_usd = " + cap + "\n"
    cfg = load_config(_write_config(tmp_path, text))
    issues = validate_config(cfg)
    if cap in ("0", "0.0", "6.5"):
        assert issues == []
    else:
        assert any("max_cost_usd" in issue for issue in issues)


def test_validation_rejects_empty_and_repeated_role_labels(tmp_path: Path) -> None:
    """An empty lifecycle label or one label in two roles is reported, not accepted."""
    text = MINIMAL_VALID + """
[labels.lifecycle]
ready = ""
working = "agent-hold"
"""
    issues = validate_config(load_config(_write_config(tmp_path, text)))
    assert any("[labels.lifecycle] ready must be a non-empty label" in issue for issue in issues)
    assert any("must be distinct from each other" in issue for issue in issues)
    assert validate_config(load_config(_write_config(tmp_path, MINIMAL_VALID))) == []


def test_validation_checks_quiet_hours_are_real_times(tmp_path: Path) -> None:
    """A window names clock times; 24:00 stays valid as the end of the day."""
    def issues(window: str) -> list[str]:
        text = MINIMAL_VALID + f'[polling]{chr(10)}quiet_hours = ["{window}"]{chr(10)}'
        return [issue for issue in validate_config(load_config(_write_config(tmp_path, text)))
                if "quiet_hours" in issue]

    assert issues("99:99-99:99") and issues("22:60-06:00")
    assert issues("22:00-06:00") == [] and issues("22:00-24:00") == []


@pytest.mark.parametrize("provider,seconds,accepted", [
    ("openai", 59, False), ("openai", 60, True),
    ("openai", 14400, True), ("openai", 14401, False),
    ("chatgpt", 60, True), ("chatgpt", 3000, True), ("chatgpt", 3001, False),
    ("openai", True, False), ("openai", 60.5, False),
])
def test_attempt_and_stage_override_share_provider_bounds(tmp_path, provider, seconds, accepted):
    """Common and stage-specific limits accept exactly the same provider domain."""
    text = MINIMAL_VALID.replace('provider = "openai"', f'provider = "{provider}"')
    for section, key in (("budgets", "per_gate_timeout_seconds"),
                         ("workflow.stage_timeout_overrides", "build")):
        literal = str(seconds).lower()
        config = load_config(_write_config(tmp_path, text + f"\n[{section}]\n{key} = {literal}\n"))
        issues = validate_config(config)
        relevant = [item for item in issues if key in item]
        assert (not relevant) is accepted, issues


@pytest.mark.parametrize("key,value", [
    ("max_iterations", 1001), ("max_files_touched", 100001),
    ("max_wall_clock_seconds", 604801), ("max_cost_usd", 1000001),
    ("max_cost_usd", 10 ** 400),
])
def test_budget_maxima_apply_to_file_configuration(tmp_path, key, value):
    """CLI/file input cannot bypass enrollment and Settings maxima."""
    text = MINIMAL_VALID + f"\n[budgets]\n{key} = {value}\n"
    assert any(key in item for item in validate_config(load_config(_write_config(tmp_path, text))))


def _diagnosis_issues(tmp_path: Path, settings: str, *, executor: str = "",
                      section: str = "diagnosis") -> list[str]:
    """
    Validate a [diagnosis] table in an otherwise valid project.
    settings: TOML body of the table.
    executor: Replacement for the project's provider and model lines.
    section: Name of the table.
    Returns: All reported issues.
    """
    text = MINIMAL_VALID
    if executor:
        text = text.replace('provider = "openai"\nmodel = "gpt-5.4-fast"', executor)
    return validate_config(load_config(_write_config(
        tmp_path, text + f"\n[{section}]\n{settings}\n")))


def test_diagnosis_is_off_by_default_and_uses_the_project_model(tmp_path: Path) -> None:
    """Without the section nothing runs by itself; empty values mean the project's own."""
    config = load_config(_write_config(tmp_path, MINIMAL_VALID))
    assert validate_config(config) == []
    assert config.to_dict()["diagnosis"] == {
        "enabled": False, "model": "", "thinking": "", "timeout_seconds": 180}


@pytest.mark.parametrize("settings", [
    "enabled = true", "enabled = false", "timeout_seconds = 30", "timeout_seconds = 1800",
    'model = "gpt-5.4"', 'model = "gpt-5.4"\nthinking = "low"', 'model = "not-in-the-catalog"',
])
def test_diagnosis_accepts_valid_values(tmp_path: Path, settings: str) -> None:
    """Both booleans, the exact limits and a model with a supported level pass."""
    assert _diagnosis_issues(tmp_path, settings) == []
    if "enabled" not in settings:
        assert _diagnosis_issues(tmp_path, "enabled = true\n" + settings) == []


@pytest.mark.parametrize(("settings", "named"), [
    ('enabled = "true"', "[diagnosis] enabled"), ("enabled = 1", "[diagnosis] enabled"),
    ("timeout_seconds = 29", "[diagnosis] timeout_seconds"),
    ("timeout_seconds = 1801", "[diagnosis] timeout_seconds"),
    ("timeout_seconds = 60.5", "[diagnosis] timeout_seconds"),
    ("timeout_seconds = true", "[diagnosis] timeout_seconds"),
    ('timeout_seconds = "180"', "[diagnosis] timeout_seconds"),
    ('model = "two words"', "[diagnosis] model"), ("model = 5", "[diagnosis] model"),
    ('model = "--tools"', "[diagnosis] model"),
    ("thinking = 5", "[diagnosis] thinking"), ("thinking = []", "[diagnosis] thinking"),
    ('model = "gpt-5.4"\nthinking = "extreme"', "[diagnosis] thinking"),
    ('enabled = true\nmodel = "gpt-4.1"\nthinking = "high"', "[diagnosis] thinking"),
    ('enabled = true\nmodel = "not-in-the-catalog"\nthinking = "low"', "[diagnosis] thinking"),
    ('provider = "openai"', "[diagnosis] unknown key 'provider'"),
])
def test_diagnosis_refuses_a_wrong_type_range_or_level(
        tmp_path: Path, settings: str, named: str) -> None:
    """Every refused value is one issue that names its setting, never a crash."""
    issues = _diagnosis_issues(tmp_path, settings)
    assert len(issues) == 1 and issues[0].startswith(named), issues


def test_diagnosis_reports_an_inherited_level_its_model_lacks(tmp_path: Path) -> None:
    """The project's level is not changed silently for another model; the fix is named."""
    executor = 'provider = "openai"\nmodel = "gpt-5.4"\nthinking = "high"'
    issues = _diagnosis_issues(tmp_path, 'enabled = true\nmodel = "gpt-4.1"', executor=executor)
    assert len(issues) == 1 and issues[0].startswith("[diagnosis] thinking"), issues
    assert "high" in issues[0] and "off" in issues[0]
    assert _diagnosis_issues(
        tmp_path, 'enabled = true\nmodel = "gpt-4.1"\nthinking = "off"', executor=executor) == []
    # A project problem is reported once, for the project.
    broken = _diagnosis_issues(tmp_path, "enabled = true",
                               executor=executor.replace("high", "extreme"))
    assert len(broken) == 1 and broken[0].startswith("[executor] thinking"), broken


def test_a_hidden_diagnosis_level_does_not_block_the_project_model(tmp_path: Path) -> None:
    """With the switch off Settings does not show the level, so its fit is not checked there."""
    executor = 'provider = "openai"\nmodel = "gpt-4.1"'
    settings = 'enabled = {}\nthinking = "high"'
    assert _diagnosis_issues(tmp_path, settings.format("false"), executor=executor) == []
    issues = _diagnosis_issues(tmp_path, settings.format("true"), executor=executor)
    assert len(issues) == 1 and issues[0].startswith("[diagnosis] thinking 'high'"), issues


def test_verification_is_off_by_default_with_one_correction_round(tmp_path: Path) -> None:
    """Without the section no candidate is verified; empty values mean the project's own."""
    config = load_config(_write_config(tmp_path, MINIMAL_VALID))
    assert config.to_dict()["verifier"] == {
        "enabled": False, "model": "", "thinking": "", "max_rounds": 1, "timeout_seconds": 900}
    assert verifier_model(config) == (config.executor.model, config.executor.thinking)
    config.verifier.model = "review-model"
    assert verifier_model(config) == ("review-model", config.executor.thinking)


@pytest.mark.parametrize(("settings", "named"), [
    ("enabled = true\nmax_rounds = 0\ntimeout_seconds = 60", ""),
    ("enabled = true\nmax_rounds = 3\ntimeout_seconds = 3000", ""),
    ('enabled = true\nmodel = "gpt-5.4"\nthinking = "low"', ""),
    ('model = "gpt-4.1"\nthinking = "high"', ""),
    ('enabled = "true"', "enabled"), ("max_rounds = -1", "max_rounds"),
    ("max_rounds = 4", "max_rounds"), ("max_rounds = true", "max_rounds"),
    ("max_rounds = 1.0", "max_rounds"), ("timeout_seconds = 59", "timeout_seconds"),
    ("timeout_seconds = 3001", "timeout_seconds"), ('model = "--tools"', "model"),
    ('thinking = "extreme"', "thinking"),
    ('enabled = true\nmodel = "gpt-4.1"\nthinking = "high"', "thinking"),
    ('provider = "openai"', "unknown key 'provider'"),
])
def test_verifier_settings_have_closed_values(tmp_path: Path, settings: str, named: str) -> None:
    """A refused value is one issue that names its key; a hidden level is not checked."""
    issues = _diagnosis_issues(tmp_path, settings, section="verifier")
    assert len(issues) == bool(named), issues
    assert all(issue.startswith(f"[verifier] {named}") for issue in issues), issues


def test_diagnosis_section_must_be_a_table(tmp_path: Path) -> None:
    """A single value in place of the section is refused like in other sections."""
    issues = validate_config(load_config(_write_config(tmp_path, "diagnosis = 5\n"
                                                       + MINIMAL_VALID)))
    assert issues == ["[diagnosis] must be a table of settings, not a single value"]
