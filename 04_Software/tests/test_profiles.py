"""Tests for the runtime-project profile store (config home, CRUD, active"""

from __future__ import annotations

import errno
import json
from pathlib import Path

from adore.profiles import (
    ProfileError,
    ProfileStore,
    _home_for,
    adore_home,
    resolve_config_path,
)
import pytest

FIXED_NOW = "2026-07-05T00:00:00Z"


def _store(tmp_path: Path) -> ProfileStore:
    """
    A store rooted in a tmp ADORE home with a fixed clock.
    tmp_path: pytest tmp dir.
    Returns: The ProfileStore.
    """
    return ProfileStore(tmp_path / "home", now=lambda: FIXED_NOW)


# PUBLIC API / TESTS - config home resolution


def test_home_override_wins_on_any_os(tmp_path: Path) -> None:
    """ADORE_HOME overrides the OS-native location on both platforms."""
    env = {"ADORE_HOME": str(tmp_path / "custom"), "APPDATA": "ignored"}
    assert _home_for("nt", env) == tmp_path / "custom"
    assert _home_for("posix", env) == tmp_path / "custom"


def test_home_windows_uses_appdata_then_localappdata(tmp_path: Path) -> None:
    """
    On Windows the home is %APPDATA%\\adore, falling back to
             %LOCALAPPDATA%\\adore.
    """
    assert _home_for("nt", {"APPDATA": str(tmp_path / "roaming")}) == (
        tmp_path / "roaming" / "adore"
    )
    assert _home_for("nt", {"LOCALAPPDATA": str(tmp_path / "local")}) == (
        tmp_path / "local" / "adore"
    )


def test_home_posix_uses_xdg_then_default(tmp_path: Path) -> None:
    """On POSIX the home is $XDG_CONFIG_HOME/adore, or ~/.config/adore."""
    assert _home_for("posix", {"XDG_CONFIG_HOME": str(tmp_path / "xdg")}) == (
        tmp_path / "xdg" / "adore"
    )
    assert _home_for("posix", {}) == Path.home() / ".config" / "adore"


def test_adore_home_reads_env_at_call_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    The public entry point honours a live ADORE_HOME override (safe:
             no os.name patching, which would break pathlib process-wide).
    """
    monkeypatch.setenv("ADORE_HOME", str(tmp_path / "live"))
    assert adore_home() == tmp_path / "live"


# PUBLIC API / TESTS - CRUD round-trip


def test_profile_crud_round_trip(tmp_path: Path) -> None:
    """
    create -> load returns equal metadata; list is sorted; touch bumps
             the usage counters; the profile owns its state root.
    """
    store = _store(tmp_path)
    created = store.create("runtime-project", repo="g/p", platform="gitlab",
                           runtime="docker")
    assert created.created_at == FIXED_NOW and created.use_count == 0
    assert len(created.project_id) == 32
    assert store.exists("runtime-project")
    assert store.config_path("runtime-project").name == "config.toml"
    assert store.default_store_root("runtime-project").name == "state"

    loaded = store.load("runtime-project")
    assert loaded == created

    beta = store.create("beta", platform="github")
    assert beta.project_id != created.project_id
    assert [p.name for p in store.list_profiles()] == ["beta", "runtime-project"]

    touched = store.touch("runtime-project")
    assert touched.use_count == 1 and touched.last_used_at == FIXED_NOW


def test_profile_create_rejects_duplicate_without_overwrite(tmp_path: Path) -> None:
    """Re-creating an existing profile fails closed unless overwrite=True."""
    store = _store(tmp_path)
    store.create("dup")
    with pytest.raises(ProfileError):
        store.create("dup")
    store.create("dup", overwrite=True, repo="g/p2")  # allowed
    assert store.load("dup").repo == "g/p2"


def test_overwriting_a_profile_keeps_its_identity_and_history(tmp_path: Path) -> None:
    """`adore init --force` rewrites the description, never the project's identity."""
    store = _store(tmp_path)
    first = store.create("same", repo="g/p1", display_name="Same project")
    first.use_count, first.last_used_at = 7, "2026-12-01T10:00:00+00:00"
    store.save(first)
    again = store.create("same", overwrite=True, repo="g/p2")
    loaded = store.load("same")
    assert again.project_id == loaded.project_id == first.project_id
    assert loaded.created_at == first.created_at
    assert (loaded.use_count, loaded.last_used_at) == (7, "2026-12-01T10:00:00+00:00")
    assert loaded.display_name == "Same project" and loaded.repo == "g/p2"


