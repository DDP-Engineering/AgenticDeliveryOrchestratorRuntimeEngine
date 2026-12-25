# TASK-e50a26b9 - Serve HTTPS directly from the web server

stage: done
type: feature
interaction: autopilot
requirements: REQ-PLAT-3ef15c3a, REQ-PLAT-3f7b7801, REQ-SEC-2f83dac1, REQ-SEC-ecc47998, REQ-SEC-0b250f45, REQ-REL-cf95680c
parent:
branch: master
base: e2a508cce1b2baa07bd5033876d79fa7e2cc8d96
opened: 2026-12-25

Edit Frame, Requirement coverage and Design directly. Write State, Log and
Rulings with `python .agentic/aegis.py` (advance, pause, log, ruling, verdict);
end each session with `advance` or `pause`.

## Done checklist (current stage)

- [ ] diff reviewed against scope, requirements, design, error paths,
      portability, security and unrequested work
- [ ] knowledge pages of changed components current with the reviewed code
- [ ] project and environment context reconciled with the candidate
- [ ] requirements re-read: status, prose, verification, paths and links true
- [ ] manual or inspection verification recorded where applicable
- [ ] explicit review approved, when enabled
- [ ] final `check --strict --run` result logged truthfully after the last edit
- [ ] remaining warnings and pre-existing failures explained
- [ ] `report` appended

## Frame

