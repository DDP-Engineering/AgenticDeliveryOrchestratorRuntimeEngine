"""Tell which build of ADORE is running."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import re
import sys

from adore import __version__

MAX_MANIFEST_BYTES = 16 * 1024 * 1024
_PACKAGE = Path(__file__).resolve().parent


def read_build() -> dict:
    """
    Read the build from the manifest of the package that runs this process.
    Returns: kind, commit and dirty. The kind is "package" with a full commit and a
        boolean dirty mark, or "checkout", "installation" or "unreadable" with neither.
    Note: Call it once at start. An update may later put another package at the same path.
    """
    # Every delivery package marks its own interpreter (adore_portable.pth);
    # the value only tells offline from online packages.
    if hasattr(sys, "_adore_offline_delivery"):
        try:
            return _package_build(Path(sys.prefix).resolve().parent / "manifest.json")
        except (OSError, ValueError, RecursionError):
            logging.getLogger("adore.web").warning(
                "the package manifest cannot be read; About shows no commit", exc_info=True)
            return _without_commit("unreadable")
    if (_PACKAGE.parent / "pyproject.toml").is_file():
        return _without_commit("checkout")
    return _without_commit("installation")


def _without_commit(kind: str) -> dict:
    """Describe a build that no package manifest names."""
    return {"kind": kind, "commit": None, "dirty": None}


def _package_build(path: Path) -> dict:
    """
    Validate the source commit in a package manifest.
    path: manifest.json of the running package.
    Returns: The package build.
    Raises OSError, ValueError or RecursionError: The manifest is missing or damaged.
    """
    if path.is_symlink() or not path.is_file():
        raise ValueError("the manifest is not a regular file")
    with path.open("rb") as stream:
        content = stream.read(MAX_MANIFEST_BYTES + 1)
    if len(content) > MAX_MANIFEST_BYTES:
        raise ValueError("the manifest is larger than 16 MiB")
    manifest = json.loads(content.decode("utf-8"))
    if (not isinstance(manifest, dict) or type(manifest.get("schema")) is not int
            or manifest["schema"] != 1 or manifest.get("version") != __version__):
        raise ValueError("the manifest does not describe this version")
    commit, dirty = manifest.get("commit"), manifest.get("dirty")
    if (not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit)
            or not isinstance(dirty, bool)):
        raise ValueError("the manifest does not name a valid source commit")
    return {"kind": "package", "commit": commit, "dirty": dirty}
