"""Tests for environment detection + prerequisite guidance - offline, with"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from adore import doctor
from adore.util import CommandResult
import pytest


class FakeRunner:
    """
    Command runner double keyed by argv prefix; unknown -> 127.
    Maps `" ".join(argv)` by longest-prefix to a canned result, so a
             probe for an unlisted tool looks "not found" (exit 127), exactly
             like run_command on a missing binary.
    """

    def __init__(self, responses: dict[str, CommandResult]) -> None:
        self.responses = responses
        self.calls: list[list[str]] = []

    def __call__(self, argv: Sequence[str], *, cwd=None, timeout=None, env=None) -> CommandResult:
        parts = [str(part) for part in argv]
        self.calls.append(parts)
        key = " ".join(parts)
        best = ""
        for prefix in self.responses:
            if key.startswith(prefix) and len(prefix) > len(best):
                best = prefix
        if best:
            return self.responses[best]
        return CommandResult(argv=parts, exit_code=127, stderr="not found")


def _ok(stdout: str = "") -> CommandResult:
    return CommandResult(exit_code=0, stdout=stdout)


def _fail(stderr: str = "", exit_code: int = 1) -> CommandResult:
    return CommandResult(exit_code=exit_code, stderr=stderr)


# PUBLIC API / TESTS - os key mapping


def test_os_key_mapping() -> None:
    """platform.system() values normalize to ADORE OS keys."""
    assert doctor._os_key("Windows") == "windows"
    assert doctor._os_key("Linux") == "linux"
    assert doctor._os_key("Darwin") == "macos"
    assert doctor._os_key("FreeBSD") == "other"


# PUBLIC API / TESTS - tool probes


def test_detect_git_present_and_absent() -> None:
    """A clean `git --version` -> present with version; exit 127 -> absent."""
    present = doctor.detect_git(FakeRunner({"git --version": _ok("git version 2.43.0")}))
    assert present.present and present.version == "git version 2.43.0"
    absent = doctor.detect_git(FakeRunner({}))          # nothing registered -> 127
    assert not absent.present and "not found" in absent.detail


def test_detect_platform_cli_maps_kind_and_rejects_unknown() -> None:
    """
    gitlab -> glab, github -> gh, gitea -> tea; an unknown kind
             fails closed.
    """
    runner = FakeRunner({
        "glab --version": _ok("glab 1.105.0"),
        "gh --version": _ok("gh version 2.96.0"),
        "tea --version": _ok("Version: 0.15.0"),
    })
    assert doctor.detect_platform_cli("gitlab", runner).name == "glab"
    assert doctor.detect_platform_cli("github", runner).present
    assert doctor.detect_platform_cli("gitea", runner).name == "tea"
    with pytest.raises(ValueError):
        doctor.detect_platform_cli("bitbucket", runner)


def test_auth_status_authenticated_unauth_and_missing() -> None:
    """
    auth status distinguishes authenticated (exit 0), present-but-not
             (non-zero), and CLI-missing (exit 127).
    """
    good = doctor.auth_status("gitlab", FakeRunner({"glab auth status": _ok("Logged in")}))
    assert good.present and good.authenticated
    bad = doctor.auth_status("gitlab", FakeRunner({"glab auth status": _fail("not logged in")}))
    assert bad.present and not bad.authenticated
    missing = doctor.auth_status("github", FakeRunner({}))
    assert not missing.present and not missing.authenticated


def test_auth_status_gitea_probes_verified_account_api() -> None:
    """Gitea authentication requires a successful account API, not CLI exit alone."""
    runner = FakeRunner({
        "tea api -i --method GET user": CommandResult(
            stdout='{"login":"dpasare"}', stderr="HTTP/1.1 200 OK"),
        # what the WRONG probe would see: tea exits 0 with a help-topic error
        "tea auth status": _ok("No help topic for 'auth'"),
    })
    good = doctor.auth_status("gitea", runner)
    assert good.cli == "tea"
    assert good.present and good.authenticated
    assert runner.calls == [["tea", "api", "-i", "--method", "GET", "user"]]
    bad = doctor.auth_status("gitea", FakeRunner({
        "tea api -i --method GET user": _fail("Error: no login")}))
    assert bad.present and not bad.authenticated
    missing = doctor.auth_status("gitea", FakeRunner({}))
    assert not missing.present and not missing.authenticated


@pytest.mark.parametrize("result", [
    CommandResult(stdout='{"login":"alice"}', stderr="HTTP/1.1 401 Unauthorized"),
    CommandResult(stdout='{"login":"alice","login":"bob"}', stderr="HTTP/1.1 200 OK"),
    CommandResult(stdout='{"login":"alice","bad":NaN}', stderr="HTTP/1.1 200 OK"),
    CommandResult(stdout="PRIVATE-OUTPUT", stderr="HTTP/1.1 200 OK"),
    CommandResult(stdout='{"login":"bad identity"}', stderr="HTTP/1.1 200 OK"),
    CommandResult(stdout='{"login":"alice"}'),
    CommandResult(stdout=" " * 1000001, stderr="HTTP/1.1 200 OK"),
    CommandResult(stdout='{"login":"alice"}', stderr="HTTP/1.1 200 OK", timed_out=True),
])
def test_auth_status_gitea_rejects_unverified_identity(result) -> None:
    """Malformed identities, missing HTTP proof and timeout never authenticate."""
    status = doctor.auth_status("gitea", FakeRunner({"tea api": result}))
    assert status.present and not status.authenticated
    assert "Connect repository" in status.detail
    assert "PRIVATE" not in status.detail


def test_auth_status_gitea_respects_caller_credential_authority() -> None:
    """A caller-owned credential scope disables external-login discovery."""
    runner = FakeRunner({"tea api": _fail("Error: no available login")})
    assert not doctor.auth_status("gitea", runner, external_auth=False).authenticated
    assert len(runner.calls) == 1


def test_detect_runtimes_windows_lists_wsl_distros() -> None:
    """
    On Windows docker/podman are probed and WSL distros parsed (null
             bytes / blank lines from the UTF-16 quirk are stripped).
    """
    runner = FakeRunner({
        "docker --version": _ok("Docker version 27.0.0"),
        # podman intentionally absent (-> 127)
        "wsl -l -q": _ok("Ubuntu-24.04\x00\n\nUbuntu-22.04\n"),
    })
    det = doctor.detect_runtimes(runner, os_key="windows")
    assert det.docker.present and not det.podman.present
    assert det.wsl_distros == ["Ubuntu-24.04", "Ubuntu-22.04"]


def test_detect_runtimes_linux_skips_wsl() -> None:
    """On Linux WSL is never probed (distros always empty)."""
    runner = FakeRunner({
        "podman --version": _ok("podman version 4.9.3"),
        "wsl -l -q": _ok("SHOULD-NOT-BE-USED"),
    })
    det = doctor.detect_runtimes(runner, os_key="linux")
    assert det.podman.present and det.wsl_distros == []
    assert ["wsl", "-l", "-q"] not in runner.calls   # never called on Linux


def test_detect_executor_reports_missing_node_without_global_pi(tmp_path, monkeypatch) -> None:
    """Doctor gives an actionable result before running any command."""
    monkeypatch.setenv("ADORE_NODE", str(tmp_path / "missing"))
    runner = FakeRunner({})
    status = doctor.detect_executor(runner=runner)
    assert status.name == "pi" and not status.present
    assert "Node" in status.detail and not runner.calls


def test_detect_push_access_reports_a_reachable_remote(tmp_path: Path) -> None:
    """
    `git ls-remote` proves the HOST credentials ADORE pushes with,
             which the platform-CLI auth probe does not cover. It runs in the
             target clone so the remote resolves.
    """
    runner = FakeRunner({"git ls-remote": _ok("abc123\trefs/heads/main")})
    status = doctor.detect_push_access(tmp_path, runner)
    assert status.present and status.version == "origin reachable"
    assert runner.calls[0] == ["git", "ls-remote", "--heads", "origin"]


def test_detect_gitignore_flags_a_target_without_one(tmp_path: Path) -> None:
    """
    ADORE checkpoints with `git add -A` and cannot tell new source
             from generated files; only the repository's ignore rules can. A
             target without a .gitignore is flagged at setup rather than
             discovered as fifteen changed files for a two-file change.
    """
    assert not doctor.detect_gitignore(tmp_path).present
    assert "no .gitignore" in doctor.detect_gitignore(tmp_path).detail
    (tmp_path / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    assert doctor.detect_gitignore(tmp_path).present
    assert "max_files_touched" in doctor.guidance_for(doctor.GITIGNORE, "linux")


def test_detect_push_access_names_a_missing_clone_directory(tmp_path: Path) -> None:
    """
    During `adore init` the likeliest cause is a mistyped clone path.
             git run with a missing cwd fails as "no such file" on POSIX and
             WinError 267 on Windows, either of which would otherwise be
             reported as a missing git binary or a raw OS code.
    """
    status = doctor.detect_push_access(tmp_path / "not-cloned-yet", FakeRunner({}))
    assert not status.present
    assert "does not exist" in status.detail


def test_detect_push_access_surfaces_a_credential_failure(tmp_path: Path) -> None:
    """
    An unloaded SSH key fails here, at setup, instead of at
             publication - where it would discard a human approval that had
             already been given for the candidate.
    """
    runner = FakeRunner({"git ls-remote": _fail("Permission denied (publickey).")})
    status = doctor.detect_push_access(tmp_path, runner)
    assert status.present and not status.version
    assert "publickey" in status.detail
    assert "ssh-add" in doctor.guidance_for(doctor.GIT_PUSH, "linux")


# PUBLIC API / TESTS - guidance text


def test_guidance_is_os_specific_where_it_matters() -> None:
    """
    OS-specific components differ by OS; a "*" component (token setup)
             is shared and carries the explicit PAT format.
    """
    win = doctor.guidance_for(doctor.GIT, "windows")
    lin = doctor.guidance_for(doctor.GIT, "linux")
    assert "winget" in win and "apt-get" in lin and win != lin
    # non-Windows OSes fall back to the Linux text
    assert doctor.guidance_for(doctor.GIT, "macos") == lin
    # token setup is shared and explicit about the format
    token = doctor.guidance_for(doctor.GLAB_AUTH, "windows")
    assert token == doctor.guidance_for(doctor.GLAB_AUTH, "linux")
    assert "glpat-" in token and "never values" in token
    assert "active/default authenticated host" in token
    assert "active/default authenticated host" in doctor.guidance_for(
        doctor.GH_AUTH, "linux"
    )


def test_guidance_unknown_component_is_graceful() -> None:
    """An unknown component returns a helpful fallback, not a KeyError."""
    assert "no setup guidance" in doctor.guidance_for("nonsense", "linux")


def test_auth_component_for_kind() -> None:
    """Maps a platform kind to its auth-guidance component; rejects others."""
    assert doctor.auth_component_for_kind("gitlab") == doctor.GLAB_AUTH
    assert doctor.auth_component_for_kind("github") == doctor.GH_AUTH
    assert doctor.auth_component_for_kind("gitea") == doctor.TEA_AUTH
    with pytest.raises(ValueError):
        doctor.auth_component_for_kind("svn")


def test_guidance_covers_tea_install_and_auth() -> None:
    """
    The tea install text exists per OS and the shared auth text names
             `tea login add` plus the [platform] login alternative - the
             wizard prints these verbatim when something is missing.
    """
    win = doctor.guidance_for(doctor.TEA, "windows")
    lin = doctor.guidance_for(doctor.TEA, "linux")
    assert "dl.gitea.com/tea" in win and "dl.gitea.com/tea" in lin and win != lin
    token = doctor.guidance_for(doctor.TEA_AUTH, "windows")
    assert token == doctor.guidance_for(doctor.TEA_AUTH, "linux")
    assert "tea login add" in token and "[platform] login" in token


def _aegis_repo(tmp_path: Path, source: str = 'VERSION = "0.16.2"\nSCHEMA = 1\n') -> Path:
    """
    A directory carrying an AEGIS companion with the given source.
    tmp_path: pytest tmp dir.
    source: Text written to `.agentic/aegis.py`.
    Returns: The repository root.
    """
    root = tmp_path / "target-repo"
    wrapper = root / ".agentic" / "aegis.py"
    wrapper.parent.mkdir(parents=True, exist_ok=True)
    wrapper.write_text(source, encoding="utf-8")
    return root


def test_aegis_probe_accepts_a_valid_016_schema_1_payload(tmp_path: Path) -> None:
    """Literal VERSION 0.16.x and SCHEMA 1 prove a usable payload, read as text only."""
    root = _aegis_repo(tmp_path, 'import sys\nVERSION = "0.16.2"\nSCHEMA = 1\nsys.exit(9)\n')
    status = doctor.detect_aegis(root)
    assert status.ok
    assert status.wrapper_present and status.config_valid
    assert status.schema_version == 1 and status.version == "aegis 0.16.2"
    assert status.detail == ""


def test_aegis_probe_never_executes_the_target_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REQ-SEC-3a92db66: enrollment identifies AEGIS without running repository code."""
    marker = tmp_path / "executed"
    root = _aegis_repo(
        tmp_path,
        f'open({str(marker)!r}, "w").close()\nVERSION = "0.16.2"\nSCHEMA = 1\n',
    )

    def refuse(*args, **kwargs):
        """Any process start during workflow detection is a violation."""
        raise AssertionError(f"workflow detection started a process: {args!r}")

    import subprocess
    monkeypatch.setattr(subprocess, "Popen", refuse)
    monkeypatch.setattr(subprocess, "run", refuse)
    before = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}
    assert doctor.detect_aegis(root).ok
    assert not marker.exists()
    assert {path: path.read_bytes() for path in root.rglob("*") if path.is_file()} == before