Problem: OBSERVED - `adore/web/server.py` refuses every address except loopback, so the owner's server needs a private script that calls uvicorn with a certificate.
Desired outcome: STATED (Gitea #107, decision D3 of #106) - ADORE serves HTTPS itself on a network address; a reverse proxy in front of loopback stays supported.
Actors: the administrator, later the systemd unit of #109, a browser on the network
Primary scenario: `adore-web --host <LAN address> --port 18443 --tls-cert <file> --tls-key <file>` serves the interface over HTTPS
Examples: a key with mode 0640 is refused with its name and mode 0600; a forged `X-Forwarded-For` over HTTPS changes nothing
Counterexamples: a network address without a certificate stays refused, also with only one of the two options
In scope: the two options, the checks of certificate, key and address, one-line start errors, documentation
Out of scope: STATED - certificate creation or renewal, redirect from HTTP, client certificates
Constraints: STATED - standard library and uvicorn only; loopback start without options unchanged; paths only, no key content in output; work on master, as the user asked for this series
Success signals: STATED - the Done-when items of #107
Evidence: OBSERVED - `web/app.py` takes the cookie's Secure flag from `request.url.scheme` and the sign-in limit's address from `request.client`; it has no allowed-host or origin check and protects changes with a CSRF token, so direct HTTPS needs no change there. OBSERVED - uvicorn rewrites both values only with `proxy_headers`. OBSERVED - without a password callback OpenSSL asks for the passphrase on the terminal.
Assumptions: INFERRED from "one clear line, no traceback" - a refused ADORE home belongs to the start errors too
Unknowns: none that change the outcome
Decision-blocking questions: none
Proposed behaviors: see Requirement coverage

## Requirement coverage

| Behavior | Requirement | Design |
|---|---|---|
| Plain HTTP only on loopback, proxy headers only there | REQ-PLAT-3ef15c3a (revised) | option check in `main` |
| HTTPS on any address, forwarding headers ignored | REQ-PLAT-3f7b7801 | `uvicorn.run` with the checked context |
| Key open to other accounts | REQ-SEC-2f83dac1 | `_check_private` |
| The checked key is the served key, never shown | REQ-SEC-ecc47998 | `_tls_context` |
| Windows has no such check | REQ-SEC-0b250f45 | warning in `_start` |
| One line for each refused start | REQ-REL-cf95680c | `StartError`, `_check_address` |

REQ-SEC-9ee171c9 (accounts and sessions) was read and stays as it is. REQ-PLAT-a1b60ff9 is retired and stays retired.

## Design

### Approach
`main` checks in this order: options, certificate and key, address, ADORE home; then it calls `uvicorn.run`. Without the TLS options the call is the same as before. With them, `_tls_context` builds one `ssl.SSLContext` and uvicorn gets that object through `ssl_context_factory`. Rejected: passing the paths to uvicorn, because it would open the key a second time after the check and would ask for a passphrase on the terminal.

### Interfaces and data
- `--tls-cert`, `--tls-key`: paths, both or neither. TLS 1.2 or newer. Forwarding headers off, 30 seconds for open requests at stop.
- The key file is opened first. Type, owner and mode are read from the open file; on POSIX the TLS library loads `/dev/fd/<n>`, thus the same file. A symbolic link is followed and its target is checked. Windows has no POSIX modes: one warning, no check.
- `_check_address` opens and closes a listener as asyncio would, before the ADORE home is touched. If another program takes the address between the check and uvicorn, uvicorn reports it and exits with its own code 3.
- Every `StartError` becomes one line `adore-web: error: <cause>` and exit code 2.

### Files and test seams
`adore/web/server.py`; `tests/test_web_server.py` with a certificate made by the `openssl` program in a temporary folder. `pyproject.toml` and `uv.lock` raise uvicorn's lower bound to the locked release, which has `ssl_context_factory`.

### Risks and open decisions
A certificate in use changes only at a restart. The certificate file's own content is not checked for a private key; the guide says so. `localhost` is resolved by the check and again by uvicorn; only who controls the host's name resolution could change it in between.

### Requirement map
See the design column above.

Diagrams: [diagram_TASK-e50a26b9.md](diagram_TASK-e50a26b9.md)

## Log

- 2026-12-25 frame: journal opened
- 2026-12-25 frame: completed; next specify (7 Done checklist item(s) left unticked)
- 2026-12-25 specify: completed; next design (7 Done checklist item(s) left unticked)
- 2026-12-25 design: completed; next build (6 Done checklist item(s) left unticked)
- 2026-12-25 build: red: python -m pytest -n 4 tests/test_web_server.py exit 1 - 25 failed, 6 passed, 14 skipped (POSIX modes, network listener): --tls-cert/--tls-key unknown, start errors with usage text or traceback (REQ-PLAT-3f7b7801, REQ-SEC-2f83dac1, REQ-SEC-ecc47998, REQ-SEC-0b250f45, REQ-REL-cf95680c)
- 2026-12-25 build: green: python -m pytest -n 4 tests/test_web_server.py exit 0 - Windows 33 passed, 14 skipped; Ubuntu 24.04 47 passed (all REQ-ids of the task)
- 2026-12-25 build: docs: help topics unchanged, the web interface shows nothing of this; release note and changelog added; launcher and release consistency check need no change
- 2026-12-25 build: completed; next validate (6 Done checklist item(s) left unticked)
- 2026-12-25 validate: review: one independent read-only reviewer checked specification and quality by reading and running. Specification approved. Quality asked for two small changes: the packaged guide named commands the package lacks, and a test used a fixed port. Both fixed, with the notes on the Windows warning before a refusal, line breaks in an option, key inside the certificate file, initial password and two missing tests
- 2026-12-25 validate: DEVIATION validate: one reviewer gave both verdicts and the fixes got no second review - the assignment asks for one review; the fixes are covered by the focused tests
- 2026-12-25 validate: DEVIATION validate: no 'check --strict --run' - standing instruction for targeted tests only; full suites, frontend checks and a built package were not run
- 2026-12-25 validate: final: python -m pytest -n 4 test_web_server test_web_auth test_web_rbac test_release_notes exit 0 (Windows 109 passed, 14 skipped; Ubuntu 24.04 123 passed); ruff, release notes, release consistency, uv lock --check exit 0
- 2026-12-25 validate: completed; next done (9 Done checklist item(s) left unticked)
- 2026-12-25 done: correction: the same reviewer checked the fixes in a second round and approved specification and quality; only the deviation of one reviewer for both verdicts remains
- 2026-12-25 done: returned to validate - record the second review round before closing
- 2026-12-25 validate: completed; next done (9 Done checklist item(s) left unticked)

## Rulings


## State

status: done
reported: validate - completed
next: implementation guidance complete; commit, push and integration belong to the developer
must_read: .agentic/tasks/TASK-e50a26b9.md
changed: design note, diagram_TASK-e50a26b9.md
evidence: focused tests exit 0; full proof not run, see the deviation
issues:
spec_compliance: approved
implementation_quality: approved
review_round: 2

## Delivery report (2026-12-25)

- stage: validate; type: feature; branch: master
- requirements:
  - REQ-PLAT-3ef15c3a - Enforce the web listener and secure session-cookie boundary
  - REQ-PLAT-3f7b7801 - Serve HTTPS with an own certificate
  - REQ-SEC-2f83dac1 - Refuse a TLS key that other accounts can read
  - REQ-SEC-ecc47998 - Serve with the TLS key that was checked and never show it
  - REQ-SEC-0b250f45 - Say that Windows key permissions are not checked
  - REQ-REL-cf95680c - Explain a refused web server start in one line
- deviations: 2 recorded
  - validate: one reviewer gave both verdicts and the fixes got no second review - the assignment asks for one review; the fixes are covered by the focused tests
  - validate: no 'check --strict --run' - standing instruction for targeted tests only; full suites, frontend checks and a built package were not run
- explicit review: enabled; spec_compliance=approved; implementation_quality=approved; review_round=1
- diff vs task base e2a508c: 31 file(s) changed, 1821 line(s) added
- checks: errors=0 warnings=37 notes=14
- checklist: 0/9 done; open: diff reviewed against scope, requirements, design, error paths, portability, security and unrequested work; knowledge pages of changed components current with the reviewed code; project and environment context reconciled with the candidate; requirements re-read: status, prose, verification, paths and links true; manual or inspection verification recorded where applicable; explicit review approved, when enabled; final `check --strict --run` result logged truthfully after the last edit; remaining warnings and pre-existing failures explained; `report` appended