def test_creating_a_profile_keeps_explicit_lifecycle_fields(tmp_path: Path) -> None:
    """A new profile takes the fields it is given, including archived state."""
    store = _store(tmp_path)
    assert store.create("fresh", archived=True).archived
    assert store.load("fresh").archived
    assert store.create("fresh", overwrite=True, archived=False).archived is False


def test_overwriting_an_unreadable_profile_starts_a_new_identity(tmp_path: Path) -> None:
    """A corrupt profile.json cannot lend its identity; --force repairs it."""
    store = _store(tmp_path)
    store.create("broken")
    store.profile_dir("broken").joinpath("profile.json").write_bytes(b"{")
    repaired = store.create("broken", overwrite=True, repo="g/p3")
    assert store.load("broken").project_id == repaired.project_id


@pytest.mark.parametrize(
    "winerror, failures, recovered", [(5, 2, True), (32, 6, False), (None, 1, False)],
)
def test_profile_save_keeps_metadata_atomic_during_sharing_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, winerror, failures, recovered,
) -> None:
    """Recover transient Windows locks and retain prior metadata on refusal."""
    store = _store(tmp_path)
    profile = store.create("shared", description="Before")
    path = store.profile_dir(profile.name) / "profile.json"
    original = path.read_bytes()
    replace = Path.replace
    attempts = 0

    def sharing_error(source, target):
        """Deny replacements while checking that the original stays readable."""
        nonlocal attempts
        assert target == path
        assert path.read_bytes() == original
        attempts += 1
        if attempts <= failures:
            error = PermissionError("simulated file sharing error")
            error.winerror = winerror
            raise error
        return replace(source, target)

    monkeypatch.setattr(Path, "replace", sharing_error)
    profile.description = "After"
    if recovered:
        store.save(profile)
        assert attempts == failures + 1 and store.load(profile.name) == profile
    else:
        with pytest.raises(PermissionError):
            store.save(profile)
        assert attempts == failures and path.read_bytes() == original
    assert list(path.parent.glob("*.tmp")) == []


def test_profile_rename_and_delete(tmp_path: Path) -> None:
    """
    rename moves the directory and keeps identity; delete removes it
             (idempotent) and both keep the active pointer consistent.
    """
    store = _store(tmp_path)
    original = store.create("old", repo="g/p")
    store.set_active("old")

    store.rename("old", "new")
    assert not store.exists("old") and store.exists("new")
    assert store.load("new").name == "new"      # metadata name follows the dir
    assert store.load("new").project_id == original.project_id
    assert store.get_active() == "new"          # active pointer repointed

    store.delete("new")
    assert not store.exists("new")
    assert store.get_active() is None           # active cleared on delete
    store.delete("new")                         # idempotent, no raise


def test_profile_rename_rejects_missing_or_colliding(tmp_path: Path) -> None:
    """rename fails closed for an unknown source or an existing target."""
    store = _store(tmp_path)
    store.create("a")
    store.create("b")
    with pytest.raises(ProfileError):
        store.rename("ghost", "c")   # source missing
    with pytest.raises(ProfileError):
        store.rename("a", "b")       # target exists


# PUBLIC API / TESTS - active pointer


def test_active_pointer_lifecycle(tmp_path: Path) -> None:
    """set/get/clear the active profile; setting an unknown one fails."""
    store = _store(tmp_path)
    assert store.get_active() is None
    store.create("proj")
    store.set_active("proj")
    assert store.get_active() == "proj"
    store.clear_active()
    assert store.get_active() is None
    with pytest.raises(ProfileError):
        store.set_active("nope")


