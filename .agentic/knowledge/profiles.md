# Runtime-project profiles

## Routing

Use this page for ADORE home, named project profiles, active-profile
resolution and profile metadata. Start at `04_Software/adore/profiles.py`;
verify with `04_Software/tests/test_profiles.py`. Web grants and archived
project state belong to `web-interface.md`.

## Purpose and boundaries

`04_Software/adore/profiles.py` lets a single ADORE installation serve several
projects without mixing their configuration, active pointer, run state, or
metrics.

## Public interface

`adore_home()` resolves the cross-platform home. `validate_display_name()` and `validate_profile_id()` provide typed web identity
validation. `ProfileStore.id_availability()` is advisory and rejects corrupt or
duplicate identities and case-folded complete/incomplete filesystem ownership.
`ProfileStore` owns profile
creation, load/save/list, touch, rename/delete, and active-profile operations.
`resolve_config_path()` has one stable precedence: explicit `-c` path, named
profile, active profile, then `./config.toml`. `ProfileError` distinguishes a
missing/corrupt profile from a usable empty store.

## Invariants

Each profile is `<home>/profiles/<name>/` with `config.toml` and a
non-secret `profile.json`; `active_profile` is a one-line pointer. Profile
state defaults beneath that profile so run data and statistics stay isolated.
Writes are atomic, corrupt metadata fails closed and is reported, and deletion
clears a matching active pointer. The store deliberately persists metadata
only, never credentials or `.env` values.
Metadata replacement uses a unique temporary file and bounded Windows sharing
retries. A persistent error preserves the previous metadata file. Reads recognize
winerror5/32/33 and errnoEACCES without winerror over five attempts/185ms scheduled
delay; persistent denial and malformed/missing data still fail closed. Immutable
lookup loads every candidate once, propagates read failures rather than skipping
profiles, rejects duplicates and returns None only when the requested ID is absent.
Discovery/stat I/O failures propagate as typed profile errors.
The schema, save timestamps and display-list behavior stay unchanged. Focused proof
is test_profiles.py and test_web_profile_visibility.py, including retained HTTP503
storage errors, genuine deleted-project404 and non-admin operation concealment.
Each profile has an immutable 32-hex `project_id` distinct from its directory
label: `create()` assigns a random one and `save()` requires one.
`create(overwrite=True)` (`adore init --force`) keeps a readable profile's
`project_id` and, unless given, `created_at`, `last_used_at`, `use_count`,
`archived` and `display_name` (`_KEPT_ON_OVERWRITE`), so `repository-auth.json`
and consumption history stay bound; only an unreadable profile gets a new ID.
`resolve(reference)` reads a 32-hex reference as a project ID first and any other
as a name, so a 32-character name is never mistaken for an ID; two matches raise
`AmbiguousProfileError`. Metadata is written atomically with LF line endings. A rename
persists that ID, while a malformed ID fails closed. A `profile.json` with
unknown or missing keys was written by another ADORE build and is refused with
"delete or fix that file"; nothing derives a substitute ID or fills defaults.

`display_name` is a validated 1–120 character trimmed Unicode human label, with
no control/format characters. A profile saved without one stores `name`.
Display edits retain directory, immutable ID, paths and web ownership. Web IDs
use portable lowercase ASCII syntax with route/device/32-hex aliases reserved.
Guided `setup-check` and `setup-create`, plus portable `transfer-source`,
`transfer-preview`, `transfer-check` and `transfer-create`, belong to the reserved
route set; `test_web_transfer.py` proves the portable route boundary.

## Key behaviors

- `REQ-DATA-d893df33` - display labels retain stable operational identity.
- `REQ-FUNC-e8e0e304` - typed portable advisory ID checks.

- `REQ-FUNC-db248962` - deterministic config-path precedence and corrupt-profile rejection.
- `REQ-FUNC-41265a32` - atomic profile metadata and active-pointer consistency.

## Files

This standard-library component uses `adore.util` and the package version.
`04_Software/tests/test_profiles.py` covers home resolution, CRUD, active
pointer consistency, resolution precedence, corrupt metadata, and strict stored-field
validation offline.

Public display/ID boundary coverage also lives in `test_web_enrollment.py`
(`REQ-DATA-d893df33`, `REQ-FUNC-e8e0e304`).
