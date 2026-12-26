# Start ADORE

Extract the complete archive into a folder where you can run programs.
Both **offline** and **online** archives include Python, ADORE, the compiled web
interface and application dependencies. Neither needs system Python, uv,
administrator privileges or Internet access to open the interface.

Choose **offline** for included Node, Pi, its web extension, fd and ripgrep.
Choose **online** for a smaller archive; native execution then needs separately
prepared Node.js 22.23.4 or later in the 22.x line with npm and Internet access
for `ADORE.cmd pi install` (Windows) or `./adore.sh pi install` (Linux).
The online package does not download Node automatically.

## Windows 11 x64

Double-click **Start-ADORE.cmd**. Keep its window open while using ADORE.
The browser opens when the web server and local supervisor are ready. The
supervisor owns independent project workers, run pools and a configuration worker.
Double-click **Stop-ADORE.cmd**, or press Ctrl+C in the start window, to stop.
Use Stop-ADORE before closing the console window or updating the application.

## Linux x64 (glibc)

Extract the TAR.GZ, enter its folder and run:

```sh
./start-adore.sh
```

On a desktop, ADORE opens the browser. On a server, open the displayed address
in a browser on that machine. Press Ctrl+C or run `./stop-adore.sh` to stop.
The server listens only on loopback. The administrator guide describes HTTPS
access from other machines.

## Linux server with systemd

`adore-server.sh` in the offline Linux package runs ADORE as two services that start
with the server. Run it as the account that will run ADORE, not as root. It asks for
`sudo` only to install, start and stop the services.

```sh
./adore-server.sh install --listen 192.0.2.10:18443 --tls-cert <file> --tls-key <file>
adore-server update <new archive>.tar.gz
adore-server rollback
adore-server prune
adore-server status
```

- Without `--listen`, ADORE listens on `127.0.0.1:8765`. Another address needs a certificate.
- `--dry-run` checks everything, shows the steps and both unit files, and changes nothing.
- `--root <folder>` selects the installation folder (default `~/apps/adore`),
  `--home <folder>` the data folder. Paths must not contain spaces, quotes, `%` or backslashes.
- The package is copied; you can delete the extracted folder afterwards.
- The same command again repairs missing parts, also after an interruption. Options that you
  leave out keep their values.
- A unit file with other content stops the installation and is shown. `--replace-units`
  saves such a file in `<root>/backups/` and replaces it; stop its service first.
- `update` replaces the release by the one in an offline Linux archive; its `.sha256` file must be
  beside it. It tests first whether the new build reads your data, and it never converts data. If
  the new release does not work, the old one runs again. The database as it was before is saved in
  `<root>/backups/`.
- An active job stops the update before anything changes. `--wait <minutes>` pauses the pickup of
  new tickets and waits. Jobs that wait for a person can stay. Afterwards each project is paused
  or not, as before.
- `update --dry-run` only checks. `--replace-units` accepts changed unit files without a question.
- `rollback` returns to the previous release with the present data, with the same checks, `--wait`,
  `--dry-run` and `--replace-units` as `update`. It is refused when that release cannot read the
  data. A second `rollback` returns to the newer release.
- `rollback --restore-data <backup>` also restores a database from `<root>/backups/`; `<backup>` is
  the name of its folder. Everything saved in the web interface since then is lost: accounts,
  passwords, project access, prices, requests and the audit log. Disabled accounts and old
  passwords can work again, so check the accounts afterwards. Projects and jobs stay as they are.
  The present database is saved first. The command asks; `--discard-new-data` answers yes.
- After an interruption run `adore-server status`, then the command that it shows. It finishes or
  undoes the change.
- `prune` lists the releases that are neither current nor previous, asks, and deletes them; `--yes`
  answers yes. Releases in use, other files and all backups stay. Backups hold password hashes:
  keep them private, and delete by hand what you no longer need.
- `status` needs no `sudo`. It ends with code 0 only when both services run and are ready.
- Do not use the start and stop scripts for the data folder of the services.

## Package verification

Normal startup checks package metadata and the application version, then starts
the services. Normal start and stop do not scan or hash the installed files.
Stop uses the existing instance ownership record, even if the package manifest
is damaged. Neither operation downloads or installs anything.

For a complete integrity and dependency check, run this separately:

- Windows: `Start-ADORE.cmd --verify`
- Linux: `./start-adore.sh --verify`

