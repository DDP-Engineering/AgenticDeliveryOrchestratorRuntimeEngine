#!/usr/bin/env python3
"""Offline contract checks for portable delivery trust boundaries."""

import hashlib
import importlib.util
import io
import json
import os
import socket
from pathlib import Path
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
from types import ModuleType, SimpleNamespace
import unittest
from unittest import mock
import zipfile

REPO = Path(__file__).resolve().parents[3]
WORK = Path(tempfile.gettempdir())
SPEC = importlib.util.spec_from_file_location("portable_launcher",
                                             REPO / "02_Tools/package/launcher_templates/launch.py")
LAUNCHER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(LAUNCHER)
PACKAGE_SPEC = importlib.util.spec_from_file_location("portable_packager", REPO / "02_Tools/package/create_delivery_package.py")
PACKAGER = importlib.util.module_from_spec(PACKAGE_SPEC)
PACKAGE_SPEC.loader.exec_module(PACKAGER)
from release_checks import check_release_consistency as RELEASE  # noqa: E402 - path set by the packager

BAD_COMMITS = (None, "", 7, "bd10d444", "BD10D444256AADC7CDCD59003041ED6E012E80AF", "g" * 40,
               "a" * 41, "a" * 40 + "\n")


# PUBLIC API / TESTS
class PortableDocumentation(unittest.TestCase):
    """User distributions contain a fixed practical guide set."""

    def test_packaged_guides_link_only_to_each_other(self) -> None:
        """The delivered guides must not link to documents that stay in the repository."""
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "Documentation"
            PACKAGER.copy_user_documentation(destination)
            for guide in PACKAGER.USER_DOC_FILES:
                text = (destination / guide).read_text(encoding="utf-8")
                for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
                    with self.subTest(guide=guide, target=target):
                        self.assertTrue((destination / target.split("#", 1)[0]).is_file())

    def test_only_curated_user_guides_are_copied(self) -> None:
        """Extra engineering and handoff files never enter the user documentation."""
        with tempfile.TemporaryDirectory(prefix="portable-doc-unit-", dir=WORK) as temp:
            source = Path(temp) / "source"
            source.mkdir()
            body = (REPO / "02_Tools/package/launcher_templates/README.md").read_text(encoding="utf-8")
            for name in (*PACKAGER.USER_DOC_SOURCES.values(), "Code_Style.md", "README.md"):
                (source / name).write_text(body, encoding="utf-8")
            (source / "Operator_Cheat_Sheets").mkdir()
            destination = Path(temp) / "Documentation"
            PACKAGER.copy_user_documentation(destination, source=source)
            self.assertEqual({p.name for p in destination.iterdir()}, set(PACKAGER.USER_DOC_FILES))
            self.assertEqual((destination / "README.md").read_text(encoding="utf-8"), body)

    def test_missing_guide_fails_before_copying(self) -> None:
        """Incomplete source documentation fails before staging a partial guide set."""
        with tempfile.TemporaryDirectory(prefix="portable-doc-unit-", dir=WORK) as temp:
            source = Path(temp) / "source"
            source.mkdir()
            (source / "User_Guide.md").write_text(
                (REPO / "02_Tools/package/launcher_templates/README.md").read_text(encoding="utf-8"), encoding="utf-8")
            destination = Path(temp) / "Documentation"
            with self.assertRaisesRegex(RuntimeError, "guide missing"):
                PACKAGER.copy_user_documentation(destination, source=source)
            self.assertFalse(destination.exists())

    @unittest.skipIf(sys.platform == "win32", "POSIX document-link boundary")
    def test_linked_guide_fails_before_copying(self) -> None:
        """A linked guide cannot escape the curated source boundary."""
        with tempfile.TemporaryDirectory(prefix="portable-doc-unit-", dir=WORK) as temp:
            source = Path(temp) / "source"
            source.mkdir()
            for name in PACKAGER.USER_DOC_SOURCES.values():
                (source / name).symlink_to(REPO / "02_Tools/package/launcher_templates/README.md")
            destination = Path(temp) / "Documentation"
            with self.assertRaisesRegex(RuntimeError, "guide missing or linked"):
                PACKAGER.copy_user_documentation(destination, source=source)
            self.assertFalse(destination.exists())


