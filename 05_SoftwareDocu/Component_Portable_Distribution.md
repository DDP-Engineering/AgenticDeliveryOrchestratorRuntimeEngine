# Component: Portable user distribution

Sources: `02_Tools/package/create_delivery_package.py`, `02_Tools/package/launcher_templates/`,
`02_Tools/package/source_revision.py`, `02_Tools/package/verify_delivery_package.py`,
`02_Tools/package/tests/test_delivery_package.py`. `adore-server` is described in
[Server installation](#server-installation).

## 1. Purpose

Deliver a complete native Windows x64 ZIP or Linux x64 TAR.GZ that starts the
web API and command worker without system Python or uv. Offline archives also
supply native Pi without Node.js/npm setup or installation downloads. Online
archives leave native executor provisioning to the operator.
Packaging and launcher sources belong to `02_Tools/`; only final archives and
optional adjacent SHA-256 files belong to `07_Delivery/`. Build/verification
work uses automatically cleaned OS temporary storage; results go to the console.
Application code remains in `04_Software/`.

## 2. Responsibilities

- Include managed CPython from Astral Python Standalone Builds and dependency
  wheels selected by the frozen lock's `web` extra, with third-party licenses.
  Each wheel must match the hash recorded in the lock; a mismatch stops the build.
- Include the application wheel, precompiled web assets, curated user documentation,
  legal notices, native start/stop/CLI wrappers and checksum inventory.
- Start a bounded API/worker pair, open a ready browser interface, reopen the
  existing instance for the same data home, and provide explicit stop controls.
- Keep runtime user data and rotating logs outside extracted installation files.

Offline native delivery includes Node 22.23.4, Pi 1.11.0, pi-web-access 0.46.0, fd 10.5.1
and ripgrep 15.2.0. Git, forge authentication, project toolchain provisioning, model credentials,
and containers remain project/operator setup. The Linux package can install itself as
systemd services.
`--runtime-mode online` omits the native payload. It still includes Python and
application dependencies, so the interface opens offline; native execution needs
host Node 22.23.4+ in the 22.x line with npm and registry access for `pi install`.
`--runtime-mode offline` is the default. There is no automatic Node download
on an online installation.

## 3. Implementation Overview

The builder runs on each matching OS. --use-existing-web-assets keeps the
verified frontend fingerprint and release checks while avoiding another frontend
build; default packaging builds and independently checks it. CPython's pin is declared once as
`PYTHON_VERSION` in the builder. `uv python install` provisions a fresh managed
runtime inside an owned native OS temporary workspace; a dereferenced copy becomes
the package's `python/`. The builder installs a freshly built ADORE wheel and
the frozen web dependency set into that copy, using uv's explicit system-write
override only for this isolated copy. It does not modify host Python.

Build-specific console scripts and local-wheel URL metadata are removed.
Wrappers resolve their interpreter and launcher relative to their own location.
Unused standard-library test/development/Tk material is excluded. No user
profiles, credentials, virtual environment or repository working state is copied.
The package's verifier checks every file before publication to the final archive.
Normal startup reads only the bounded manifest and checks host/application version
metadata. It performs no recursive inventory scan or file hashing. Stop bypasses
the package manifest entirely and uses the existing validated ownership record,
so damaged media does not delay a stop request. This common launcher behavior
applies to Windows/Linux and offline/online packages without a verification cache.
Full integrity and dependency verification is explicit: `Start-ADORE.cmd --verify`
or `./start-adore.sh --verify`. At most eight readers hash regular files in
batches of 256; the entire inventory, including native dependencies, is checked.
Operators use the full check after extraction or to diagnose payload corruption.
The native payload lives inside the installed application at adore/_native_tools.
Node/fd/ripgrep archives have fixed published SHA-256 pins; Pi/web dependencies
are installed only on the build host. npm metadata and upstream dependency
licenses remain present. Unix executable links are dereferenced; npm/npx entry
wrappers retain their correct relative module resolution after relocation.
The runtime marker in adore_portable.pth selects this exact payload and refuses
incomplete media instead of choosing host tools. Bundled pi install is a
verification operation with no network or copying to user data.
An installed `adore_portable.pth` disables bytecode writes for engine child
invocations as well as the top-level launcher. Bytecode is rebuilt with
hash-based invalidation and relative code filenames. This covers Python
bootstrap imports that precede `.pth` processing and avoids timestamp changes
during archive extraction invalidating those caches.
Native temporary staging avoids slow small-file operations on WSL-mounted
Windows volumes. Publication copies a complete archive to a temporary file in
`07_Delivery/` and replaces the final name atomically on that volume.

The launcher uses a cross-platform OS file lock in the existing ADORE home.
Only the lock owner publishes instance metadata or starts services. A second
launcher validates the owner's loopback port and waits for worker readiness.
It opens that instance without replacing its ownership. An unrelated occupied
port fails before service startup. Corrupt ownership records and invalid package
metadata produce explicit `DeliveryError` results; full verification additionally
rejects corrupt, missing, linked or unlisted payload files. A stale record alone
cannot confer ownership.

Both service processes use the bundled interpreter and a sanitized Python
environment. A private per-run stop file bridges shutdown requests even when
Windows has no attached console. Native signals and bounded kill fallbacks
handle services that do not exit. A crashed sibling is stopped before a whole
pair restart; the default allows three restarts. API/worker application code
and durable state contracts are unchanged.

## 4. Dependencies

- Build host: Python 3.11+, uv, matching Windows/Linux x64, build/dependency
  network access, and compiled frontend assets. Node.js/npm build the frontend.
- Runtime host: Windows 11 x64 or glibc Linux x64. Ubuntu/WSL is the native
  Linux acceptance environment. The included interpreter is not an Alpine/musl build.
- Redistributed runtime: [Python Standalone Builds](https://docs.astral.sh/python-build-standalone/).
  Retain upstream licenses and installed dependency license metadata.

## 5. Inputs And Outputs

- Build input: `04_Software/pyproject.toml`, `uv.lock`, application/frontend source,
  frontend lockfile and the `02_Tools/package/launcher_templates/` templates. Release checks and
  frontend compilation/licensing run automatically before archive construction.
- Build output: `07_Delivery/adore-<version>-<offline|online>-windows-x64.zip` or
  `07_Delivery/adore-<version>-<offline|online>-linux-x64.tar.gz`. Each archive has an adjacent
  `.sha256` file naming that archive without directory prefixes. There are no
  retained technical directories, README files, test reports or logs in delivery.
  Output is fixed to repository-relative `07_Delivery/`; no output option is needed.
- Manifest: schema 1, `commit` (the full source commit, 40 lowercase hex characters) and
  `dirty` (`true` when uncommitted source changes are included), required `runtime_delivery` (`offline` or `online`),
  application/Python/OS/architecture and native tool versions (empty for online), dependency-lock hash,
  interpreter provenance and SHA-256 inventory. This detects damage, not signer identity.
- Limits: each external build command 1800 seconds; 60000 files / 1 GiB before
  archiving; startup 1..120 seconds; restart limit 0..10; shutdown 15 seconds
  before forced termination; log rotation 2 MiB with three backups.
- Data: normal `adore_home()` semantics, overridden by `ADORE_HOME` or `--home`.
  A data home inside the extracted installation is rejected.

## 8. Usage

Prepare the checkout once, then create/verify on each native host. The checkout must be a
Git checkout without uncommitted source changes; [Source commit](Component_Packaging.md#source-commit)
has the exact rule, `--allow-dirty` and the recipe with a local clone:

```text
python 02_Tools/setup/setup_development_environment.py
python 02_Tools/package/create_delivery_package.py --runtime-mode offline
python 02_Tools/package/create_delivery_package.py --runtime-mode online
python 02_Tools/package/verify_delivery_package.py --runtime-mode offline
```

Linux can use `python3` for these tooling commands. User startup is
`Start-ADORE.cmd` on Windows or `./start-adore.sh` on Linux. See the copied
`02_Tools/package/launcher_templates/README.md` for data, logs, updates, shutdown and optional flags.

## Server installation

`adore-server.sh` starts the folder `adore_server/` with the package's Python. Its modules:
`layout.py` (folders, `deployment.json`, release identity), `services.py` (units, sudo, health),
`checks.py`, `guard.py` (one command at a time, stop signals), `work.py` (active work, pauses),
`install.py`, `status.py`, `prune.py`, the templates in `units/`, and for a change of the release
`archive.py`, `data.py` (data test, database copies), `switch.py`, `update.py` and `rollback.py`.
Only the offline Linux x64 package with systemd is supported. Commands: `install`, `update`,
`rollback`, `prune` and `status`; options are in the package README.

```text
<root>/                        default ~/apps/adore, mode 0700
  releases/<version>-<commit>/ one package, never changed; .incoming-* is a copy in progress,
                               .deleting-* a deletion in progress
  current -> releases/...      the only program path in the units
  deployment.json              schema 1: current, previous, time, result, settings
  backups/<time>/              web.db before a change of the release, and replaced unit files
  unfinished.json              only while a change is at work or was interrupted
  restoring                    only while a saved database replaces web.db; ADORE cannot start
  .check/                      private copies in progress, mode 0700; deleted afterwards
```

- `<commit>` has the eight characters that About shows. A dirty build gets
  `-dirty-<8 characters of the manifest's SHA-256>`, because two dirty builds of one commit can
  differ. A release folder that holds another build of the same commit is refused.
- `settings` in `deployment.json` holds data folder, address, port and certificate paths. They are
  the only source for options that a later `install` leaves out, and for `status`.
- `install` checks everything first and changes nothing when it refuses: account (not root), host,
  package, paths, file owners, other `current`, unit files, another ADORE on the data folder,
  address and certificate, free space, full package verification, then `sudo`.
- Unit files with other content, linked or masked units and override files are never overwritten.
  `--replace-units` replaces only plain files of stopped services. The message names the
  directives of the old file without their values, which can be secrets.
- One command works on a host at a time (`flock` on `/etc/systemd/system`, no lock file).
- A failed or stopped installation removes its units and `current`; a repair returns to the state
  before it. The verified release folder stays. After a killed command, or when the terminal is
  lost while the services start and `sudo` cannot ask again, the same command finishes.
- `sudo` runs only `install`, `mv`, `rm`, `systemctl` and `journalctl`, never a shell.

The worker has `Delegate=yes`, and `ADORE_LOCAL_CGROUP_ROOT` names its own control group, because
native jobs run in control groups below it. The web service needs neither: it only stores requests
such as Test AI, and the worker runs them. Only the web service has `NoNewPrivileges`.

`status` reads the services, the public health and readiness addresses, job states and
`web.db` in read-only mode. For the Pi version it starts a short-lived container of each project
image without network. A part that cannot be read is named as such. A job counts as active in the
states working, publishing and handoff-pending, or while a process conducts it.

The printed optional sudo rule allows exactly `systemctl start` and `stop` for one unit per call,
so these calls must keep that form.

### Update

`adore-server update <archive>` replaces the release and never converts, repairs or deletes user
data. The new release controls its own start, so two commands share the work:

1. The installed command checks the archive and extracts it to `releases/`. It needs the
   `.sha256` file beside the archive. Every entry must be a plain file or folder below one top
   folder, within limits for number and size. The full package verification follows; only then
   does the folder get its final name. The checksum proves that the archive is complete, not who
   made it: take archives only from a trusted source.
2. It replaces itself (`exec`) by `take-over` of the new release, which inherits the lock. The
   number in `adore_server/take-over` is the version of this interface, now 2. A package without
   the file or with another number is refused. Change the number when the options of `take-over`
   or the content of `unfinished.json` change in an incompatible way.

`take-over` first checks everything while the old release runs:

- **Data test**: this build opens a private copy of `web.db` and loads all projects,
  configurations and job states with the loaders of the product. It starts nothing. What it
  refuses stops the update with the message of the product.
- **Active work**: jobs in the states of the table, operations, busy workers and running job
  containers. The installed command checks this too, before it extracts anything. When the worker
  service is stopped, only live processes and containers count, so that a release whose worker
  fails can be replaced; the next worker continues its jobs.
- **Units and sudo**: the difference of changed unit files needs a yes or `--replace-units`.
  Without a change, only `start` and `stop` are used.

| Job state | Effect on an update |
| --- | --- |
| working, publishing, handoff-pending | stops it, or `--wait` waits for the end |
| in-review, awaiting-approval, parked-clarification | may stay: the container is stopped and the next worker continues from the saved state |
| done, failed, cancelled, stale, handed-off | none |

Every update pauses ticket pickup until the new release is accepted; `--wait <minutes>` also waits
that long for active jobs. The pause is the normal pause file of each project that is not paused,
with a mark in its content, which ADORE does not read. The update takes back only marked files,
so the pause or resume of an operator stays. After a killed command `status` names the marked
pauses, and the next `update` or `rollback` removes them, also `update` without an archive.

The switch, in this order: `unfinished.json`, stop the web interface, wait until the worker does
nothing, stop it, save the database, `current`, changed unit files, start and check the web
interface, start the worker, wait for readiness, `deployment.json`, delete `unfinished.json`. The
web interface is accepted only when the process runs from the new release and serves the pages
and version of that release.

- A failure or a stop signal before the last check returns to the old release: old unit files,
  `current`, and only the services that ran before. `deployment.json` then has the result
  `returned`. The database is not put back, because that would lose what was written since; the
  copy stays in `backups/`, and the message names it if the return fails.
- After a kill or a power loss `current` always names a complete release. The next `update`,
  `rollback` or `install` settles the change before anything else, whichever command began it:
  it finishes when `current` is the new release, otherwise it returns. `update` without an archive
  does only this. `status` shows the state as a problem with the command to run.
- A waiting job can continue in the new release before that is accepted. If it then fails, the
  return interrupts this job, says so, and the old release continues it.
- The extracted release of a refused update stays in `releases/`; the next try uses it again.
- `sudo` that needs a password cannot ask again when the terminal is lost or after a long wait. A
  lost terminal in the switch can leave ADORE stopped until the command runs again. Use
  the printed rule for long waits and unstable connections.

### Rollback

`adore-server rollback` returns to `previous` in `deployment.json`. The current command verifies
that release and hands over to the `take-over --rollback` in it, so the build that will run tests
the data with its own loaders and conducts the switch. All checks, pauses, steps, returns and exit
codes are those of an update. Only the web interface's `web.db` can go back. Project files, jobs
and project images are never touched, and nothing is converted.

It is refused, and the current release keeps running, when:

- there is no previous release, its folder is missing, or its verification fails;
- the previous release has another interface number. The package of #110 and older ones cannot
  conduct a rollback. The message says how to return with `update` where that is possible;
- the previous build cannot read the present data. With a refused database the message names
  `--restore-data` and the newest backups.

`previous` always names the release that ran before the last completed change. So a second
rollback returns to the newer release. A return after a failure and an undone interruption keep
the value from before.

#### `--restore-data <backup>`

The value is the name of a folder in `backups/`, or the path of that folder or its `web.db`. Links,
other folders and files of other accounts are refused. The saved database must pass SQLite's
integrity check and the data test. The command names its time and age and what will be lost, and
asks; without a terminal it needs `--discard-new-data`.

What an older `web.db` means:

- Accounts, passwords, project access, prices, preferences and the audit log are as they were. An
  account that was disabled later is enabled again; an old password works again.
- Sessions are in `web.db` too and end after 12 hours, so with an older backup everybody signs in
  again. With a newer one, a session that was closed since can be valid until then.
- Requests that waited when it was saved run now. The command shows their number.
- Projects, configurations and job states are files and stay. The files beside `web.db` stay too.
  A project created since then exists, but its members need access again. Usage figures are read
  again from the journals. Audit entries about deletions since then are lost.

The present database is saved in a new backup first, as before every change. A database cannot be
replaced in one step with `current`, so a file guards the time between:

1. Copy the saved database beside `web.db` and check it.
2. Create `<root>/restoring`. Both units have `AssertPathExists=!<root>/restoring`, so nothing
   starts ADORE now, not even a restart of the server. Check that no process has `web.db` open.
3. Delete the journal files of the old database and rename the copy to `web.db`.
4. Point `current` to the target, then delete `restoring`.

The next command decides by this file and the link:

| `restoring` | `current` | State | Next command |
| --- | --- | --- | --- |
| there | either | unknown which database is in place | puts the old database and release back |
| absent | target | the restored database is in place | finishes |
| absent | source | the old database is in place | returns, leaves the database alone |

- A return puts back the database from the new backup. What was in `web.db` until then
  stays beside it as `web.db.restored`, because people can have worked with it after a restart.
- When the old database cannot be put back, ADORE stays stopped: a release must never run with the
  database of the other one. The message names the backup.
- Units without the `AssertPathExists` line are refused, on both sides. A plain rollback works.
- A present database that is damaged cannot be saved and is refused before the stop, with the steps
  to restore by hand.
- A kill after the change is recorded and before the last message leaves a completed rollback. The
  same command again would go back to the newer release: look at `status` first.

### Prune

`adore-server prune` lists the releases, asks, and deletes those that are neither current nor
previous. `--yes` is for use without a terminal. It keeps:

- the releases of an interrupted change and the release that runs the command;
- everything that is not a release of this installation: other names, links, mount points, folders of
  other accounts, and folders whose manifest does not match their name;
- a release that a process uses as program, open file, mapped library or working folder. Processes of
  other accounts are found by their command line only.

A release is renamed to `.deleting-<name>` and checked again before it is deleted, so a half
deleted one never looks complete. The next `prune` removes such a leftover. Files with several
hard links count as freed only when all their names go. Backups are never deleted: they hold
password hashes, keep mode 0600 in folders with mode 0700 and must be removed by hand.

There is no uninstall command. To remove an installation, stop and disable both units, delete
their files in `/etc/systemd/system`, run `systemctl daemon-reload`, then delete `<root>` and
`~/.local/bin/adore-server`. The data folder is separate.

Deployment scripts have no automated tests; they are checked live on an Ubuntu 24.04 with systemd.

## 9. Validation And Tests

`python -m unittest discover -s 02_Tools/package/tests -p test_delivery_package.py -v` covers
complete manifests, tampering, missing/unlisted files, invalid external paths,
host/schema mismatches, malformed launch limits and unsupported output overrides. It also covers
the source commit: clean, changed and marked checkouts in temporary repositories, copies without
Git data, and archives whose manifest has a missing or malformed commit. The files of
`adore-server` must be in the Linux package and must not be in the Windows package.

The commit is checked by `verify_delivery_package.py`, `check_release_consistency.py` and the
launcher's `--verify`. Normal startup does not check it: a damaged commit never keeps ADORE from
starting, and About then says that the manifest cannot be read. A missing or malformed manifest
as a whole still stops the launcher (section 3). A web server that a service starts without the
launcher runs also then.

`python 02_Tools/package/verify_delivery_package.py <archive-in-07_Delivery>` extracts and moves
the actual archive into a path with spaces, removes all host tools from PATH,
verifies native dependency imports and CLI startup, checks corruption/port
rejection, starts the actual API/worker, verifies the fake browser sees ready
services, serves the compiled UI, reopens the existing instance and stops it.
It compares the build in About with the manifest and checks that About, the health check and the
OpenAPI document do not show the commit without sign-in.
Persistent user data and unchanged media are checked. Extracted packages,
isolated user data and temporary logs are owned by a context-managed OS temporary
directory on both platforms and removed on success or failure. Results go to
the console; no receipt or report is saved. Unit fixtures likewise use OS
temporary directories. No existing home, forge, executor or model is accessed.
Each command and wait has an explicit timeout. Deployment/environment setup
script tests are not added or run.

Distribution-only changes require no application release-note or in-app help
entry. User-facing operating instructions are maintained with the distribution.

## 10. Limitations

Native Windows and glibc Linux builds are separate artifacts. macOS, ARM64,
automatic updates, signing and OS installers are not part of this distribution.
Close the application through Stop-ADORE/Ctrl+C before closing its console or
replacing files. Each build accepts only the current stored schemas. Unsupported
stores are refused with a message naming the files/directories to delete; the
application never migrates or recreates them automatically. Project jobs still require their configured host tools
and connectivity; only application startup is self-contained and offline.

Native acceptance also proves authenticated read-only host folder navigation,
malformed path refusal and unchanged filesystem selection. The compiled interface
includes automatic/custom clone destinations and closed advanced native options.

## User documentation selection

Self-contained Windows ZIP/Linux TAR.GZ user media contains only
Documentation/README.md, Administrator_Guide.md and Troubleshooting.md, sourced
from the three flat source guides in `01_Documentation/`, with User_Guide.md
renamed README.md in the archive. `create_delivery_package.copy_user_documentation` uses
a fixed three-file allowlist and refuses missing/linked required sources before
staging. Internal code style, implementation references and the operator quick
reference remain repository material. The full four-locale interface
help remains in the compiled app. `verify_delivery_package.py` checks exact inventory and all
relative guide links in each actual archive; Tools unit tests cover extra and
missing/linked inputs.
