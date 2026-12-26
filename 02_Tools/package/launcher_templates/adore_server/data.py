"""Test the ADORE data with this build and back up its database; the data itself is only read."""

from __future__ import annotations

from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3

from .layout import Layout, ServerError, sync_folder

_SHOWN = 5


def copy_database(source: Path, target: Path) -> None:
    """
    Copy web.db with SQLite's own backup, also while ADORE runs, and check the copy.
    target: New file; it holds password hashes and is readable only by this account.
    Raises ServerError: The database cannot be read or the copy is damaged.
    """
    if not source.is_file():
        raise ServerError(f"the database {source} is missing")
    try:
        os.close(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        with (closing(sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True, timeout=10)) as old,
              closing(sqlite3.connect(target)) as new):
            old.backup(new)
            found = new.execute("PRAGMA quick_check(3)").fetchall()
        if found != [("ok",)]:
            raise ServerError(f"the database {source} is damaged: "
                              + "; ".join(str(row[0]) for row in found))
        with target.open("rb") as stream:
            os.fsync(stream.fileno())
        sync_folder(target.parent)
    except (OSError, sqlite3.Error) as error:
        raise ServerError(f"cannot copy the database {source}: {error}") from error


def remove_scratch(layout: Layout) -> None:
    """Delete the private copies, also those of a killed command."""
    if layout.scratch.exists():
        shutil.rmtree(layout.scratch)


def check_data(layout: Layout, home: Path) -> None:
    """
    Load the present data with the loaders of this build.
    The database is opened as a private copy, because opening can write. Configurations and job
    states are only read. Nothing is started and nothing uses the network.
    Raises ServerError: This build refuses something; the message is that of the build.
    """
    from adore.web.ownership import WebStoreError
    from adore.web.store import WebStore

    problems = []
    remove_scratch(layout)
    layout.scratch.mkdir(mode=0o700)
    try:
        copy = layout.scratch / "web.db"
        copy_database(home / "web.db", copy)
        try:
            WebStore(copy)
        except (WebStoreError, sqlite3.Error, OSError, ValueError, TypeError, KeyError) as error:
            problems.append(str(error).replace(str(copy), str(home / "web.db")))
    finally:
        remove_scratch(layout)
    problems += _refused_projects(home)
    if problems:
        more = [f"and {len(problems) - _SHOWN} more"] if len(problems) > _SHOWN else []
        raise ServerError("the new build cannot use the present data:\n  "
                          + "\n  ".join(problems[:_SHOWN] + more)
                          + "\nThe installed release needs this data; delete nothing. If it "
                          "reports the same problem, correct it there first. Nothing was changed")


def _refused_projects(home: Path) -> list[str]:
    """Name every project, configuration and job state that this build refuses, with its reason."""
    from adore.capacity import admission_limit
    from adore.config import load_config, validate_config
    from adore.profiles import ProfileError, ProfileStore
    from adore.state import StateError, StateStore

    profiles = ProfileStore(home)
    problems = []
    for name in profiles.invalid_profiles():
        try:
            profiles.load(name)
        except ProfileError as error:
            problems.append(f"project {name}: {error}")
    owners: dict[str, str] = {}
    for profile in profiles.list_profiles():
        if (other := owners.setdefault(profile.project_id, profile.name)) != profile.name:
            problems.append(f"project {profile.name}: it has the same ID as {other}")
        path = profiles.config_path(profile.name)
        if path.exists():  # A project may still wait for its configuration.
            try:
                config = load_config(path)
                problems += [f"project {profile.name}: {path}: {issue}"
                             for issue in validate_config(config)]
                admission_limit(config)  # It also reads a change that waits for its use.
            except (OSError, ValueError, TypeError, AttributeError, StateError) as error:
                problems.append(f"project {profile.name}: {path}: {error}")
        store = StateStore(profile.store_root or profiles.default_store_root(profile.name))
        try:
            for run_id in store.invalid_runs():
                try:
                    store.load(run_id)
                except StateError as error:
                    problems.append(f"project {profile.name}: {error}")
        except (StateError, OSError) as error:
            problems.append(f"project {profile.name}: {error}")
    return problems