@pytest.mark.parametrize(("source", "detail"), [
    ('VERSION = "0.15.9"\nSCHEMA = 1\n', "requires at least"),
    ('VERSION = "1.0.0"\nSCHEMA = 1\n', "is unsupported"),
    ('VERSION = "0.16.2"\nSCHEMA = 2\n', "SCHEMA = 1"),
    ('VERSION = "0.16.2"\n', "SCHEMA = 1"),
    ('SCHEMA = 1\n', "one literal VERSION"),
    ('VERSION = ".".join(["0", "16", "2"])\nSCHEMA = 1\n', "one literal VERSION"),
    ("def broken(:\n", "invalid Python syntax"),
])
def test_aegis_probe_reports_unsupported_payload_metadata(
    tmp_path: Path, source: str, detail: str,
) -> None:
    """Unsupported or unreadable metadata is a CHECK with the client's diagnostic."""
    status = doctor.detect_aegis(_aegis_repo(tmp_path, source))
    assert status.wrapper_present and not status.config_valid and not status.ok
    assert detail in status.detail and len(status.detail) <= 400


def test_aegis_probe_reports_a_missing_payload(tmp_path: Path) -> None:
    """No companion CLI means no AEGIS payload: direct-workflow information."""
    status = doctor.detect_aegis(tmp_path / "bare")
    assert not status.ok and not status.wrapper_present
    assert status.detail == "No AEGIS found: tickets run in the direct workflow"