class SourceCommit(unittest.TestCase):
    """A package names the commit it was built from, and only a checked one."""

    def setUp(self) -> None:
        """Create a small checkout with the folders that the rule distinguishes."""
        temporary = tempfile.TemporaryDirectory(prefix="portable-source-unit-", dir=WORK)
        self.addCleanup(temporary.cleanup)
        self.outer = Path(temporary.name).resolve()
        self.repo = self.outer / "checkout"
        for name in ("LICENSES/license.txt", "04_Software/adore/cli.py",
                     "04_Software/adore/staged.py", "04_Software/adore/hidden.py",
                     "04_Software/tests/test_cli.py", "00_Planning/plan.md",
                     "01_Documentation/User_Guide.md", "01_Documentation/Code_Style.md"):
            self.write(name, "first\n")
        self.write(".gitignore", ".env\n.env.*\n__pycache__/\nThumbs.db\n")
        self.git("init", "--quiet")
        self.commit = self.commit_all()

    def git(self, *arguments: str, cwd: Path | None = None) -> str:
        """Run Git in the temporary checkout with its own identity only."""
        environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        return subprocess.run(
            ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
             "-c", "commit.gpgsign=false", *arguments], cwd=cwd or self.repo, env=environment,
            check=True, capture_output=True, text=True, timeout=60).stdout.strip()

    def commit_all(self) -> str:
        """Commit the present files and return the full commit."""
        self.git("add", "--all")
        self.git("commit", "--quiet", "--message", "state")
        return self.git("rev-parse", "HEAD")

    def write(self, name: str, text: str) -> None:
        """Write one file of the temporary checkout."""
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def read(self, **options: bool):
        """Read the revision with the packager's own list of documents."""
        return PACKAGER.read_source_revision(self.repo, PACKAGER.PACKAGED_FILES, **options)

    def test_clean_checkout_names_its_commit_in_the_manifest(self) -> None:
        """The manifest has the full commit and no dirty mark, also with --allow-dirty."""
        for allow in (False, True):
            revision = self.read(allow_dirty=allow)
            manifest = PACKAGER.package_manifest(
                version="1.2.3", system="linux", runtime_mode="online", revision=revision,
                native_tools={}, lock=b"lock", files={"a": "0" * 64})
            self.assertEqual((manifest["commit"], manifest["dirty"]), (self.commit, False))

    def assert_uncommitted(self, *names: str) -> None:
        """The build is refused naming exactly these files, and marked when allowed."""
        with self.assertRaises(RuntimeError) as refused:
            self.read()
        self.assertEqual(str(refused.exception).partition(";")[0],
                         "uncommitted source changes: " + ", ".join(sorted(names)))
        self.assertIn("--allow-dirty", str(refused.exception))
        revision = self.read(allow_dirty=True)
        self.assertEqual((revision.commit, revision.dirty), (self.commit, True))

    def test_changed_sources_are_refused_or_marked(self) -> None:
        """Changed, staged, deleted and hidden changes of committed files count."""
        self.write("04_Software/adore/staged.py", "second\n")
        self.git("add", "--all")
        self.write("04_Software/adore/cli.py", "second\n")
        self.write("01_Documentation/User_Guide.md", "second\n")
        (self.repo / "LICENSES/license.txt").unlink()
        self.git("update-index", "--assume-unchanged", "04_Software/adore/hidden.py")
        self.write("04_Software/adore/hidden.py", "second\n")
        self.assert_uncommitted(
            "04_Software/adore/staged.py", "04_Software/adore/cli.py",
            "01_Documentation/User_Guide.md", "LICENSES/license.txt",
            "04_Software/adore/hidden.py")

    def test_new_files_are_refused_or_marked(self) -> None:
        """New files count, also when an ignore file that the wheel build does not know names them."""
        names = ("04_Software/adore/new module.py", "uv.toml", "08_New/file.txt",
                 "LICENSES/Thumbs.db", "04_Software/web/.env.local", "04_Software/adore/private.py",
                 "04_Software/adore/THUMBS.DB", "04_Software/adore/cache/.gitignore",
                 "04_Software/adore/cache/tool.py")
        for name in names:
            self.write(name, "*\n" if name.endswith(".gitignore") else "new\n")
        (self.repo / ".git/info").mkdir(exist_ok=True)
        (self.repo / ".git/info/exclude").write_text("private.py\n", encoding="utf-8")
        self.assert_uncommitted(*names)

    def test_files_that_never_enter_a_package_do_not_count(self) -> None:
        """Planning, tests, other documents, tool folders and caches need no --allow-dirty."""
        for name in ("00_Planning/plan.md", "00_Planning/new.md", "04_Software/tests/test_cli.py",
                     "01_Documentation/Code_Style.md", ".tool/settings.json", ".env",
                     "07_Delivery/old.zip", "LICENSES/__pycache__/x.pyc", "AGENTS.md",
                     "04_Software/ruff.toml", "02_Tools/package/verify_delivery_package.py"):
            self.write(name, "second\n")
        self.git("init", "--quiet", str(self.repo / ".tool/nested"))
        self.assertEqual((self.read().commit, self.read().dirty), (self.commit, False))

    def test_only_the_own_checkout_can_name_the_commit(self) -> None:
        """A copy without Git data is refused, also inside another repository."""
        copy = self.repo / "copy"
        copy.mkdir()
        with self.assertRaisesRegex(RuntimeError, "git clone"):
            PACKAGER.read_source_revision(copy, PACKAGER.PACKAGED_FILES, allow_dirty=True)
        with mock.patch.dict(os.environ, {"GIT_DIR": str(self.repo / ".git"),
                                          "GIT_WORK_TREE": str(self.outer)}), \
                self.assertRaisesRegex(RuntimeError, "git clone"):
            PACKAGER.read_source_revision(self.outer, PACKAGER.PACKAGED_FILES, allow_dirty=True)
        empty = self.outer / "empty"
        empty.mkdir()
        self.git("init", "--quiet", cwd=empty)
        with self.assertRaisesRegex(RuntimeError, "git clone"):
            PACKAGER.read_source_revision(empty, PACKAGER.PACKAGED_FILES, allow_dirty=True)

    def test_packager_checks_the_source_before_any_build_step(self) -> None:
        """The command itself refuses a changed checkout and starts nothing."""
        self.write("04_Software/adore/cli.py", "second\n")
        with mock.patch.object(PACKAGER, "REPO", self.repo), \
                mock.patch.object(PACKAGER.shutil, "which", return_value="uv"), \
                mock.patch.object(PACKAGER, "run") as build, \
                self.assertRaisesRegex(RuntimeError, "04_Software/adore/cli.py"):
            PACKAGER.main(["--use-existing-web-assets"])
        build.assert_not_called()


