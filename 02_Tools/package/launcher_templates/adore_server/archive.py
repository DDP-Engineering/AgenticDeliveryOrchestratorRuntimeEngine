"""Check a package archive completely before anything of it is written or run."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
import gzip
import hashlib
import json
from pathlib import Path
import platform
import re
import tarfile
from typing import BinaryIO
import zlib

from .layout import MAX_MANIFEST_BYTES, Release, ServerError, parse_release

#: Version of the interface between two builds: `take-over` in __main__.py. The installed
#: command only starts a new command that names the same version in this file.
INTERFACE_FILE = "adore_server/take-over"
_MAX_ENTRIES = 80_000
_MAX_BYTES = 1024 * 1024 * 1024 + MAX_MANIFEST_BYTES
_BROKEN = (OSError, EOFError, ValueError, tarfile.TarError, zlib.error)


@dataclass(frozen=True)
class Package:
    """
    What a checked archive contains.
    size: Bytes of all files after extraction.
    """

    path: Path
    release: Release
    size: int
    interface: str


class _Bounded:
    """Read an unpacked stream, but never more than a package can have."""

    def __init__(self, stream: BinaryIO) -> None:
        self.stream, self.left = stream, 2 * _MAX_BYTES

    def read(self, size: int) -> bytes:
        data = self.stream.read(min(size, self.left + 1))
        self.left -= len(data)
        if self.left < 0:
            raise ServerError("the archive unpacks to more than a package can have")
        return data


def _members(stream: BinaryIO) -> Iterator[tuple[tarfile.TarFile, tarfile.TarInfo, str]]:
    """
    Read the archive once and refuse everything that a package never contains.
    Returns: The open archive, each file or folder, and its path inside the package.
    Raises ServerError: A link, device, unsafe path, second top folder, or too much content.
    """
    stream.seek(0)
    top, entries, size = None, 0, 0
    with gzip.GzipFile(fileobj=stream) as unpacked, tarfile.open(
            fileobj=_Bounded(unpacked), mode="r|", bufsize=1024 * 1024) as handle:
        for member in handle:
            parts = member.name.split("/")
            top = top or parts[0]
            if (any(part in ("", ".", "..") for part in parts) or parts[0] != top
                    or "\\" in member.name or not member.name.isprintable()
                    or len(parts) == 1 and not member.isdir()):
                raise ServerError(f"the archive has an unsafe path: {ascii(member.name[:200])}")
            if member.issparse() or not (member.isreg() or member.isdir()):
                raise ServerError("the archive has an entry that is neither a file nor a folder: "
                                  f"{ascii(member.name[:200])}")
            entries += 1
            size += member.size
            if entries > _MAX_ENTRIES or size > _MAX_BYTES:
                raise ServerError("the archive has more or larger files than a package can have")
            if len(parts) > 1:
                yield handle, member, "/".join(parts[1:])


@contextmanager
def open_archive(path: Path) -> Iterator[BinaryIO]:
    """
    Open an archive whose content matches the checksum file beside it.
    Raises ServerError: The archive or the checksum file is missing, incomplete or changed.
    """
    checksum = path.with_name(f"{path.name}.sha256")
    try:
        text = checksum.read_bytes()[:65536].decode("utf-8")
    except FileNotFoundError as error:
        if not path.exists():
            raise ServerError(f"{path} does not exist") from error
        raise ServerError(f"the checksum file {checksum} is missing; copy it beside the archive"
                          ) from error
    except (OSError, ValueError) as error:
        raise ServerError(f"cannot read {checksum}: {error}") from error
    found = [line.split()[0] for line in text.splitlines()
             if re.fullmatch(r"[0-9a-f]{64} [ *]\S.*", line)]
    if len(found) != 1:
        raise ServerError(f"{checksum} does not have exactly one SHA-256 checksum")
    try:
        stream = path.open("rb")
    except OSError as error:
        raise ServerError(f"cannot read {path}: {error.strerror}") from error
    with stream:
        try:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        except OSError as error:
            raise ServerError(f"cannot read {path}: {error}") from error
        if digest != found[0]:
            raise ServerError(f"{path} does not match its checksum file; it is incomplete or "
                              "changed. Copy both files again")
        yield stream


def inspect(path: Path, stream: BinaryIO, releases: Path) -> Package:
    """
    Read all names and the identity of a package without writing anything.
    releases: Folder that will hold the release.
    Raises ServerError: It is no offline package for this server.
    """
    manifest, interface, size = None, "", 0
    try:
        for handle, member, name in _members(stream):
            size += member.size
            if name in ("manifest.json", INTERFACE_FILE) and member.isreg():
                limit = MAX_MANIFEST_BYTES if name == "manifest.json" else 64
                if member.size > limit:
                    raise ServerError(f"{name} in the archive is too large")
                content = handle.extractfile(member).read()
                if name == "manifest.json":
                    manifest = content
                else:
                    interface = content.decode("ascii").strip()
    except _BROKEN as error:
        raise ServerError(f"{path} is not a readable package archive: {error}") from error
    if manifest is None:
        raise ServerError(f"{path} is not an ADORE package: it has no manifest.json")
    release = parse_release(releases / "new", manifest)
    fields = json.loads(manifest)
    target = f"{fields.get('system')} {fields.get('architecture')}"
    if target != "linux x64" or platform.machine().lower() not in ("x86_64", "amd64"):
        raise ServerError(f"this package is for {target}; this server is "
                          f"{platform.system().lower()} {platform.machine()}")
    if fields.get("runtime_delivery") != "offline":
        raise ServerError("this is an online package; a server needs the offline package")
    return Package(path, replace(release, folder=releases / release.name), size, interface)


def extract(package: Package, stream: BinaryIO, folder: Path) -> None:
    """
    Extract a checked archive into a new folder; every entry is checked again.
    folder: Must not exist.
    Raises ServerError: The archive changed meanwhile or cannot be written.
    """
    try:
        folder.mkdir(mode=0o700)
        for handle, member, name in _members(stream):
            handle.extract(member.replace(name=name, deep=False), folder, filter="data")
    except _BROKEN as error:
        raise ServerError(f"cannot extract {package.path}: {error}") from error