@pytest.mark.parametrize(("entry", "detail"), [
    ("directory", "regular file"),
    ("dangling-link", "regular file"),
    ("link", "regular file"),
    ("oversized", "at most 1 MiB"),
    ("binary", "UTF-8"),
])
def test_present_unusable_payload_is_not_announced_as_direct(
    tmp_path: Path, entry: str, detail: str, request,
) -> None:
    """An unusable payload entry is a CHECK, never permission to bypass AEGIS."""
    wrapper = tmp_path / ".agentic" / "aegis.py"
    wrapper.parent.mkdir()
    if entry == "directory":
        wrapper.mkdir()
    elif entry in {"dangling-link", "link"}:
        request.getfixturevalue("symlink_support")
        target = tmp_path / "payload.py"
        if entry == "link":
            target.write_text('VERSION = "0.16.2"\nSCHEMA = 1\n', encoding="utf-8")
        wrapper.symlink_to(target)
    elif entry == "oversized":
        wrapper.write_bytes(b'VERSION = "0.16.2"\nSCHEMA = 1\n' + b"#" * (1024 * 1024))
    else:
        wrapper.write_bytes(b'VERSION = "0.16.2"\nSCHEMA = 1\n# \xff\n')
    status = doctor.detect_aegis(tmp_path)
    assert status.wrapper_present and not status.ok
    assert detail in status.detail