class ArchiveContract(unittest.TestCase):
    """The check of a finished archive requires its source commit and the files of its system."""

    def check(self, system: str, changes: dict) -> list[str]:
        """Check a minimal archive; a change to None removes the field."""
        manifest = {"schema": 1, "version": RELEASE.EXPECTED_VERSION, "commit": "a" * 40,
                    "dirty": False, "system": system, "architecture": "x64",
                    "runtime_delivery": "offline",
                    "files": dict.fromkeys(RELEASE.SERVER_FILES if system == "linux" else (),
                                           "0" * 64), **changes}
        name = f"adore-{RELEASE.EXPECTED_VERSION}-offline-{system}-x64"
        with tempfile.TemporaryDirectory(prefix="portable-unit-", dir=WORK) as temporary:
            data = json.dumps({key: value for key, value in manifest.items()
                               if value is not None}).encode()
            if system == "windows":
                archive = Path(temporary) / f"{name}.zip"
                with zipfile.ZipFile(archive, "w") as handle:
                    handle.writestr(f"{name}/manifest.json", data)
            else:
                archive = Path(temporary) / f"{name}.tar.gz"
                with tarfile.open(archive, "w:gz") as handle:
                    member = tarfile.TarInfo(f"{name}/manifest.json")
                    member.size = len(data)
                    handle.addfile(member, io.BytesIO(data))
            return RELEASE.check_package(archive)

    def test_missing_or_malformed_commit_is_refused(self) -> None:
        """A valid commit passes, clean or dirty; everything else is named."""
        for system in ("windows", "linux"):
            for dirty in (False, True):
                self.assertEqual(self.check(system, {"dirty": dirty}), [])
            for changes in [{"commit": value} for value in BAD_COMMITS] + [
                    {"dirty": value} for value in (None, 0, "false")]:
                with self.subTest(system=system, changes=changes):
                    issues = self.check(system, changes)
                    self.assertEqual(len(issues), 1)
                    self.assertIn("source commit", issues[0])

    def test_server_command_belongs_only_to_the_linux_package(self) -> None:
        """A missing part, a leftover and any part in the Windows package are named."""
        complete = dict.fromkeys(RELEASE.SERVER_FILES, "0" * 64)
        for name in sorted(RELEASE.SERVER_FILES):
            with self.subTest(name=name):
                (missing,) = self.check("linux", {"files": {
                    key: value for key, value in complete.items() if key != name}})
                self.assertIn(name, missing)
                (unexpected,) = self.check("windows", {"files": {name: "0" * 64}})
                self.assertIn(name, unexpected)
        (leftover,) = self.check("linux", {"files": {**complete, "adore_server/old.py": "0" * 64}})
        self.assertIn("adore_server/old.py", leftover)

    def test_packager_copies_the_server_command_only_for_linux(self) -> None:
        """The copied start files are exactly those of the system, without caches."""
        for system, expected in (("linux", RELEASE.SERVER_FILES), ("windows", set())):
            with self.subTest(system=system), tempfile.TemporaryDirectory() as temporary:
                PACKAGER.copy_launcher_files(Path(temporary), system)
                files = {path.relative_to(temporary).as_posix()
                         for path in Path(temporary).rglob("*") if path.is_file()}
                self.assertEqual({name for name in files if "server" in name}, expected)
                self.assertIn("launch.py", files)
                self.assertEqual("Start-ADORE.cmd" in files, system == "windows")
                self.assertEqual("start-adore.sh" in files, system == "linux")


