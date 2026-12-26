# Component: Repository environment, build and packaging tools

Portable bundles copy the supplemental Azure Services operator guide and complete
Azure TOML example to the bundle root, preserving the three compact guides under
`Documentation/`. The manifest's `external_forge_tools` names `az` plus the official
`azure-devops` extension. These host tools/credentials are not embedded in the
runtime or executor. No Python dependency change is required. Azure Server is
not supported. See [Azure DevOps component](Component_Azure_DevOps.md).

## 1. Purpose

Separate development preparation, production web builds and complete user
distribution packaging under `02_Tools/setup/`, `02_Tools/build/` and
`02_Tools/package/`. Windows x64 ZIP and Linux x64 TAR.GZ, each in explicitly
named offline and online flavors, are the final
user delivery formats. See [Distribution](Component_Portable_Distribution.md)
for the included launcher and runtime contracts.

## 2. Responsibilities

- `setup/setup_development_environment.py` checks host tools, synchronizes frozen
  Python dependencies, runs `npm ci` and provisions Chromium. It installs no
  services and runs no tests. Optional source-checkout CLI service installers
  and their unit template live alongside it in `setup/`.
- `build/build_web_assets.py` invokes the frontend build with a thirty-minute
  limit. The build type-checks, compiles and stamps production assets. It
  installs no dependencies and produces no delivery archives.
- `build/generate_pi_model_catalog.py` refreshes the pinned Pi catalog offline.
  `build/executor_images/adore/` owns the project's explicit executor image recipe.
- `package/create_delivery_package.py` invokes the web build first, then the
  release checks, and assembles the application wheel, locked dependencies,
  CPython, curated user guides and launch templates in temporary staging.
  `--runtime-mode offline` (default) adds Node/Pi/search dependencies; `online`
  omits them and uses the managed native installation after host Node/npm setup.
- `package/bundle_native_tools.py` downloads checksum-pinned Node/fd/ripgrep
  archives, installs pinned Pi/web dependencies without lifecycle scripts,
  retains licenses and dereferences internal links for relocatable delivery.
- `package/create_executor_image_archives.py` explicitly builds or exports
  only the executor-base Linux amd64 image to a compressed Docker archive for
  Linux and Docker/WSL on Windows. Project-specific and proxy images are outside delivery. Builds require a
  clean committed checkout and use unique release/source tags. Existing local
  images can be selected explicitly; no push or running-container replacement occurs.
- The shipped launcher checks metadata during normal startup and uses ownership
  records to stop. Its explicit `--verify` option checks every file and dependency;
  package creation always runs that full verification before publication.
- `package/verify_delivery_package.py` checks a final archive and exercises its
  relocated application using isolated temporary user data.
- `package/release_checks/` owns release identity, four-locale release notes and
  static-asset licensing/fingerprints. `package/launcher_templates/` owns the
  shipped Start/Stop/CLI wrappers and launcher. Existing distribution-contract
  tests live in `package/tests/`.
