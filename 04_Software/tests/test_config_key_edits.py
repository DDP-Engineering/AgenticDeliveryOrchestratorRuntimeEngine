"""One scalar edit changes exactly the requested key, or is refused."""

from pathlib import Path
import tomllib

from adore.cli import EXIT_OK, _set_toml_scalar, main
from adore.config import load_config
from adore.profiles import ProfileStore
from adore.web.app import create_app
import pytest

from tests.configuration_client import TestClient

EXAMPLE = Path(__file__).resolve().parents[1] / "config.example.toml"


def _expect_only(before: str, after: str, table: tuple[str, ...], key: str, value) -> None:
    """The parsed result equals the original with exactly one value set."""
    expected = tomllib.loads(before)
    node = expected
    for part in table:
        node = node.setdefault(part, {})
    node[key] = value
    assert tomllib.loads(after) == expected


@pytest.mark.parametrize("header", [
    "[budgets]  # tuned by hand", "[ budgets ]", "[budgets]\t", "  [budgets]",
])
def test_a_spaced_or_commented_header_is_the_same_table(header):
    """Whitespace and a comment after a header do not create a second table."""
    before = f"{header}\nmax_iterations = 3\n"
    after = _set_toml_scalar(before, "budgets.max_iterations", "5")
    _expect_only(before, after, ("budgets",), "max_iterations", 5)
    assert after.count("budgets") == 1
    assert after.splitlines()[0] == header


@pytest.mark.parametrize("spelling", ['"max_iterations"', "'max_iterations'", "max_iterations"])
def test_a_quoted_key_is_replaced_in_place(spelling):
    """A bare, basic-quoted or literal-quoted key is the same key."""
    before = f"[budgets]\n{spelling} = 3  # keep\nother = 1\n"
    after = _set_toml_scalar(before, "budgets.max_iterations", "5")
    _expect_only(before, after, ("budgets",), "max_iterations", 5)
    assert after.splitlines()[1] == "max_iterations = 5  # keep"


def test_a_commented_next_header_ends_the_table():
    """A key is never matched inside the following table, whatever its header text."""
    before = "[review]\nmax_review_rounds = 5\n\n[metrics]  # stats\nenabled = true\n"
    after = _set_toml_scalar(before, "review.enabled", "false")
    _expect_only(before, after, ("review",), "enabled", False)


def test_an_array_of_tables_header_ends_the_table():
    """`[[...]]` starts another table too."""
    before = "[budgets]\nmax_iterations = 3\n\n[[budgets.extra]]  # one\nlimit = 1\n"
    after = _set_toml_scalar(before, "budgets.limit", "9")
    _expect_only(before, after, ("budgets",), "limit", 9)


def test_a_nested_table_key_is_inserted_in_its_own_table():
    """`labels.lifecycle.ready` belongs to `[labels.lifecycle]`, not `[labels]`."""
    before = '[labels]  # all labels\n\n[labels.lifecycle]  # managed\nready = "a"\n'
    after = _set_toml_scalar(before, "labels.lifecycle.ready", "b")
    _expect_only(before, after, ("labels", "lifecycle"), "ready", "b")


@pytest.mark.parametrize("before", [
    "budgets.max_iterations = 3\n",
    "budgets = { max_iterations = 3 }\n",
    "[budgets]\nmax_iterations.x = 3\n",
    '[labels]\nlifecycle.ready = "a"\n',
])
def test_an_unsupported_spelling_is_refused_not_duplicated(before):
    """Dotted keys and inline tables are refused instead of producing a second key."""
    key = "labels.lifecycle.ready" if "labels" in before else "budgets.max_iterations"
    with pytest.raises(ValueError):
        _set_toml_scalar(before, key, "5")


def test_cli_config_set_edits_a_commented_table(tmp_path):
    """`adore config set` keeps a hand-annotated config editable and valid."""
    path = tmp_path / "config.toml"
    text = EXAMPLE.read_text(encoding="utf-8")
    text = text.replace("[budgets]\n", "[budgets]  # tuned\n")
    text = text.replace("[metrics]\n", "[metrics]  # stats\n")
    path.write_bytes(text.encode("utf-8"))
    assert main(["-c", str(path), "config", "set", "budgets.max_iterations", "12"]) == EXIT_OK
    assert main(["-c", str(path), "config", "set", "review.max_review_rounds", "2"]) == EXIT_OK
    config = load_config(path)
    assert config.budgets.max_iterations == 12
    assert config.review.max_review_rounds == 2
    assert config.metrics.enabled is True


def _client_and_config(tmp_path):
    profiles = ProfileStore(tmp_path / "home")
    profiles.create("alpha")
    path = profiles.config_path("alpha")
    path.write_bytes(EXAMPLE.read_bytes())
    return TestClient(create_app(profiles.home)), path


@pytest.mark.parametrize(("key", "value"), [
    ("labels.lifecycle.ready", "https://user:pw@example.com/x"),
    ("labels.lifecycle.ready", "https://example.com/x?token=abc"),
    ("metrics.capture_tokens", "7"),
])
def test_a_direct_edit_applies_the_staged_value_checks(tmp_path, key, value):
    """The direct route refuses a secret or wrongly typed value like the staged route."""
    client, path = _client_and_config(tmp_path)
    original = path.read_bytes()
    with client:
        csrf = client.post("/api/v1/session", json={
            "username": "admin", "password": "admin"}).json()["csrf"]
        revision = client.get("/api/v1/projects/alpha/config").json()["revision"]
        response = client.put("/api/v1/projects/alpha/config", json={
            "key": key, "value": value, "revision": revision,
        }, headers={"X-CSRF-Token": csrf})
        assert response.status_code == 400, response.text
        assert response.json()["detail"]["code"] == "invalid_config"
    assert path.read_bytes() == original


def test_a_direct_edit_still_applies_a_valid_value(tmp_path):
    """The shared checks accept what the staged route accepts."""
    client, path = _client_and_config(tmp_path)
    with client:
        csrf = client.post("/api/v1/session", json={
            "username": "admin", "password": "admin"}).json()["csrf"]
        revision = client.get("/api/v1/projects/alpha/config").json()["revision"]
        response = client.put("/api/v1/projects/alpha/config", json={
            "key": "labels.lifecycle.ready", "value": "agent-go", "revision": revision,
        }, headers={"X-CSRF-Token": csrf})
        assert response.status_code == 200, response.text
    assert load_config(path).labels.lifecycle.ready == "agent-go"