def test_aegis_doctor_shares_one_gate_with_the_client() -> None:
    """
    Doctor and the orchestrator never disagree about what is supported.
    Doctor once carried its own version regex, which silently went
             stale when the client's supported range moved. It now derives the
             answer from the client's constants, so this holds for any minor.
    """
    assert doctor.aegis_version_supported("aegis 0.16.0")
    assert doctor.aegis_version_supported("aegis 0.99.7")
    assert not doctor.aegis_version_supported("aegis 0.15.9")
    assert not doctor.aegis_version_supported("aegis 0.5.0")
    assert not doctor.aegis_version_supported("aegis 1.0.0")
    assert not doctor.aegis_version_supported("nonsense")


def test_aegis_guidance_names_hard_break(tmp_path: Path) -> None:
    """Guidance states the supported range and the schema it speaks."""
    text = doctor.guidance_for(doctor.AEGIS, "linux")
    assert text == doctor.guidance_for(doctor.AEGIS, "windows")
    assert doctor.AEGIS_SUPPORTED_TEXT in text
    assert "schema 1" in text and "only" in text.lower()
    assert "optional" in text.lower()
    assert "must carry" not in text and "Install the payload" not in text


def test_detect_push_access_never_waits_on_a_credential_prompt(tmp_path: Path) -> None:
    """The remote probe is bounded and forbids git's interactive prompt."""
    seen: dict = {}

    def runner(argv, *, cwd=None, timeout=None, env=None):
        seen.update(timeout=timeout, env=env)
        return _ok("abc123" + chr(9) + "refs/heads/main")

    assert doctor.detect_push_access(tmp_path, runner).present
    assert seen["timeout"] == 30 and seen["env"]["GIT_TERMINAL_PROMPT"] == "0"
