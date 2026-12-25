"""Name the Git commit that a delivery package is built from."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess

# Nothing here changes the content of a package, except the files that the caller
# names; the release check only reads some of it. Every other file counts, so a new
# source is never overlooked.
NEVER_PACKAGED = (
    "00_Planning/",
    "01_Documentation/",
    "02_Tools/README.md",
    "02_Tools/build/executor_images/",
    "02_Tools/build/generate_pi_model_catalog.py",
    "02_Tools/build/verify_container_runtime.sh",
    "02_Tools/package/create_executor_image_archives.py",
    "02_Tools/package/set_version.py",
    "02_Tools/package/tests/",
    "02_Tools/package/verify_delivery_package.py",
    "02_Tools/setup/",
    "04_Software/.env.example",
    "04_Software/config.example.toml",
    "04_Software/docker/README.md",
    "04_Software/ruff.toml",
    "04_Software/tests/",
    "04_Software/web/e2e/",
    "04_Software/web/playwright.config.ts",
    "04_Software/web/tests/",
    "04_Software/web/tsconfig.e2e.json",
    "05_SoftwareDocu/",
    "07_Delivery/",
    "09_Others/",
    "AGENTS.md",
    "CHANGELOG.md",
    "QWEN.md",
    "README.md",
    "claude.md",
)
# Files that .gitignore names stay out of the wheel, but the builder copies the
# first two folders whole and Vite reads the others.
IGNORED_BUT_READ = (
    "LICENSES",
    "02_Tools/package/launcher_templates",
    "04_Software/web/src",
    "04_Software/web/public",
    ":(glob)04_Software/web/.env*",
)


@dataclass(frozen=True)
class SourceRevision:
    """The commit of a checkout and whether its sources differ from it."""

    commit: str
    dirty: bool


def _git(repo: Path, *arguments: str) -> str:
    """Run one read-only Git query; GIT_* variables cannot redirect it."""
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    try:
        result = subprocess.run(
            ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", *arguments],
            cwd=repo, env=environment, capture_output=True, encoding="utf-8",
            errors="surrogateescape", timeout=120, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(f"cannot run git: {error}") from error
    if result.returncode != 0:
        cause = (result.stderr.strip().splitlines() or ["no message"])[0]
        raise RuntimeError(_needs_checkout(cause))
    return result.stdout


def _needs_checkout(cause: str) -> str:
    """Say why the sources have no trustworthy commit and what to do."""
    return (f"packaging needs a Git checkout ({cause}); "
            "make one with git clone and build in that folder")


def _counts(path: str, packaged: Collection[str]) -> bool:
    """Tell whether a repository file can enter the package or change its build."""
    if path in packaged:
        return True
    in_hidden_folder = path.startswith(".") and "/" in path
    return not in_hidden_folder and not path.startswith(NEVER_PACKAGED)


def _uncommitted(repo: Path, packaged: Collection[str]) -> list[str]:
    """List the counting files that differ from HEAD."""
    # Porcelain v1 with -z: two status letters, a space and the path.
    tracked = _git(repo, "status", "--porcelain=v1", "-z", "--no-renames",
                   "--untracked-files=no").split("\0")
    paths = {entry[3:] for entry in tracked if entry}
    # Git does not compare files marked assume-unchanged (lower case) or skip-worktree (S).
    paths.update(entry[2:] for entry in _git(repo, "ls-files", "-v", "-z").split("\0")
                 if entry and (entry[0].islower() or entry[0] == "S"))
    # Ignore what the wheel build ignores: it knows only the top .gitignore, with exact case.
    others = ("-c", "core.ignorecase=false", "ls-files", "-z", "--others",
              "--exclude-from=.gitignore")
    paths.update(_git(repo, *others).split("\0"))
    paths.update(path for path in _git(repo, *others, "--ignored", "--",
                                       *IGNORED_BUT_READ).split("\0")
                 if "__pycache__" not in path.split("/"))
    return sorted(path for path in paths if path and _counts(path, packaged))


def read_source_revision(
    repo: Path, packaged: Collection[str], *, allow_dirty: bool = False
) -> SourceRevision:
    """
    Read the commit of the checkout that is being packaged.
    repo: Top folder of the checkout.
    packaged: Files inside NEVER_PACKAGED folders that the package does contain.
    allow_dirty: Accept uncommitted source changes and mark them.
    Returns: Full commit and dirty mark.
    Raises RuntimeError: No own Git checkout with a commit, or refused changes.
    """
    top = Path(_git(repo, "rev-parse", "--show-toplevel").rstrip("\r\n"))
    if not top.samefile(repo):
        raise RuntimeError(_needs_checkout(f"{repo} only lies inside the repository {top}"))
    commit = _git(repo, "rev-parse", "--verify", "HEAD^{commit}").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise RuntimeError(f"unexpected Git commit format: {commit!r}")
    changes = _uncommitted(repo, packaged)
    if changes and not allow_dirty:
        more = f" and {len(changes) - 10} more" if len(changes) > 10 else ""
        raise RuntimeError(
            f"uncommitted source changes: {', '.join(changes[:10])}{more}; commit them, "
            "or use --allow-dirty to build a package marked as dirty"
        )
    return SourceRevision(commit, bool(changes))
