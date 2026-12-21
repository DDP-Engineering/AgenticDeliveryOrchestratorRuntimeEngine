# Doctor

## Routing

For read-only host readiness and CLI authentication, start at
`04_Software/adore/doctor.py` and `04_Software/tests/test_doctor.py`.
Portable tea metadata and protected project credentials belong to
repository-auth.md; web permission and persisted evidence belong to web-interface.md.

## Purpose and boundaries

Provides injectable host-tool, container, executor, forge authentication and
AEGIS-payload probes. Callers own UI, configuration persistence and authorization.
All command execution uses CommandRunner; tests fake external CLIs.

## Public interface

`detect_aegis()` returns an `AegisStatus`, `aegis_version_supported()` answers
for one `aegis --version` text, and `guidance_for()` returns the per-platform
remedy text, which names the supported range (`AEGIS_SUPPORTED_TEXT`) and
schema 1. `detect_executor()` probes Pi (`doctor.PI`) with `pi --version`.
`discover_container_commands()` returns successful native and Windows WSL
Docker and Podman version probes. `inventory_runtime_argv()` resolves the
standard read-only inventory command form into a fixed argument list.

## Invariants

No workstation mutation. Gitea authentication requires successful HTTP and
strict bounded duplicate-free JSON with a valid account login; invalid output
never authenticates or echoes raw diagnostics. Caller-owned credential authority
is retained with external_auth=False. GitHub/GitLab use active/default CLI auth.
`detect_aegis(repo_path)` never runs repository code (REQ-SEC-3a92db66): it
reads `.agentic/aegis.py` as a regular, unlinked UTF-8 file of at most 1 MiB and
passes it to `aegis.validate_payload_source`, the same literal VERSION/SCHEMA
gate the orchestrator applies before admission. Absent payload reports
`No AEGIS found: tickets run in the direct workflow`. AegisStatus.ok remains
false for absence (usable AEGIS, not overall readiness); unusable present
entries (links, directories, oversized or non-UTF-8 files, invalid syntax,
non-literal or unsupported metadata) are CHECK rather than bypassed.
`detect_aegis`, `aegis_version_supported` and `guidance_for` share the client
version floor. Whether `workflow.aegis_python` runs the companion is proven in
the executor at the first AEGIS job, not during enrollment.

## Change map

| Request | Entry | Focused proof |
| --- | --- | --- |
| Authentication | auth_status | test_doctor.py and test_gitea_auth.py |
| AEGIS compatibility | detect_aegis | test_doctor.py |
| Tool guidance | guidance_for | test_doctor.py |
| Web runtime discovery | discover_container_commands and inventory_runtime_argv | test_executor_environment_choice.py |

## Key behaviors

- REQ-FUNC-69bfe896: supported present AEGIS/schema-1 payload readiness.
- REQ-FUNC-6e20aea3 / REQ-FUNC-e08ce8af: absence is direct-workflow
  information; remediation explains optional AEGIS and the client-declared
  installed contract, never mandatory installation or automatic payload edits.
  Web enrollment's AEGIS gate remains separate.
- REQ-FUNC-f47c612e / REQ-FUNC-a1603c88: configured interpreter for version/status.
- REQ-FUNC-7081a87e: unavailable-interpreter diagnostic.
- REQ-FUNC-fe08018c / REQ-FUNC-d04bc2e0: preserved version/JSON failure diagnostics.
- REQ-FUNC-8a2e5904: injected host/forge/runtime/executor reporting.
- REQ-FUNC-cacfa8b2: portable current-account Gitea discovery and verified identity.
- REQ-UX-163a1c99: safe Connect repository recovery steps.
- REQ-FUNC-72081f3b and REQ-SEC-548f27ce: fixed, bounded runtime probes with validated distro names.

## Files

- 04_Software/adore/doctor.py — typed probes and guidance.
- 04_Software/adore/gitea_auth.py — portable tea metadata policy.
- 04_Software/tests/test_doctor.py — offline readiness contracts.
- 04_Software/tests/test_gitea_auth.py — portable discovery integration.
- 05_SoftwareDocu/Component_Doctor.md — component documentation.

Native executor detection calls the managed verifier and reports Node/Pi prerequisites.

## Explicit workflow diagnostics

AEGIS guidance distinguishes automatic/explicit AEGIS refusal from the operator’s Direct choice. Direct can skip an unusable installed payload per job or with workflow.mode=direct. The independent detect_aegis probe still certifies only the existing supported version/schema contract; it never installs or repairs AEGIS.