# PUBLIC API / TESTS - config-path resolution order (decision D3)


def test_resolve_config_path_precedence(tmp_path: Path) -> None:
    """
    Explicit -c wins over --profile wins over the active pointer wins
             over the local ./config.toml; an unknown --profile fails closed;
             a stale active pointer falls through to the default.
    """
    store = _store(tmp_path)
    store.create("proj")

    # explicit file beats everything
    path, used = resolve_config_path("custom.toml", "proj", store=store)
    assert path == Path("custom.toml") and used is None

    # named profile
    path, used = resolve_config_path(None, "proj", store=store)
    assert path == store.config_path("proj") and used == "proj"

    # unknown named profile fails closed
    with pytest.raises(ProfileError):
        resolve_config_path(None, "ghost", store=store)

    # active pointer
    store.set_active("proj")
    path, used = resolve_config_path(None, None, store=store)
    assert path == store.config_path("proj") and used == "proj"

    # local default when nothing is set
    store.clear_active()
    path, used = resolve_config_path(None, None, store=store)
    assert path == Path("config.toml") and used is None


# PUBLIC API / TESTS - fail-closed on corrupt metadata


def test_corrupt_profile_json_fails_closed(tmp_path: Path) -> None:
    """
    A corrupt profile.json raises ProfileError on load and is reported
             by invalid_profiles() while list_profiles() skips it (never a
             silent reinitialize).
    """
    store = _store(tmp_path)
    store.create("good", repo="g/p")
    bad_dir = store.profile_dir("bad")
    bad_dir.mkdir(parents=True)
    (bad_dir / "profile.json").write_text("{not json", encoding="utf-8")

    with pytest.raises(ProfileError):
        store.load("bad")
    assert store.invalid_profiles() == ["bad"]
    assert [p.name for p in store.list_profiles()] == ["good"]


def test_load_missing_profile_raises(tmp_path: Path) -> None:
    """Loading a non-existent profile fails closed (distinct message)."""
    store = _store(tmp_path)
    with pytest.raises(ProfileError):
        store.load("absent")


@pytest.mark.parametrize("change", ["unknown", "missing"])
def test_profile_json_of_another_build_is_refused(tmp_path: Path, change: str) -> None:
    """An unknown or missing key means another build wrote profile.json."""
    store = _store(tmp_path)
    store.create("proj", repo="g/p")
    meta = store.profile_dir("proj") / "profile.json"
    data = json.loads(meta.read_text(encoding="utf-8"))
    if change == "unknown":
        data["future_field"] = "x"
    else:
        data.pop("display_name")
    meta.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ProfileError, match="another ADORE build"):
        store.load("proj")


def test_profile_directory_name_overrides_the_stored_name(tmp_path: Path) -> None:
    """The directory name is the profile's identity."""
    store = _store(tmp_path)
    store.create("proj", repo="g/p")
    meta = store.profile_dir("proj") / "profile.json"
    data = json.loads(meta.read_text(encoding="utf-8"))
    data["name"] = "WRONG"
    meta.write_text(json.dumps(data), encoding="utf-8")
    loaded = store.load("proj")
    assert loaded.name == "proj" and loaded.repo == "g/p"


def test_profile_identity_survives_rename_and_bad_ids_fail(tmp_path: Path) -> None:
    """The project ID is stable across renames and a corrupt ID fails closed."""
    store = _store(tmp_path)
    identity = store.create("old", repo="g/p").project_id
    store.rename("old", "new")
    assert store.load("new").project_id == identity
    stored = json.loads((store.profile_dir("new") / "profile.json").read_text(
        encoding="utf-8"))
    stored["project_id"] = "invalid"
    (store.profile_dir("new") / "profile.json").write_text(
        json.dumps(stored), encoding="utf-8")
    with pytest.raises(ProfileError, match="project ID"):
        store.load("new")