class PortableDelivery(unittest.TestCase):
    """Verify media contracts without depending on packaging libraries."""

    def setUp(self) -> None:
        """Create tiny delivery media inside the delivery output tree."""
        self.temporary = tempfile.TemporaryDirectory(prefix="portable-unit-",
                                                      dir=WORK)
        self.addCleanup(self.temporary.cleanup)
        self.bundle = Path(self.temporary.name)
        self.payload = self.bundle / "payload.txt"
        self.payload.write_bytes(b"content")
        self.manifest = {
            "runtime_delivery": "offline",
            "native_tools": {"node": "22.23.4", "pi": "1.11.0", "web": "0.46.0",
                             "fd": "10.5.1", "rg": "15.2.0"},
            "schema": 1, "version": "0.15.0", "architecture": "x64",
            "commit": "a" * 40, "dirty": False,
            "system": platform.system().lower(), "python_version": platform.python_version(),
            "files": {"payload.txt": hashlib.sha256(b"content").hexdigest()},
        }
        self.write_manifest()

    def write_manifest(self) -> None:
        """Materialize the supplied external manifest, including bad values."""
        (self.bundle / "manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")

    def test_complete_inventory_verifies(self) -> None:
        """A complete, host-matched manifest returns the recorded release."""
        self.assertEqual(LAUNCHER.verify(self.bundle)["version"], "0.15.0")

    def test_corrupt_missing_and_unlisted_files_fail_closed(self) -> None:
        """Media corruption, absence and unlisted files are explicit errors."""
        self.payload.write_bytes(b"changed")
        with self.assertRaises(LAUNCHER.DeliveryError):
            LAUNCHER.verify(self.bundle)
        self.payload.unlink()
        with self.assertRaises(LAUNCHER.DeliveryError):
            LAUNCHER.verify(self.bundle)
        self.payload.write_bytes(b"content")
        (self.bundle / "unlisted.txt").write_bytes(b"extra")
        with self.assertRaises(LAUNCHER.DeliveryError):
            LAUNCHER.verify(self.bundle)

    def test_invalid_manifest_and_host_fail_closed(self) -> None:
        """Corrupt schema, inventory and host metadata never start a service."""
        for field, value in (("schema", True), ("schema", 99), ("system", "other"),
                             ("architecture", "arm64"), ("python_version", "0.0.0"),
                             ("files", []), ("files", {})):
            with self.subTest(field=field, value=value):
                original = self.manifest[field]
                self.manifest[field] = value
                self.write_manifest()
                with self.assertRaises(LAUNCHER.DeliveryError):
                    LAUNCHER.verify(self.bundle)
                self.manifest[field] = original
        (self.bundle / "manifest.json").write_bytes(b"{truncated")
        with self.assertRaises(LAUNCHER.DeliveryError):
            LAUNCHER.verify(self.bundle)

    def test_package_check_requires_a_valid_source_commit(self) -> None:
        """The explicit check refuses a manifest that does not name its source."""
        self.manifest["dirty"] = True
        self.write_manifest()
        self.assertIs(LAUNCHER.verify(self.bundle)["dirty"], True)
        for field, values in (("commit", BAD_COMMITS), ("dirty", (None, 0, "false"))):
            original = self.manifest[field]
            for value in values:
                with self.subTest(field=field, value=value):
                    self.manifest[field] = value
                    self.write_manifest()
                    with self.assertRaisesRegex(LAUNCHER.DeliveryError, "source commit"):
                        LAUNCHER.verify(self.bundle)
            del self.manifest[field]
            self.write_manifest()
            with self.subTest(missing=field), \
                    self.assertRaisesRegex(LAUNCHER.DeliveryError, "source commit"):
                LAUNCHER.verify(self.bundle)
            self.manifest[field] = original

    def test_manifest_paths_cannot_escape_bundle(self) -> None:
        """External paths, traversal and malformed digests are refused."""
        for name in ("../outside", "/absolute", "C:/absolute", "a\\b", "a/./b", "a//b"):
            with self.subTest(path=name):
                self.manifest["files"] = {name: "0" * 64}
                self.write_manifest()
                with self.assertRaises(LAUNCHER.DeliveryError):
                    LAUNCHER.verify(self.bundle)
        self.manifest["files"] = {"payload.txt": "invalid"}
        self.write_manifest()
        with self.assertRaises(LAUNCHER.DeliveryError):
            LAUNCHER.verify(self.bundle)

    def test_invalid_launcher_arguments_fail_before_media_access(self) -> None:
        """Invalid external limits fail before package or user-state access."""
        for arguments in (("--port", "0"), ("--startup-timeout", "999"),
                          ("--restart-limit", "-1"), ("--service", "worker")):
            result = subprocess.run([sys.executable, str(REPO / "02_Tools/package/launcher_templates/launch.py"),
                                     *arguments], capture_output=True, timeout=10, check=False)
            self.assertEqual(result.returncode, 2)

    def test_packager_rejects_output_outside_delivery(self) -> None:
        """An output escape is rejected before network or build operations."""
        result = subprocess.run([sys.executable, str(REPO / "02_Tools/package/create_delivery_package.py"),
                                 "--output", "02_Tools/invalid-output"],
                                capture_output=True, text=True, timeout=10, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn("unrecognized arguments", result.stderr)

    def test_failed_service_pairs_exhaust_the_explicit_restart_limit(self) -> None:
        """Public startup stops after two failed pairs with restart limit one."""
        root_module = ModuleType("adore")
        root_module.__version__ = self.manifest["version"]
        profile_module = ModuleType("adore.profiles")
        profile_module.adore_home = lambda: self.bundle
        process_module = ModuleType("adore.web.processes")
        process_module.child_environment = lambda env: dict(env)
        created = []
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            test_port = probe.getsockname()[1]

        def spawn(*_args, **_kwargs):
            """Simulate failed external processes without starting any CLI."""
            child = SimpleNamespace(stdout=io.StringIO(), poll=lambda: 1,
                                    wait=lambda **_kwargs: 1)
            created.append(child)
            return child

        with tempfile.TemporaryDirectory(prefix="portable-unit-",
                                          dir=WORK) as home, \
                mock.patch.dict(sys.modules, {"adore": root_module,
                                               "adore.profiles": profile_module,
                                               "adore.web.processes": process_module}), \
                mock.patch.object(LAUNCHER, "read_manifest", return_value=self.manifest), \
                mock.patch.object(LAUNCHER.signal, "signal"), \
                mock.patch.object(LAUNCHER.subprocess, "Popen", side_effect=spawn):
            original_handlers = set(LAUNCHER.LOG.handlers)
            try:
                with self.assertRaisesRegex(LAUNCHER.DeliveryError, "could not stay running"):
                    LAUNCHER.main(["--home", home, "--no-browser", "--restart-limit", "1",
                                   "--port", str(test_port)])
                self.assertEqual(len(created), 4)
                self.assertFalse((Path(home) / ".launcher.json").exists())
            finally:
                # The CLI process normally owns these handlers until exit. This
                # in-process test must release its file before Windows cleanup.
                for handler in set(LAUNCHER.LOG.handlers) - original_handlers:
                    LAUNCHER.LOG.removeHandler(handler)
                    handler.close()

    @unittest.skipIf(sys.platform == "win32", "POSIX symlink trust-boundary case")
    def test_media_links_are_refused(self) -> None:
        """A linked payload is rejected even when its bytes match the manifest."""
        target = self.bundle / "target.txt"
        self.payload.rename(target)
        self.payload.symlink_to(target)
        with self.assertRaises(LAUNCHER.DeliveryError):
            LAUNCHER.verify(self.bundle)


if __name__ == "__main__":
    unittest.main()
