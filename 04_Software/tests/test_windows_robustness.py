"""Text, encoding and child-process robustness that matters most on Windows."""

from __future__ import annotations

import io
import sys
import time

from adore.isolation import WorktreeManager
from adore.process_log import ProcessLogger
from adore.recipe_sources import parse_recipe
from adore.util import CommandResult, run_command
import pytest

from tests.test_executor_recipes import source_zip


def test_a_line_the_console_cannot_encode_is_still_logged(tmp_path, monkeypatch):
    """A cp1252 stdout neither loses the log line nor stops the caller."""
    console = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", console)
    logger = ProcessLogger(tmp_path / "adore.log")
    line = "ticket 7: Înrolare → 测试 ✓"
    logger.emit(line)
    assert line in (tmp_path / "adore.log").read_text(encoding="utf-8")
    console.flush()
    printed = console.buffer.getvalue().decode("cp1252")
    assert printed.startswith("ticket 7: ") and printed.endswith("\n")


def test_the_console_line_is_printed_even_when_the_log_is_unavailable(tmp_path, monkeypatch):
    """The log failure is still raised, after the operator saw the line."""
    console = io.StringIO()
    monkeypatch.setattr(sys, "stdout", console)
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("", encoding="utf-8")
    with pytest.raises(OSError):
        ProcessLogger(blocker / "adore.log").emit("poll finished")
    assert console.getvalue() == "poll finished\n"


def test_a_dockerfile_with_a_byte_order_mark_is_accepted():
    """Windows editors often save a UTF-8 BOM; it is not Dockerfile syntax."""
    dockerfile = b"\xef\xbb\xbfFROM ubuntu:24.04\nCOPY input.txt /input\n"
    recipe = parse_recipe(
        source_zip({"Dockerfile": dockerfile, "input.txt": b"source"}), "sample-executor:1"
    )
    assert "input.txt" in recipe.definitions[recipe.image].files


def _quoting_git(committed: list[str], pending: list[str]):
    """
    Answer like real Git: quoted octal escapes without `-z`, raw bytes with it.
    committed: Paths of `diff --name-only`.
    pending: Porcelain records `XY path` (renames as `XY new\\0old`).
    """
    def quoted(path: str) -> str:
        if path.isascii():
            return path
        escaped = "".join(
            char if char.isascii() else "".join(f"\\{byte:03o}" for byte in char.encode())
            for char in path
        )
        return f'"{escaped}"'

    def runner(argv, **kwargs):
        raw = "-z" in argv
        if "diff" in argv:
            out = "".join(p + "\0" for p in committed) if raw else "".join(
                quoted(p) + "\n" for p in committed)
        else:
            if raw:
                out = "".join(record + "\0" for record in pending)
            else:
                out = ""
                for record in pending:
                    status, _, rest = record.partition(" ")
                    new, _, old = rest.partition("\0")
                    shown = f"{quoted(old)} -> {quoted(new)}" if old else quoted(new)
                    out += f"{record[:2]} {shown}\n"
        return CommandResult(argv=list(argv), exit_code=0, stdout=out)

    return runner


def test_a_non_ascii_path_is_counted_once(tmp_path):
    """Committed and pending spellings of one non-ASCII file are the same file."""
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    runner = _quoting_git(["src/înrolare.py", "src/a.py"],
                          [" M src/înrolare.py", "R  src/nou.py\0src/vechi.py", "?? x y.py"])
    manager = WorktreeManager(tmp_path / "repo", tmp_path / "worktrees", runner)
    assert manager.changed_files("run-1", "origin/main") == 4


_GRANDCHILD = (
    "import subprocess, sys, time\n"
    "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(40)'])\n"
    "time.sleep(40)\n"
)


def test_a_timed_out_command_returns_although_a_grandchild_holds_its_pipes():
    """A descendant inheriting stdout/stderr cannot extend the timeout indefinitely."""
    started = time.monotonic()
    result = run_command([sys.executable, "-c", _GRANDCHILD], timeout=2)
    elapsed = time.monotonic() - started
    assert result.timed_out and result.exit_code == 124
    assert elapsed < 20, f"run_command waited {elapsed:.0f}s after its 2s timeout"


def test_run_command_still_captures_normal_output():
    """The bounded implementation keeps exit code, text and raw bytes."""
    result = run_command([sys.executable, "-c",
                          "import sys; sys.stdout.buffer.write(b'ok\\n'); "
                          "sys.stderr.write('warn'); sys.exit(3)"], timeout=30)
    assert (result.exit_code, result.stdout.strip(), result.stderr) == (3, "ok", "warn")
    assert result.raw_stdout.strip() == b"ok" and not result.timed_out


def test_a_missing_binary_is_still_127(tmp_path):
    """Spawn failures keep their documented exit codes."""
    assert run_command([str(tmp_path / "missing-binary")]).exit_code == 127