@pytest.mark.parametrize("persistent", [False, True])
@pytest.mark.parametrize("winerror", [5, 32, 33, None])
def test_profile_read_bounds_windows_sharing_contention(
    tmp_path, monkeypatch, persistent, winerror,
):
    """Retry transient metadata replacement sharing; persistent denial fails closed."""
    store = ProfileStore(tmp_path)
    expected = store.create("alpha")
    target = store.profile_dir("alpha") / "profile.json"
    original_open = Path.open
    calls = []
    delays = []

    def contended(path, *args, **kwargs):
        if path == target:
            calls.append(True)
            if persistent or len(calls) <= 2:
                error = PermissionError(errno.EACCES, "simulated metadata replacement sharing")
                if winerror is not None:
                    error.winerror = winerror
                raise error
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", contended)
    monkeypatch.setattr("adore.profiles.sleep", delays.append)
    if persistent:
        with pytest.raises(ProfileError):
            store.load("alpha")
        assert len(calls) == 5
        assert sum(delays) == pytest.approx(0.185)
    else:
        assert store.load("alpha").project_id == expected.project_id
        assert len(calls) == 3
        assert sum(delays) <= 0.185
    with original_open(target, encoding="utf-8") as stream:
        assert json.load(stream)["project_id"] == expected.project_id


@pytest.mark.parametrize("error_kind", ["permission", "unrelated", "corrupt"])
def test_identity_lookup_never_silently_omits_a_failed_read(tmp_path, monkeypatch, error_kind):
    """Return a coherent identity or typed refusal, never missing for a failed read."""
    store = ProfileStore(tmp_path)
    expected = store.create("alpha")
    target = store.profile_dir("alpha") / "profile.json"
    original_open = Path.open
    reads = 0

    def changes_after_read(path, *args, **kwargs):
        """Permit a complete read, then expose a boundary failure on any rescan."""
        nonlocal reads
        if path == target:
            reads += 1
            if reads > 1:
                if error_kind == "permission":
                    raise PermissionError(errno.EACCES, "metadata temporarily unreadable")
                if error_kind == "unrelated":
                    raise OSError(errno.EIO, "metadata read failed")
                raise json.JSONDecodeError("corrupt metadata", "{", 0)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", changes_after_read)
    monkeypatch.setattr("adore.profiles.sleep", lambda seconds: None)
    try:
        observed = store.find_by_id(expected.project_id)
    except ProfileError:
        return
    assert observed is not None and observed.project_id == expected.project_id


@pytest.mark.parametrize(
    "boundary", ["persistent", "stat_denied", "unrelated", "corrupt", "duplicate"],
)
def test_identity_lookup_fails_closed_on_bad_metadata(tmp_path, monkeypatch, boundary):
    """Persistent denial, unrelated I/O, corrupt JSON and duplicate IDs cannot disappear."""
    store = ProfileStore(tmp_path)
    expected = store.create("alpha")
    target = store.profile_dir("alpha") / "profile.json"
    original_open = Path.open
    original = target.read_bytes()
    attempts = []
    if boundary == "stat_denied":
        original_stat = Path.stat

        def denied_stat(path, *args, **kwargs):
            """A denied metadata stat cannot turn an existing identity into absence."""
            if path == target:
                raise PermissionError(errno.EACCES, "metadata stat denied")
            return original_stat(path, *args, **kwargs)

        monkeypatch.setattr(Path, "stat", denied_stat)
    elif boundary == "duplicate":
        duplicate = store.create("beta")
        duplicate.project_id = expected.project_id
        store.save(duplicate)
    elif boundary == "corrupt":
        target.write_text("{corrupt", encoding="utf-8")
    else:
        def denied(path, *args, **kwargs):
            """Keep physical bytes while refusing one metadata read boundary."""
            if path == target:
                attempts.append(True)
                if boundary == "persistent":
                    raise PermissionError(errno.EACCES, "persistent denial")
                raise OSError(errno.EIO, "unrelated failure")
            return original_open(path, *args, **kwargs)

        monkeypatch.setattr(Path, "open", denied)
        monkeypatch.setattr("adore.profiles.sleep", lambda seconds: None)
    with pytest.raises(ProfileError):
        store.find_by_id(expected.project_id)
    if boundary in ("persistent", "unrelated"):
        assert len(attempts) == (5 if boundary == "persistent" else 1)
        with original_open(target, "rb") as handle:
            assert handle.read() == original