This checks every packaged file against its SHA-256 checksum and verifies the
included runtime dependencies. It does not start services and can take several
minutes on Windows. Run it after extraction or when diagnosing damaged media.
Normal startup does not provide this full integrity check. Package creation
always performs the complete check before publishing an archive.

## First use

The default address is <http://127.0.0.1:8765/>. A new installation creates the
account **admin**, password **admin**; change it when signing in.
Azure cloud operators can follow the included [Azure DevOps Services guide](Azure_DevOps_Services.md)
and `config.azure-devops.example.toml`; these supplement the three compact guides
under `Documentation/`.
Add and check your projects in the interface. Git, an authenticated forge CLI
(`tea`, `gh`, `glab`, or `az` with the official `azure-devops` extension for
Azure cloud Services), project-specific build tools and Docker/Podman when selected are
project prerequisites. They are checked when configuring a project and are
not required merely to open the interface. Do not start an additional
`adore run --loop` scheduler for projects managed by the web worker.

## Executor setup

In the offline archive, native execution uses the included Node and Pi directly. Run `ADORE.cmd pi verify`
on Windows or `./adore.sh pi verify` on Linux. `pi install` only verifies the
bundled runtime; it makes no downloads. Keep the application directory intact.
In the online archive, prepare Node/npm first, then run `pi install` and `pi verify`
as the account running ADORE. Git and project-specific tools are separate prerequisites.

Container images are separate compressed archives. On a host with Docker/Podman
already installed, import the generic executor archive:

```sh
docker load --input adore-0.23.0-executor-base-linux-x64.tar.gz
```

Use `podman load --input` with Podman. The command reports the imported image tag;
select that exact tag in project Settings. The executor-base archive contains
the generic Pi execution environment. It is a Linux image for Linux hosts and
Docker/WSL on Windows; no separate Windows container archive is provided.
Importing requires no registry or image build. Project-specific images and the
proxy image required for allowlisted container egress must be prepared separately.
AI/model and remote repository access still require their configured network.

## Data, logs and updates

Data stays outside this application folder: `%APPDATA%\adore` on Windows,
or `$XDG_CONFIG_HOME/adore` (normally `~/.config/adore`) on Linux.
`ADORE_HOME` overrides the location. Existing ADORE data is reused; back it up
before upgrading. Do not delete the database's initialization marker.

Logs are in `logs/launcher.log` under the data folder. Four rotating log files
use at most approximately 8 MiB. Startup failures show an error and the log
location. Starting again opens the existing instance for that data folder.
An unrelated program occupying the port produces an error.

To replace the application, stop ADORE, back up its data and extract into a
new folder. Each build accepts only its current stored formats; a refused store
names the database/marker or run directory to delete for a fresh start. Never
delete live ownership evidence. You can move the application folder while stopped.

## Optional arguments

The start scripts accept `--no-browser`, `--port 8766`, `--home <data-folder>`,
`--verify`, `--startup-timeout 45` (1..120 seconds) and `--restart-limit 3`
(0..10). Use the same `--home` for the stop script if you override it.
The launcher supervises both services, stops the surviving service after a
crash, and retries the pair up to three times. Shutdown waits up to fifteen
seconds before forcing termination. The supervisor stops all project/run
children with bounded tree shutdown. Parent creation identities fence children
if the launcher disappears. Interrupted jobs and uncertain operations retain
recovery evidence and require inspection; they are not automatically restarted.

CLI access uses `ADORE.cmd --help` on Windows or `./adore.sh --help` on Linux.
See [Documentation](Documentation/README.md) for project configuration and
operating instructions.

## Included software

The CPython distribution is supplied by
[Astral Python Standalone Builds](https://github.com/astral-sh/python-build-standalone).
Node is supplied by nodejs.org. The installed Pi/web packages retain their
upstream licenses; fd and ripgrep notices are retained beside the bundled tools.
The delivery manifest records their exact versions and checksums. CPython
licenses are retained inside `python/`, together with third-party license
files distributed by the runtime. Python dependency licenses are retained in
their installed package metadata. ADORE's license is in `LICENSE.txt`.
`manifest.json` records versions, the source commit (`commit`; `dirty` is true when
uncommitted changes are included), the dependency-lock checksum and SHA-256
checksums for the installation. It detects damaged media; it is not a signed
publisher identity certificate.
