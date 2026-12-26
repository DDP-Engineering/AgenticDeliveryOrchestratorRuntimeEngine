"""The installation folder, its records and what the operator chose."""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys

#: The package that contains this command.
BUNDLE = Path(__file__).resolve().parents[1]


class ServerError(RuntimeError):
    """The command cannot continue; the message says why and what to do."""


class Interrupted(BaseException):
    """The operator or the system asked this command to stop."""


def say(text: str = "") -> None:
    """Print one message; a closed terminal must never stop a cleanup."""
    try:
        print(text, flush=True)
    except (OSError, ValueError):
        with suppress(OSError, ValueError):  # Else Python reports the rest at its end.
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def sync_folder(folder: Path) -> None:
    """Make renamed and new names in a folder survive a power loss."""
    descriptor = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_record(path: Path, data: dict) -> None:
    """Replace one JSON file in one step that survives a power loss."""
    temporary = path.with_name(f".{path.name}.new")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(json.dumps(data, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    sync_folder(path.parent)


@dataclass(frozen=True)
class Account:
    """The account that runs this command and the services."""

    name: str
    home: Path

    @property
    def command_link(self) -> Path:
        return self.home / ".local/bin/adore-server"


@dataclass(frozen=True)
class Layout:
    """The installation folder: releases, the current link and the records."""

    root: Path

    @property
    def releases(self) -> Path:
        return self.root / "releases"

    @property
    def current(self) -> Path:
        return self.root / "current"

    @property
    def record(self) -> Path:
        return self.root / "deployment.json"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def unfinished(self) -> Path:
        """Exists only while an update or a rollback is at work or was interrupted."""
        return self.root / "unfinished.json"

    @property
    def restoring(self) -> Path:
        """
        Exists only while the database and `current` are replaced together.
        Both units refuse to start then, so that no build ever runs with the other's database.
        """
        return self.root / "restoring"

    @property
    def scratch(self) -> Path:
        """Private copies for a check; removed after it, and by the next command."""
        return self.root / ".check"

    def current_name(self) -> str | None:
        """
        Name the release behind `current`, also when its folder is missing.
        Raises ServerError: `current` is no link to a folder in releases/.
        """
        try:
            target = os.readlink(self.current)
        except FileNotFoundError:
            return None
        except OSError as error:
            raise ServerError(f"{self.current} is not a link; move it away") from error
        folder = Path(os.path.normpath(self.root / target))
        if folder.parent != self.releases:
            raise ServerError(f"{self.current} does not point into {self.releases}")
        return folder.name

    def switch(self, name: str) -> None:
        """Point `current` to a release in one atomic step."""
        temporary = self.root / ".current.new"
        temporary.unlink(missing_ok=True)
        temporary.symlink_to(Path("releases") / name)
        os.replace(temporary, self.current)
        sync_folder(self.root)


@dataclass(frozen=True)
class Release:
    """One package folder and what its manifest says."""

    folder: Path
    version: str
    commit: str
    dirty: bool
    pi_version: str
    manifest: bytes = field(repr=False)

    @property
    def name(self) -> str:
        """
        Name the release folder: version and short commit, as About shows them.
        Dirty builds of one commit can differ, so their manifest is part of the name.
        """
        mark = f"-dirty-{hashlib.sha256(self.manifest).hexdigest()[:8]}" if self.dirty else ""
        return f"{self.version}-{self.commit[:8]}{mark}"

    @property
    def title(self) -> str:
        return f"ADORE {self.version}, commit {self.commit[:8]}{', dirty' if self.dirty else ''}"


#: The name of a release folder, see Release.name.
RELEASE_NAME = re.compile(r"\d+\.\d+\.\d+-[0-9a-f]{8}(-dirty-[0-9a-f]{8})?")
MAX_MANIFEST_BYTES = 16 * 1024 * 1024


def read_release(folder: Path) -> Release:
    """
    Read the identity of a package without checking its files.
    Raises ServerError: The manifest is missing or does not name version and commit.
    """
    path = folder / "manifest.json"
    try:
        with path.open("rb") as stream:
            content = stream.read(MAX_MANIFEST_BYTES + 1)
    except OSError as error:
        raise ServerError(f"cannot read the package manifest {path}: {error}") from error
    return parse_release(folder, content)


def parse_release(folder: Path, content: bytes) -> Release:
    """
    Take the identity of a package from its manifest.
    folder: Where the package is or will be.
    Raises ServerError: The manifest does not name version and commit.
    """
    try:
        manifest = json.loads(content) if len(content) <= MAX_MANIFEST_BYTES else None
        tools = manifest["native_tools"]
        release = Release(folder, manifest["version"], manifest["commit"], manifest["dirty"],
                          tools.get("pi", ""), content)
        if (not re.fullmatch(r"\d+\.\d+\.\d+", release.version)
                or not re.fullmatch(r"[0-9a-f]{40}", release.commit)
                or not isinstance(release.dirty, bool) or not isinstance(release.pi_version, str)):
            raise ValueError("version or commit is malformed")
        return release
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
        raise ServerError(f"cannot read the package manifest {folder / 'manifest.json'}: {error}"
                          ) from error


@dataclass(frozen=True)
class Settings:
    """What the operator chose; the units contain nothing else that varies."""

    home: Path
    host: str = "127.0.0.1"
    port: int = 8765
    cert: Path | None = None
    key: Path | None = None

    @property
    def url(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"{'https' if self.cert else 'http'}://{host}:{self.port}"

    def record(self) -> dict:
        return {"home": str(self.home), "host": self.host, "port": self.port,
                "tls_cert": str(self.cert) if self.cert else None,
                "tls_key": str(self.key) if self.key else None}


@dataclass(frozen=True)
class Deployment:
    """Content of deployment.json."""

    current: str
    previous: str | None
    time: str
    result: str
    settings: Settings


def read_deployment(layout: Layout) -> Deployment | None:
    """
    Read deployment.json.
    Returns: None when no installation was finished yet.
    Raises ServerError: The file is damaged.
    """
    try:
        with layout.record.open("rb") as stream:
            data = json.loads(stream.read(65536))
        settings = data["settings"]
        texts = (data["current"], data["time"], data["result"], settings["home"], settings["host"])
        optional = (data["previous"], settings["tls_cert"], settings["tls_key"])
        if (data["schema"] != 1 or not all(isinstance(item, str) for item in texts)
                or not all(item is None or isinstance(item, str) for item in optional)
                or type(settings["port"]) is not int):
            raise ValueError("unexpected content")
        return Deployment(
            data["current"], data["previous"], data["time"], data["result"],
            Settings(Path(settings["home"]), settings["host"], settings["port"],
                     *(Path(settings[key]) if settings[key] else None
                       for key in ("tls_cert", "tls_key"))))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
        raise ServerError(f"cannot read {layout.record}: {error}. Move the file away and run "
                          "install again with all its options") from error


def write_deployment(layout: Layout, deployment: Deployment) -> None:
    """Replace deployment.json in one step."""
    write_record(layout.record, {
        "schema": 1, "current": deployment.current, "previous": deployment.previous,
        "time": deployment.time, "result": deployment.result,
        "settings": deployment.settings.record()})


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
