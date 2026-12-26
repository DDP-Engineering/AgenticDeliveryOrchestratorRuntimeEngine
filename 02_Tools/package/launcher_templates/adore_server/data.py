"""Test the ADORE data with this build; copy, find and replace its database."""

from __future__ import annotations

from contextlib import closing, suppress
from datetime import UTC, datetime
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat

from .layout import Layout, Release, ServerError, sync_folder

_SHOWN = 5
_BACKUP_NAME = re.compile(r"(\d{8}T\d{6})Z(-\d+)?")
#: Files that SQLite keeps beside a database and would apply to any file with its name.
_COMPANIONS = ("-journal", "-wal", "-shm")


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
            found = new.execute("PRAGMA integrity_check(3)").fetchall()
        if found != [("ok",)]:
            raise ServerError(f"the database {source} is damaged: "
                              + "; ".join(str(row[0]) for row in found))
        with target.open("rb") as stream:
            os.fsync(stream.fileno())
        sync_folder(target.parent)
    except (OSError, sqlite3.Error) as error:
        raise ServerError(f"cannot copy the database {source}: {error}") from error


def new_backup_name(layout: Layout) -> str:
    """Choose the name of a backup folder that does not exist: the time in UTC."""
    stamp = name = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    count = 1
    while (layout.backups / name).exists():
        count += 1
        name = f"{stamp}-{count}"
    return name


def backup_time(name: str) -> datetime:
    """The time in the name of a backup folder."""
    return datetime.strptime(name[:15], "%Y%m%dT%H%M%S").replace(tzinfo=UTC)


def list_backups(layout: Layout) -> list[str]:
    """Name the backups that have a database, newest first."""
    if not layout.backups.is_dir():
        return []
    return sorted((entry.name for entry in layout.backups.iterdir()
                   if _BACKUP_NAME.fullmatch(entry.name) and (entry / "web.db").is_file()),
                  reverse=True)


def find_backup(layout: Layout, text: str) -> str:
    """
    Find a saved database by the name of its folder in backups/, or by the path of that folder
    or of its web.db, as the other commands print it.
    Returns: The name. The file is a real one of this account; its content is not checked yet.
    Raises ServerError: It is no backup of this installation.
    """
    path = Path(text)
    if path.name == "web.db":
        path = path.parent
    if "/" in text and (".." in path.parts
                        or Path(os.path.abspath(path.parent)) != layout.backups):
        raise ServerError(f"{ascii(text)} is not a folder in {layout.backups}")
    name, database = path.name, layout.backups / path.name / "web.db"
    try:
        if not _BACKUP_NAME.fullmatch(name):
            raise FileNotFoundError
        backup_time(name)
        for item, kind in ((layout.backups, stat.S_ISDIR), (database.parent, stat.S_ISDIR),
                           (database, stat.S_ISREG)):
            state = item.lstat()
            if not kind(state.st_mode) or state.st_uid != os.geteuid():
                raise ServerError(f"{item} is a link, or not a file of this account")
    except (OSError, ValueError) as error:
        names = list_backups(layout)
        raise ServerError(f"there is no saved database {ascii(name)} in {layout.backups}. " + (
            f"Available: {', '.join(names)}" if names else "It has none")) from error
    return name


def waiting_requests(database: Path) -> int:
    """Count the requests that waited or ran when a database was saved."""
    try:
        with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro&immutable=1",
                                     uri=True)) as connection:
            return connection.execute("SELECT COUNT(*) FROM operations WHERE status IN "
                                      "('pending', 'running')").fetchone()[0]
    except sqlite3.Error as error:
        raise ServerError(f"cannot read the database {database}: {error}") from error


def _draft(home: Path) -> Path:
    return home / ".web.db.adore-server.new"


def draft_database(source: Path, home: Path) -> Path:
    """
    Copy a saved database beside web.db, checked and with the group and mode of web.db.
    Returns: The new file; replace_database puts it in place.
    Raises ServerError: The copy failed; web.db was not touched.
    """
    database, draft = home / "web.db", _draft(home)
    remove_draft(home)
    copy_database(source, draft)
    try:
        state = database.stat()
        os.chown(draft, -1, state.st_gid)
        draft.chmod(stat.S_IMODE(state.st_mode))
    except FileNotFoundError:
        pass  # Interrupted before; the private mode of the copy is right.
    except OSError as error:
        raise ServerError(f"cannot prepare {draft}: {error}") from error
    return draft


def keep_database(home: Path, target: Path) -> None:
    """
    Copy web.db as it is, with a journal that belongs to it, also when it is damaged.
    Nothing may have the database open. An older copy with this name is replaced.
    """
    for suffix in _COMPANIONS + ("",):
        copy = target.with_name(target.name + suffix)
        copy.unlink(missing_ok=True)
        with (suppress(FileNotFoundError), (home / f"web.db{suffix}").open("rb") as source,
              copy.open("xb") as stream):
            copy.chmod(0o600)
            shutil.copyfileobj(source, stream, 1024 * 1024)
            stream.flush()
            os.fsync(stream.fileno())
    sync_folder(target.parent)


def replace_database(draft: Path, home: Path) -> None:
    """
    Put the complete copy in place of web.db in one step that survives a power loss.
    Nothing may have the database open. A journal of the old file would be applied to the new one,
    so it goes first; the caller has a copy of the old content and repeats this step after a kill.
    """
    database = home / "web.db"
    for suffix in _COMPANIONS:
        database.with_name(database.name + suffix).unlink(missing_ok=True)
    sync_folder(home)
    os.replace(draft, database)
    sync_folder(home)


def remove_draft(home: Path) -> None:
    """Delete the copy beside web.db that an interrupted command left."""
    for suffix in ("", *_COMPANIONS):
        draft = _draft(home)
        draft.with_name(draft.name + suffix).unlink(missing_ok=True)


def remove_scratch(layout: Layout) -> None:
    """Delete the private copies, also those of a killed command."""
    if layout.scratch.exists():
        shutil.rmtree(layout.scratch)


def check_data(layout: Layout, home: Path, release: Release, backup: str | None = None,
               advice: str = "") -> None:
    """
    Load the data that this release will get with the loaders of this build.
    The database is opened as a private copy, because opening can write. Configurations and job
    states are only read. Nothing is started and nothing uses the network.
    backup: Test this saved database instead of the present one.
    advice: Added when the database itself is refused.
    Raises ServerError: This build refuses something; the message is that of the build.
    """
    from adore.web.ownership import WebStoreError
    from adore.web.store import WebStore

    source = layout.backups / backup / "web.db" if backup else home / "web.db"
    problems = []
    remove_scratch(layout)
    layout.scratch.mkdir(mode=0o700)
    try:
        copy = layout.scratch / "web.db"
        copy_database(source, copy)
        try:
            WebStore(copy)
        except (WebStoreError, sqlite3.Error, OSError, ValueError, TypeError, KeyError) as error:
            problems.append(str(error).replace(str(copy), str(source)))
    finally:
        remove_scratch(layout)
    refused = bool(problems)
    problems += _refused_projects(home)
    if problems:
        more = [f"and {len(problems) - _SHOWN} more"] if len(problems) > _SHOWN else []
        raise ServerError(f"{release.title} cannot use "
                          + (f"the present data with the backup {backup}" if backup else
                             "the present data") + ":\n  "
                          + "\n  ".join(problems[:_SHOWN] + more)
                          + "\nThe installed release needs this data; delete nothing. If it "
                          "reports the same problem, correct it there first. Nothing was changed"
                          + (advice if refused else ""))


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