def test_identity_lookup_distinguishes_present_unknown_and_deleted(tmp_path):
    """Resolve valid IDs exactly; absent IDs return None without recreating metadata."""
    store = ProfileStore(tmp_path)
    profile = store.create("alpha", repo="synthetic/repo")
    assert store.find_by_id(profile.project_id) == profile
    assert store.find_by_id("0" * 32) is None
    store.delete("alpha")
    assert store.find_by_id(profile.project_id) is None
    assert not store.profile_dir("alpha").exists()


@pytest.mark.parametrize("error_kind", ["permission", "unknown_windows", "corrupt", "stat"])
def test_profile_read_does_not_retry_unrelated_failures(tmp_path, monkeypatch, error_kind):
    """Retry only recognized denials; malformed bytes and other errors fail closed."""
    store = ProfileStore(tmp_path)
    store.create("alpha")
    target = store.profile_dir("alpha") / "profile.json"
    original_open = Path.open
    attempts = []
    delays = []

    def failed_read(path, *args, **kwargs):
        """Fail one metadata boundary without changing the physical file."""
        if path == target:
            attempts.append(True)
            if error_kind == "corrupt":
                raise json.JSONDecodeError("bad metadata", "{", 0)
            error = PermissionError(errno.EPERM if error_kind == "permission" else errno.EACCES,
                                    "unrelated access failure")
            if error_kind == "unknown_windows":
                error.winerror = 87
            raise error
        return original_open(path, *args, **kwargs)

    if error_kind == "stat":
        original_stat = Path.stat

        def failed_stat(path, *args, **kwargs):
            """Refuse metadata discovery with a typed I/O boundary."""
            if path == target:
                attempts.append(True)
                raise PermissionError(errno.EACCES, "stat denied")
            return original_stat(path, *args, **kwargs)

        monkeypatch.setattr(Path, "stat", failed_stat)
    monkeypatch.setattr(Path, "open", failed_read)
    monkeypatch.setattr("adore.profiles.sleep", delays.append)
    with pytest.raises(ProfileError):
        store.load("alpha")
    assert len(attempts) == 1 and delays == []


@pytest.mark.parametrize("identity", [None, "not-an-id", "F" * 32, 17])
def test_identity_lookup_rejects_malformed_requested_ids(tmp_path, identity):
    """An invalid external identity is refused without recreating profile storage."""
    store = ProfileStore(tmp_path)
    with pytest.raises(ProfileError, match="invalid project ID"):
        store.find_by_id(identity)
    assert not store.profiles_dir.exists()


@pytest.mark.parametrize("name", ["../../x", "a/b", "a" + chr(92) + "b", "..", "c:evil", " "])
def test_profile_names_that_are_paths_are_refused(tmp_path: Path, name: str) -> None:
    """A name is one directory under the profiles folder, never a path out of it."""
    store = _store(tmp_path)
    with pytest.raises(ProfileError, match="plain name"):
        store.create(name)
    store.create("alpha")
    with pytest.raises(ProfileError, match="plain name"):
        store.rename("alpha", name)
    assert [entry.name for entry in store.profiles_dir.iterdir()] == ["alpha"]


def test_profile_metadata_is_written_with_lf_line_endings(tmp_path: Path) -> None:
    """The same metadata bytes on every host, so diffs and digests agree."""
    store = _store(tmp_path)
    store.create("lf")
    raw = (store.profiles_dir / "lf" / "profile.json").read_bytes()
    assert b"\n" in raw and b"\r\n" not in raw
