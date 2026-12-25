#!/usr/bin/env python3
"""Build a native, self-contained ADORE user distribution."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bundle_native_tools import prepare_native_tools
from source_revision import SourceRevision, read_source_revision

REPO = Path(__file__).resolve().parents[2]
PYTHON_VERSION = "3.12.13"
MAX_FILES = 60000
MAX_BYTES = 1024 * 1024 * 1024
USER_DOC_SOURCES = {
    "README.md": "User_Guide.md",
    "Administrator_Guide.md": "Administrator_Guide.md",
    "Troubleshooting.md": "Troubleshooting.md",
}
USER_DOC_FILES = tuple(USER_DOC_SOURCES)
AZURE_GUIDE = "01_Documentation/Azure_DevOps_Services.md"
SANDBOX_POLICY = "02_Tools/setup/install_container_sandbox_policy.sh"
# The files of the package that come from folders which otherwise stay out of it.
PACKAGED_FILES = (
    *(f"01_Documentation/{name}" for name in USER_DOC_SOURCES.values()),
    AZURE_GUIDE,
    SANDBOX_POLICY,
)


def copy_user_documentation(destination: Path, *, source: Path | None = None) -> None:
    """
    Copy only the curated end-user guides into a portable distribution.
    destination: Documentation directory inside the staged package.
    source: Guide source directory; defaults to repository user documentation.
    Raises RuntimeError: A required guide is missing or linked.
    Note: Additional source files are ignored; internal material never joins by default.
    """
    source = source or REPO / "01_Documentation"
    guides = {name: source / filename for name, filename in USER_DOC_SOURCES.items()}
    if (
        source.is_symlink()
        or not source.is_dir()
        or any(path.is_symlink() or not path.is_file() for path in guides.values())
    ):
        raise RuntimeError("required portable user guide missing or linked")
    destination.mkdir()
    for name, path in guides.items():
        shutil.copy2(path, destination / name)


def copy_launcher_files(destination: Path, system: str) -> None:
    """
    Copy the start files of one system; only the Linux package gets the server command.
    destination: Top folder of the staged package.
    system: "windows" or "linux".
    """
    templates = REPO / "02_Tools/package/launcher_templates"
    foreign = {".pth", ".sh" if system == "windows" else ".cmd"}
    for source in templates.iterdir():
        if source.is_file() and source.suffix not in foreign:
            shutil.copy2(source, destination / source.name)
            if source.suffix == ".sh":
                (destination / source.name).chmod(0o755)
    if system == "linux":
        shutil.copytree(templates / "adore_server", destination / "adore_server",
                        ignore=shutil.ignore_patterns("__pycache__"))


def run(argv: list[str], cwd: Path) -> str:
    """
    Run a build command with a thirty-minute upper bound.
    argv: Build command and argument vector.
    cwd: Working directory.
    Returns: Captured standard output.
    Raises subprocess.SubprocessError: The command fails or exceeds its limit.
    """
    result = subprocess.run(
        argv, cwd=cwd, check=True, text=True, stdout=subprocess.PIPE, timeout=1800
    )
    return result.stdout


def package_manifest(
    *,
    version: str,
    system: str,
    runtime_mode: str,
    revision: SourceRevision,
    native_tools: dict,
    lock: bytes,
    files: dict[str, str],
) -> dict:
    """
    Describe one package: its version, source commit, host and file checksums.
    revision: Checked commit; dirty means that uncommitted changes are included.
    lock: Content of the dependency lock.
    files: SHA-256 of every packaged file by its path in the package.
    Returns: Content of manifest.json.
    """
    return {
        "schema": 1,
        "version": version,
        "commit": revision.commit,
        "dirty": revision.dirty,
        "system": system,
        "architecture": "x64",
        "external_forge_tools": {
            "github": ["gh"],
            "gitlab": ["glab"],
            "gitea": ["tea"],
            "azure_devops": ["az", "azure-devops (official az extension; Services only)"],
        },
        "python_version": PYTHON_VERSION,
        "runtime_delivery": runtime_mode,
        "native_tools": native_tools,
        "python_source": "https://github.com/astral-sh/python-build-standalone",
        "lock_sha256": hashlib.sha256(lock).hexdigest(),
        "files": files,
    }


def main(argv: list[str] | None = None) -> int:
    """
    Build one host-matched ZIP or TAR.GZ without changing host Python.
    argv: Optional command arguments.
    Returns: Zero after verification and complete archive publication.
    Raises RuntimeError: Runtime layout or resource limits are invalid.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runtime-mode",
        choices=("offline", "online"),
        default="offline",
        help="offline bundles Node/Pi; online installs Pi later with host Node/npm",
    )
    parser.add_argument(
        "--use-existing-web-assets",
        action="store_true",
        help="use the already built, fingerprint-verified frontend",
    )
    parser.add_argument(
        "--allow-dirty",
        action="store_true",
        help="package uncommitted source changes and mark the build as dirty",
    )
    options = parser.parse_args(argv)
    system = platform.system().lower()
    if system not in {"windows", "linux"} or platform.machine().lower() not in {"amd64", "x86_64"}:
        parser.error("build on native Windows or Linux x64")
    output = (REPO / "07_Delivery").resolve()
    uv = shutil.which("uv")
    if not uv:
        parser.error("uv is required on the build host")
    software = REPO / "04_Software"
    revision = read_source_revision(REPO, PACKAGED_FILES, allow_dirty=options.allow_dirty)
    if not options.use_existing_web_assets:
        print(run([sys.executable, str(REPO / "02_Tools/build/build_web_assets.py")], REPO).strip())
        # A bundle that differs from the committed one is an uncommitted change too.
        revision = read_source_revision(REPO, PACKAGED_FILES, allow_dirty=options.allow_dirty)
    for checker in ("check_release_notes.py",):
        print(
            run(
                [sys.executable, str(REPO / "02_Tools/package/release_checks" / checker)], REPO
            ).strip()
        )
    from release_checks.stamp_web_assets import STAMP, fingerprint

    static = software / "adore/web/static"
    if json.loads((static / STAMP).read_text(encoding="utf-8")) != fingerprint(REPO, static):
        raise RuntimeError("web assets do not match current sources; build them before packaging")
    command = [
        sys.executable,
        str(REPO / "02_Tools/package/release_checks/check_release_consistency.py"),
    ]
    if options.use_existing_web_assets:
        command.append("--use-existing-web-assets")
    print(run(command, REPO).strip())
    sys.path.insert(0, str(software))
    with (software / "pyproject.toml").open("rb") as handle:
        version = tomllib.load(handle)["project"]["version"]
    static = software / "adore/web/static"
    if not (static / "index.html").is_file() or not (static / "LICENSE.txt").is_file():
        parser.error("build the web assets first (04_Software/web: npm ci; npm run build)")
    output.mkdir(parents=True, exist_ok=True)
    name = f"adore-{version}-{options.runtime_mode}-{system}-x64"
    suffix = ".zip" if system == "windows" else ".tar.gz"
    archive = output / (name + suffix)
    with tempfile.TemporaryDirectory(prefix="adore-portable-") as temporary:
        work = Path(temporary)
        bundle = work / name
        bundle.mkdir()
        managed = work / "managed"
        print(f"Preparing CPython {PYTHON_VERSION} for {system}/x64", flush=True)
        run(
            [
                uv,
                "python",
                "install",
                PYTHON_VERSION,
                "--install-dir",
                str(managed),
                "--no-bin",
                "--no-registry",
                "--no-progress",
            ],
            REPO,
        )
        roots = sorted({path.resolve() for path in managed.glob("cpython-*") if path.is_dir()})
        if len(roots) != 1:
            raise RuntimeError("expected exactly one managed CPython distribution")
        runtime = bundle / "python"
        shutil.copytree(
            roots[0],
            runtime,
            symlinks=False,
            ignore=shutil.ignore_patterns(
                "__pycache__",
                "*.pyc",
                "*.pyo",
                "test",
                "tests",
                "idlelib",
                "turtledemo",
                "tkinter",
                "tcl",
                "include",
            ),
        )
        interpreter = runtime / ("python.exe" if system == "windows" else "bin/python3.12")
        wheels = work / "wheels"
        run(
            [
                uv,
                "build",
                "--wheel",
                "--python",
                str(interpreter),
                "--out-dir",
                str(wheels),
                str(software),
            ],
            REPO,
        )
        requirements = work / "requirements.txt"
        requirements.write_text(
            run(
                [
                    uv,
                    "export",
                    "--frozen",
                    "--extra",
                    "web",
                    "--no-dev",
                    "--no-emit-project",
                    "--format",
                    "requirements-txt",
                ],
                software,
            ),
            encoding="utf-8",
        )
        (wheel,) = wheels.glob("adore-*.whl")
        install = [
            uv, "pip", "install", "--python", str(interpreter), "--system",
            "--break-system-packages", "--no-deps", "--no-build", "--link-mode", "copy",
        ]
        # Dependencies must match the hashes recorded in uv.lock: a file served
        # under the same version by a replaced index is refused, not shipped.
        run([*install, "--require-hashes", "-r", str(requirements)], REPO)
        # The project wheel was built from this checkout a moment ago and has no
        # recorded hash, so it is installed on its own.
        run([*install, str(wheel)], REPO)
        # Console-script shebangs point into build staging. Public wrappers use -m.
        scripts = runtime / ("Scripts" if system == "windows" else "bin")
        if scripts.exists():
            for entry in scripts.iterdir():
                if system == "linux" and re.fullmatch(r"python(?:3(?:\.12)?)?", entry.name):
                    continue
                if entry.is_dir():
                    shutil.rmtree(entry)
                else:
                    entry.unlink()
        for metadata in runtime.rglob("direct_url.json"):
            metadata.unlink()
        site_packages = Path(
            run(
                [
                    str(interpreter),
                    "-I",
                    "-B",
                    "-c",
                    'import sysconfig; print(sysconfig.get_path("purelib"))',
                ],
                bundle,
            ).strip()
        )
        if not site_packages.resolve().is_relative_to(runtime.resolve()):
            raise RuntimeError("bundled Python site-packages escaped its runtime")
        marker = (REPO / "02_Tools/package/launcher_templates/adore_portable.pth").read_text()
        (site_packages / "adore_portable.pth").write_text(
            marker.replace(
                "sys._adore_offline_delivery = True",
                f"sys._adore_offline_delivery = {options.runtime_mode == 'offline'}",
            ),
            encoding="utf-8",
        )
        native_tools = (
            prepare_native_tools(site_packages / "adore/_native_tools", work, system)
            if options.runtime_mode == "offline"
            else {}
        )
        for cache in list(runtime.rglob("__pycache__")):
            shutil.rmtree(cache)
        for cache in list(runtime.rglob("*.pyc")) + list(runtime.rglob("*.pyo")):
            cache.unlink()
        # Python loads a few bootstrap modules before processing .pth files.
        # Stable hash-based caches keep even isolated child startup read-only
        # after ZIP/TAR timestamps change, with no build-path code filenames.
        run(
            [
                str(interpreter),
                "-I",
                "-B",
                "-m",
                "compileall",
                "-q",
                "-x",
                r"[/\\]_native_tools[/\\]",
                "--invalidation-mode",
                "unchecked-hash",
                "-s",
                str(runtime),
                str(runtime),
            ],
            bundle,
        )
        copy_launcher_files(bundle, system)
        shutil.copy2(REPO / "LICENSE.txt", bundle / "LICENSE.txt")
        shutil.copy2(REPO / "REUSE.toml", bundle / "REUSE.toml")
        shutil.copytree(
            REPO / "LICENSES", bundle / "LICENSES", ignore=shutil.ignore_patterns("__pycache__")
        )
        copy_user_documentation(bundle / "Documentation")
        # The policy is installed explicitly on the runtime host, including a
        # remote Linux/WSL host used by the Windows application.
        security = bundle / "ContainerSecurity"
        security.mkdir()
        shutil.copy2(REPO / SANDBOX_POLICY,
                     security / "install-container-sandbox-policy.sh")
        (security / "install-container-sandbox-policy.sh").chmod(0o755)
        # Not `name`: that holds the archive's top folder, used when the TAR is written.
        for asset in ("executor-apparmor", "executor-apparmor.license"):
            shutil.copy2(software / "adore/container_assets" / asset, security / asset)
        azure_guide = (REPO / AZURE_GUIDE).read_text(encoding="utf-8")
        (bundle / "Azure_DevOps_Services.md").write_text(
            azure_guide.replace(
                "../04_Software/config.azure-devops.example.toml",
                "config.azure-devops.example.toml",
            ),
            encoding="utf-8",
        )
        shutil.copy2(
            software / "config.azure-devops.example.toml",
            bundle / "config.azure-devops.example.toml",
        )
        files = sorted(path for path in bundle.rglob("*") if path.is_file())
        if len(files) > MAX_FILES or sum(path.stat().st_size for path in files) > MAX_BYTES:
            raise RuntimeError(
                f"portable distribution exceeds the 60000-file / 1 GiB build limit "
                f"({len(files)} files, {sum(path.stat().st_size for path in files)} bytes)"
            )
        manifest = package_manifest(
            version=version,
            system=system,
            runtime_mode=options.runtime_mode,
            revision=revision,
            native_tools=native_tools,
            lock=(software / "uv.lock").read_bytes(),
            files={
                path.relative_to(bundle).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in files
            },
        )
        # Everything is copied now; the commit must still describe the sources.
        if revision != read_source_revision(
            REPO, PACKAGED_FILES, allow_dirty=options.allow_dirty
        ):
            raise RuntimeError("the sources changed during the build; build again")
        (bundle / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        run([str(interpreter), "-I", "-B", str(bundle / "launch.py"), "--verify"], bundle)
        staged = work / archive.name
        if system == "windows":
            with zipfile.ZipFile(staged, "w", compression=zipfile.ZIP_DEFLATED) as handle:
                for path in sorted(bundle.rglob("*")):
                    if path.is_file():
                        handle.write(path, path.relative_to(work).as_posix())
        else:
            with tarfile.open(staged, "w:gz") as handle:
                handle.add(bundle, arcname=name)
        # The native build workspace may be on another volume (notably WSL).
        # Publish via a complete temporary file on the delivery volume.
        with tempfile.NamedTemporaryFile(
            prefix=archive.name + ".", suffix=".tmp", dir=output, delete=False
        ) as destination:
            publication = Path(destination.name)
            try:
                with staged.open("rb") as source:
                    shutil.copyfileobj(source, destination)
            except BaseException:
                destination.close()
                publication.unlink(missing_ok=True)
                raise
        try:
            os.replace(publication, archive)
        finally:
            publication.unlink(missing_ok=True)
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    # REUSE-IgnoreStart
    archive.with_name(archive.name + ".sha256").write_text(
        "# Copyright (c) 2026 DDP Engineering\n"
        "# This software is licensed under the PolyForm Noncommercial License 1.0.0.\n"
        "# Commercial use requires a separate commercial license.\n"
        "# See the LICENSE.txt file for full license details. "
        "SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0\n"
        f"{digest}  {archive.name}\n",
        encoding="utf-8",
        newline="\n",
    )
    # REUSE-IgnoreEnd
    print(f"Created {archive.relative_to(REPO)} ({archive.stat().st_size:,} bytes) from commit "
          f"{revision.commit}{', dirty' if revision.dirty else ''}", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(f"Packaging failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error