- `package/launcher_templates/adore-server.sh` with the folder `adore_server/` installs an
  extracted Linux package as systemd services, updates it and rolls it back, see
  [Server installation](Component_Portable_Distribution.md#server-installation). The builder copies
  both into the Linux package only. `check_release_consistency.py` lists the files in
  `SERVER_FILES`; a missing, additional or misplaced one makes an archive invalid. A new file
  of the command must be added there.

## 3. Inputs and outputs

Build hosts require Python 3.11+, uv, Git and Node.js 22.18+ with npm.
Source inputs include `04_Software/`, Python/frontend lockfiles, the curated
user guides and launcher templates. Each command resolves the repository from
its current source location, independently of the caller's working directory.

Web builds update `04_Software/adore/web/static/`, which the application wheel
includes. Package creation writes only the native final archive and adjacent
SHA-256 file into repository-relative `07_Delivery/`. Temporary wheels, runtimes,
staging and verification data use automatically cleaned OS temporary directories.
Results print to the console without retained verification reports.

### Source commit

`package/source_revision.py` names the commit of a package. The builder must run
in its own Git checkout with a commit. A copy without `.git`, for example from
`git archive`, is refused, also when it lies inside another repository. No option
accepts a commit from the caller. A local clone is enough:

```text
git clone <repository> <build folder>
cd <build folder>
python 02_Tools/package/create_delivery_package.py --use-existing-web-assets
```

The builder refuses uncommitted source changes and names the files.
`--allow-dirty` builds anyway and marks the package as `dirty`. A clean checkout
gets no mark, with or without this option. The check runs before the build, after
a web build, and again when all files are copied. A checkout that was clean at the
start and changes in between stops the build.

| Changed or new file | Counts |
|---|---|
| Any file that is not named below, also a new one at an unknown place | yes |
| The three user guides, the Azure guide, `setup/install_container_sandbox_policy.sh` | yes |
| `00_Planning/`, other files of `01_Documentation/`, `02_Tools/setup/`, `05_SoftwareDocu/`, `07_Delivery/`, `09_Others/` | no |
| Tests: `02_Tools/package/tests/`, `04_Software/tests/`, `04_Software/web/tests/`, `04_Software/web/e2e/` | no |
| Files that cannot change the content of the package: `README.md`, `CHANGELOG.md`, `AGENTS.md`, lint and test settings, other tools of `02_Tools/`, examples; `NEVER_PACKAGED` in `source_revision.py` is the complete list | no |
| Hidden folders at the top, such as `.claude/` or `.agentic/` | no |
| A file that the `.gitignore` at the top names | only where the build reads it: `LICENSES/`, the launcher templates, `web/src/`, `web/public/`, `web/.env*` |

Other ignore files (`.git/info/exclude`, `core.excludesFile`, a `.gitignore` in a
subfolder) do not hide a file, because the wheel build does not know them. Files marked `assume-unchanged`
or `skip-worktree` count, because Git does not compare them.
A builder that reads a new file from an excluded folder must add it to
`PACKAGED_FILES` in `create_delivery_package.py`.

## 4. Usage

```text
python 02_Tools/setup/setup_development_environment.py
python 02_Tools/build/build_web_assets.py
python 02_Tools/package/create_delivery_package.py
python 02_Tools/package/verify_delivery_package.py
```

Commit the sources first, see [Source commit](#source-commit).
Package creation runs the web build automatically. Build and verify each archive
on its matching operating system. Explicit archive paths must be in `07_Delivery/`.

## 5. Validation and build integrity

Do not add or run automated tests for setup or service-installation scripts.
Application distribution acceptance is separate. Release consistency verifies
the committed frontend input/output fingerprint and independently rebuilds into
temporary storage with the installed Vite. It rejects stale or modified assets
without installing dependencies. Update the committed production bundle whenever
frontend build inputs change.

The wheel also includes the canonical executor base Dockerfile and Pi helpers
from `04_Software/docker/` as product assets for source-recipe export. The image-delivery tool builds
and exports them before delivery. Node license text is retained in the image at
/usr/local/LICENSE, alongside the Pi dependency and search-tool notices. End users load the compressed archives without
registry access or build tools; Docker/Podman itself remains a prerequisite.

## Source services

`02_Tools/setup/install_linux_service.sh`, `install_windows_service.ps1` and the
adjacent adore.service template configure a standalone CLI poller for a source
checkout. They do not install the complete web control plane. Linux uses systemd;
Windows uses Task Scheduler, with the default loop starting at logon and an
optional periodic once mode. Preparation-only and explicit uninstall are supported.
Uninstall retains run state, worktrees, containers and other operator data.

Installers validate the source layout/configuration and run `uv sync --frozen`,
which provisions the base dependencies only; the web Python extra comes from
`setup_development_environment.py`. Forge preflight also accepts Azure CLI when the official `azure-devops`
extension is installed; otherwise it prints the installation command. Azure
Services requires externally provisioned host authentication and explicit
organization/project/repository/Area Path scope. No credentials are installed
or forwarded to executors. Linux can prepare missing shared runtime images; Windows verifies prepared
images. Explicit skip options retain operator responsibility. Unattended open
egress requires its explicit opt-in. Service identity and absolute config paths
belong to the operator; source startup uses the frozen Python environment.
Commands, flags and OS prerequisites live in the
[setup README](../02_Tools/setup/README.md), not a second deployment manual.

For the web application, the package launcher supervises one API and exactly one
adore-web-worker for the same absolute home/account. That supervisor owns project
workers and configuration work. Never run an additional standalone CLI poller for
a profile managed by the web supervisor. Custom service supervision follows the
same pair/ownership boundary. See [Web worker](Component_Web_Worker.md) and
[Portable distribution](Component_Portable_Distribution.md). On a Linux server,
`adore-server` of the package installs this pair as services.

Setup/service scripts are maintained directly as repository tools. Do not add or
run automated deployment/environment setup tests for them.

## Release source and licensing

`04_Software/pyproject.toml` is authoritative. `02_Tools/package/set_version.py` validates
and synchronizes source metadata, lockfile, changelog, translated notes and current presentation
versions. `--check` and `--dry-run` never write; no mode runs tests, builds or Git publication.
Release consistency derives its expectation from pyproject rather than another version constant.

Project-owned source notices are declared by `REUSE.toml` and `LICENSES/`, with `LICENSE.txt`
retained. Portable delivery copies those files beside existing bundled third-party notices.
Prompt resources and generated standalone delivery notices keep their existing legal contracts.
See [Releases](../01_Documentation/Releases.md) for the procedure and failure boundaries.
