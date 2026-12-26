# Administration

The portable package runs the web application and its worker together. It
includes Python and their dependencies. Repository access and implementation
tools are prepared separately under the OS account running ADORE.

## Ways to run ADORE

| Way | Use | Starts |
|---|---|---|
| Portable start command: `Start-ADORE.cmd`, `./start-adore.sh` | One person on one computer | By hand; only this computer can open it |
| [`adore-server`](Administrator_Guide.md#linux-server) | A Linux server for several people | With the server, over HTTPS |
| Poller service from a source checkout | Command line only, without web interface | With the server or at logon |

Only one of them may use a data folder. Stop the first one before you start another
on the same folder. `adore-server install` refuses a folder that another ADORE uses.

## Projects and workers

One local supervisor owns independent project workers, a configuration worker
and each project's job pool. The **Active job limit** belongs to the selected
project; two projects set to one can both work at the same time. Project settings
and monitoring stay scoped to that project. Accounts, access, audit retention,
shared ChatGPT sign-in and service administration remain server-wide.

A lower limit holds new starts. Jobs already executing continue; admitted jobs
that have not started wait for the lower limit. Monitoring pause stops automatic
pickup and leaves explicit eligible Start available. Cancel signalling remains
available with a full job pool. Confirm the durable result before repeating an
operation; an uncertain result needs inspection. Stop ADORE only with its own stop
command, or on a server through its services. Never remove live ownership files.

## Prepare the host

Install Git and the CLI for the project's forge: tea for Gitea, gh for GitHub or
glab for GitLab, or Azure CLI with the azure-devops extension for Azure DevOps
Services. Authenticate that CLI on the ADORE host using its own login
workflow. For Gitea, keep the saved login name available for project setup.
Azure also needs an explicit organization, project, repository and repository-owned
Boards Area Path. See the Azure DevOps Services guide beside the source manuals
or at the root of the delivery package.

Reading/cloning a repository uses Git. An SSH repository URL therefore needs
working Git SSH access; the forge CLI login is used separately for tickets,
comments and PR/MR operations. Successful repository reading alone does not prove
forge API authentication.

A desktop launch normally uses the desktop user's account. A service uses its
configured service account. Prepare Git, forge access and the selected execution
environment for that account on the ADORE host.

## Linux server

`adore-server` installs ADORE as two systemd services, `adore-web` and
`adore-web-worker`. They start with the server. The same command updates ADORE,
returns to the previous release and shows the state.

Run every command below as the account that runs ADORE, never as root or with
`sudo`. The command calls `sudo` itself. `adore-server <command> --help` lists all
options.

### Requirements

- An x64 Linux with systemd and glibc. Tested on Ubuntu 24.04.
- A normal account for ADORE that may use `sudo`. Use one only for ADORE.
- The **offline** Linux package.
- About 750 MB for each installed release and 512 MB of free space. Projects,
  images and backups need more.
- Git, the forge CLI and their sign-in for this account, see
  [Prepare the host](Administrator_Guide.md#prepare-the-host).
- For container projects: Docker or Podman, usable by this account without `sudo`.
  Membership in the `docker` group gives an account the rights of root.
- For access from other computers: a [certificate and its key](Administrator_Guide.md#certificate-and-key),
  and a free TCP port from 1024 up that the firewall lets through.

### Install

Extract the package and run the command in its folder. Replace the version,
the address, the port and the files with yours:

```sh
tar -xzf adore-<version>-offline-linux-x64.tar.gz
cd adore-<version>-offline-linux-x64
./adore-server.sh install --dry-run --listen 192.0.2.10:18443 --tls-cert ~/tls/cert.pem --tls-key ~/tls/key.pem
./adore-server.sh install --listen 192.0.2.10:18443 --tls-cert ~/tls/cert.pem --tls-key ~/tls/key.pem
```

`--dry-run` checks everything, shows both unit files and changes nothing.

| Option | Without it |
|---|---|
| `--listen <address>:<port>` | `127.0.0.1:8765`: only the server itself can open ADORE |
| `--tls-cert <file>`, `--tls-key <file>` | HTTP, possible only on `127.0.0.1` |
| `--home <folder>`: data folder | `~/.config/adore` |
| `--root <folder>`: installation folder | `~/apps/adore` |

Paths must not contain spaces, quotes, `%` or backslashes. With another `--root`
or `--home`, use that folder wherever this guide says `~/apps/adore` or
`~/.config/adore`.

Then:

1. Open the address, sign in with **admin** / **admin** and change the password at
   once. Until then everybody who reaches the address can do the same. If that is a
   risk, install without the three options and change the password first. To open ADORE
   from your computer then, run `ssh -L 8765:127.0.0.1:8765 <account>@<server>` there
   and open `http://127.0.0.1:8765`. Afterwards
   [set the address](Administrator_Guide.md#change-the-address-or-the-certificate-path).
2. Sign in to the server again, so that the shell finds `adore-server`. It is a link in
   `~/.local/bin`.
3. Run `adore-server status`. Afterwards you can delete the extracted folder; the
   package was copied.

**Optional sudo rule.** `install` prints a rule that lets the account start and stop
the two services without a password, and nothing else. Open the file with this command
and paste the printed line:

```sh
sudo visudo -f /etc/sudoers.d/adore-server
```

For the account `adore` the line is:

```text
adore ALL=(root) NOPASSWD: /usr/bin/systemctl start adore-web.service, /usr/bin/systemctl stop adore-web.service, /usr/bin/systemctl start adore-web-worker.service, /usr/bin/systemctl stop adore-web-worker.service
```

An update that keeps the unit files needs no more than this rule. Without it, keep the
terminal open during an update: if it closes, `sudo` cannot ask for the password again
and ADORE can stay stopped until the next command.

### Status and logs

```sh
adore-server status
sudo journalctl -u adore-web.service -u adore-web-worker.service -n 100
sudo journalctl -u adore-web.service -u adore-web-worker.service -f
```

`status` changes nothing. It shows the version and commit, both services, the address,
active jobs, project images and problems. It ends with code 0 only when both services
run and are ready, so a monitoring tool can use it.

To repair missing unit files or stopped services, run `adore-server install` without
options. It keeps the saved settings.

The command line of ADORE is `~/apps/adore/current/adore.sh`, for example
`~/apps/adore/current/adore.sh pi verify`. With another data folder, set
`ADORE_HOME=<folder>` before it.

### Renew the certificate

Copy the new files over the old ones, then restart the web interface. Jobs continue.

```sh
install -m 644 new-cert.pem ~/tls/cert.pem
install -m 600 new-key.pem ~/tls/key.pem
sudo systemctl stop adore-web.service
sudo systemctl start adore-web.service
```

ADORE uses the old certificate until this restart. Check `adore-server status` after a
few seconds. If ADORE refuses the new files, `status` shows the reason.

### Change the address or the certificate path

`--replace-units` saves the old unit file in `~/apps/adore/backups/` and replaces it.
Options that you leave out keep their values. Only `--listen 127.0.0.1:<port>` without
the two certificate options also removes the certificate.

```sh
sudo systemctl stop adore-web.service
adore-server install --replace-units --listen 192.0.2.10:18444 --tls-cert ~/tls/cert.pem --tls-key ~/tls/key.pem
```

If the command refuses, the web interface stays stopped. Correct the cause and repeat the
command, or return to the old address with `sudo systemctl start adore-web.service`.

Do not edit the unit files and do not add override files; `adore-server` refuses both.

### Update

Copy the new archive and its `.sha256` file into one folder and go to it. The checksum shows that
the archive is complete, not who made it: take both from a source you trust.

```sh
adore-server update --dry-run adore-<version>-offline-linux-x64.tar.gz
adore-server update adore-<version>-offline-linux-x64.tar.gz
```

ADORE keeps running until these checks have passed:

- The archive is complete and made for this server.
- No job is at work. A job that waits for a person can stay.
- The new release can read the present data. **ADORE never converts data**, so a
  release can refuse the data of another one. Then the installed release stays.
- The unit files are as `adore-server` wrote them. If the new release changes them, the
  command shows the difference and asks. `--replace-units` answers yes.
- The certificate, the free space and `sudo`.

Then the command pauses the pickup of new tickets, stops ADORE, saves the database and
starts the new release. If that release does not work, the old one runs again. At the
end each project is paused or not, as before.

`--wait 60` waits up to 60 minutes for active jobs instead of refusing. `sudo` forgets a
password after some minutes, so a long wait needs the optional sudo rule. If the unit
files change too, it needs `sudo` without a password for all commands.

| Message | Meaning and next step |
|---|---|
| `does not match its checksum file`, `the checksum file ... is missing` | Copy both files again. |
| `ADORE is at work` | The message names the jobs. Try later or use `--wait`. |
| `cannot use the present data` | The new release refuses the data, for the reason shown. Nothing was changed. Keep the installed release and delete nothing. |
| `the unit files change` | Nobody could answer the question, or the answer was no. Check the difference, then use `--replace-units`. |
| `has override files` | Somebody added settings to a service. Remove the files that the message names. |
| `cannot take over from this command` | The two releases do not work together. The message has the command to use, if there is one. |
| `The update failed; returning to ...`, `... runs again` | The new release did not work. The reason is in the last message. The old release runs. |
| `the return to ... failed` | ADORE can be stopped. Correct the cause, then run the command in the message. |
| `Project images with another Pi` | The update worked. See [Project images](Administrator_Guide.md#project-images-after-an-update). |

### After an interruption

If a command was interrupted, for example by a power failure, run
`adore-server status` first. If it shows a problem, run the command that it names.
The next `update`, `rollback` or `install` finishes the interrupted change or undoes it
before it does anything else. `adore-server update` without an archive does only this.

Without a problem in `status`, look at the version: the change is complete or did not
begin. Repeat the command only if it did not begin. A second `rollback` after a complete
one goes back to the newer release. If `status` shows
`ticket pickup paused by adore-server`, run `adore-server update` without an archive.

After an interrupted first installation, repeat the same `install` command.

### Roll back

```sh
adore-server rollback --dry-run
adore-server rollback
```

This returns to the release before the last update, with the same checks, questions
and `--wait` as an update. The present data stays. A second `rollback` returns to the
newer release.

- `there is no previous release`: nothing was updated yet.
- `cannot use the present data`: the previous release refuses the data. You can stay on
  the present release, or go back with a saved database.

**With a saved database.** Each update and rollback prints where it saved the database.
The name of that folder selects it:

```sh
ls ~/apps/adore/backups
adore-server rollback --restore-data 20260131T093000Z --dry-run
adore-server rollback --restore-data 20260131T093000Z
```

You lose everything that was saved in the web interface since then: accounts,
passwords, project access, prices, requests and the audit log. An account that you
disabled later is active again, and an old password works again. **Check the accounts
afterwards.** Requests that waited when it was saved run now. Projects, their settings
and jobs are files; they stay as they are now.

The command shows the time of the backup and asks. `--discard-new-data` answers yes.
The present database is saved first.

### Delete old releases and backups

```sh
adore-server prune --dry-run
adore-server prune
```

`prune` deletes all releases except the current and the previous one, after a question.
`--yes` answers yes. It never deletes backups. They contain password hashes: keep them
private, and delete those that you no longer need by hand:

```sh
rm -r ~/apps/adore/backups/20260131T093000Z
```

### Project images after an update

An update does not rebuild project images. `adore-server status` marks an image as
`OUTDATED` when its Pi is older than the one of the release, and as `NEWER` when it is
newer. Such a project keeps using the Pi in its image.

Rebuild while no container job is active. First the standard image, with Internet
access; for Podman see the note below:

```sh
cd ~/apps/adore/current/python/lib/python3.12/site-packages/adore/_executor_recipe
docker build --build-arg USER_UID=$(id -u) --build-arg USER_GID=$(id -g) --tag adore-executor-base:1.0.0 .
adore-server status
```

Then rebuild your own images that start from it, with their own Dockerfiles. If you use
a new tag, select it in **Settings → Agent and model**. With rootless Podman, leave out
both `--build-arg` options and set `run_args = ["--userns=keep-id"]` in the project.

### Back up and restore the server

The backups of `adore-server` contain only the database `web.db` and replaced unit
files. They do **not** contain projects, settings, job files, credentials or images.
Make your own backup of:

- the data folder;
- project folders outside it, if you chose such places;
- the Git and forge sign-ins of the account, the certificate and its key;
- your own images, or their Dockerfiles;
- the package archive and the output of `adore-server status`.

Stop both services for the copy. First check that `status` shows no active job. With
another data folder, use its parent folder instead of `~/.config` and its name instead
of `adore`.

```sh
adore-server status
sudo systemctl stop adore-web.service
sudo systemctl stop adore-web-worker.service
(umask 077; tar -C ~/.config -czf ~/adore-data.tar.gz adore)
sudo systemctl start adore-web.service
sudo systemctl start adore-web-worker.service
```

Keep the file private: it contains credentials. Restore it with the same release that
wrote it; another one can refuse it.

**On the same server:**

```sh
sudo systemctl stop adore-web.service
sudo systemctl stop adore-web-worker.service
mv ~/.config/adore ~/.config/adore.old
tar -C ~/.config -xzf ~/adore-data.tar.gz
sudo systemctl start adore-web.service
sudo systemctl start adore-web-worker.service
```

After a few seconds `adore-server status` must show `ready`.

**On a new server**, use the same account name and the same paths. Prepare the host,
put back the other parts of the backup and extract the package. Then run in its folder, with the same
`--home` and `--root` if you used them before:

```sh
mkdir -p ~/.config
tar -C ~/.config -xzf ~/adore-data.tar.gz
./adore-server.sh install --listen 192.0.2.10:18443 --tls-cert ~/tls/cert.pem --tls-key ~/tls/key.pem
```

Tickets and PRs/MRs do not go back. Compare them with the jobs after a restore.

### Common failures

| Message | Next step |
|---|---|
| `cannot listen on ...: Permission denied` | Use a port from 1024 up. |
| `another ADORE already uses ...`, `started with start-adore.sh` | Stop that ADORE first; only one may use the data folder. |
| `... exists with other content` | The unit file is not the one that this command would write. If it is your own older service, stop it and add `--replace-units`; the old file is saved. |
| `has override files` | `install` does not save these files. Copy them, move their folder away, for example to `/etc/systemd/system/adore-web.service.d.old`, run `sudo systemctl daemon-reload` and repeat the command. |
| `owned by another account` | Run the `chown` command from the message, or move the named files out of the folder. |
| `Web:` or `Worker: failed` in `status` | The reason is below it. Correct it; systemd starts the service again. |
| `no answer`, `not ready` | ADORE has just started: repeat `status` after a few seconds. Otherwise see the lines `Web:` and `Worker:` and the log. |
| `does not start with the server`, `not installed`, `stopped` | Run `adore-server install`. |
| `was changed after the installation` | Somebody edited the unit file. Stop that service, then run `adore-server install --replace-units`. |
| `attempt to write a readonly database` | ADORE was killed while it wrote. Start both services once, then repeat the command. |
| `cannot use Docker or Podman` | Give the account access to one of them, then restart both services. |
| `another adore-server command is at work` | Wait for it. |

### Remove ADORE from the server

```sh
sudo systemctl disable --now adore-web.service adore-web-worker.service
sudo rm /etc/systemd/system/adore-web.service /etc/systemd/system/adore-web-worker.service
sudo systemctl daemon-reload
rm -r ~/apps/adore ~/.local/bin/adore-server
```

This also deletes the backups in `~/apps/adore`. The data folder stays. Remove the sudo
rule too, if you added it: `sudo rm /etc/sudoers.d/adore-server`.

## Pi installed on the server

The Windows/Linux **offline** delivery includes Node 22.23.4, Pi 1.11.0, pi-web-access 0.46.0,
fd and ripgrep. Extract the complete archive; `adore pi verify` checks these
files offline. `adore pi install` verifies the bundled runtime without downloading
or copying it into user data. The smaller **online** delivery and source-checkout installations need
Node.js 22.23.4 or later in the 22.x line with npm, then `adore pi install`
(registry access required) and `adore pi verify` as the service account. Choose **Installed on the server**, confirm the current account,
and configure the provider and model. Save the project key in **Provider API
key** if required. Set **Project tools PATH** only when the job needs different
tool directories. ADORE starts the pinned Pi installation through its managed
Node executable and ignores the account's personal Pi settings and sign-in.

Windows uses an owned Job Object. On Linux, `adore-server` prepares the process
control that native jobs need. With another start method, set `ADORE_LOCAL_CGROUP_ROOT`
in the service environment to the absolute path of a writable, delegated cgroup v2
root. Run the service inside that subtree with permission to create child cgroups
and use `cgroup.kill`. Setting the path alone does not grant those permissions.

Project code can access what that OS account permits. Prepare tools, versions,
SDKs and libraries on the execution machine and use an appropriately restricted
account. A Git worktree is not a host sandbox.

## Container executors

Prepare Docker or Podman and an image containing Python, sh, the pinned Pi runtime
and the project tools. ADORE uses a locally available image and never pulls a missing
one. Creating or importing a container project builds ADORE's standard executor base
and egress proxy images when it uses them and they are missing; an existing image is
kept, also after an update. Build and verify project images outside the interface.
The in-app **Executors and models** help contains the image preparation guidance.

Choose the container runtime and image during setup or through the reviewed
**Settings → Agent and model** flow. Check the host prerequisites and use
**Test AI connection** separately when you want to check real model access.
That test contacts the configured provider and may incur usage charges.

## Credentials and accounts

Enter references, not passwords or token values, in ordinary setup fields.
Forge authentication belongs to the forge CLI or the dedicated repository
connection controls. Provider API keys belong in the dedicated provider-key
controls or the documented protected environment configuration. Keep secrets out
of repository files, container images, tickets and copied diagnostic messages.

Change the initial administrator password and create individual web accounts.
Assign developers access only to their intended projects. Web accounts control
interface access; they do not select the OS account used by the executor.

## Data and backups

The default data directory is `%APPDATA%\adore` on Windows and
`$XDG_CONFIG_HOME/adore` (normally `~/.config/adore`) on Linux. `ADORE_HOME` or an
explicit launch `--home` can select another location. Use the same home when
stopping the application.

Stop ADORE before you copy or restore its data: with the stop command of the package,
or on a server as in [Back up and restore the server](Administrator_Guide.md#back-up-and-restore-the-server).
Copy the whole data directory, including `web.db`, its initialization marker, profiles
and run state. Include any external project state directories selected in the
configuration. Protect backups as credentials: they can contain sessions,
password hashes and operational secrets.

A build accepts only its current stored formats. A refused store names the
database/marker or run directory the operator can delete to start fresh.
Do not reinterpret older data or delete it automatically. Do not remove the
initialization marker to recreate an admin user. Do not restore only the database
by hand; on a server, [`rollback --restore-data`](Administrator_Guide.md#roll-back) does it with checks.

## Fresh web database during pre-release

The web schema identifier remains 1; its table definitions describe only the
current build. There are no migrations, compatibility readers or automatic
resets. A matching identifier does not make an incomplete structure acceptable.

For an explicitly chosen reset, stop both the web and worker services, then
remove `ADORE_HOME/web.db` and `ADORE_HOME/web.db.initialized`. Remove any
`web.db-wal`, `web.db-shm` or `web.db-journal` sidecars only after both services
have stopped. Restart with the same home; the new database uses the current
structure and initial admin/admin sign-in. Web accounts, sessions, permissions,
preferences and command/change history reset. Project profiles, credentials
stored outside the web database, job state and Pi conversations are separate
and remain on disk. Recreate any required web accounts and project grants.

## Storage and retained job history

**Administration → System status** groups storage availability and free capacity
below Workers. Audit retention limits administrative events only; it does not
expire job records or Pi conversations. Cancelling a job releases verified working
resources and keeps recorded evidence. Restarting a cancelled job retains that
history and allocates a fresh execution, so retained data can continue to grow.

Use `adore --profile NAME delete RUN_ID --force` for an explicitly selected old
execution after inspection. It verifies owned-resource cleanup before removing
state. `cleanup` reclaims eligible resources rather than deleting retained job
history. There is no automatic job-history expiry or individual GUI Delete action.

## Access from other computers

The portable start command listens on loopback. On Linux, use
[`adore-server`](Administrator_Guide.md#linux-server) for access from other computers. Jobs still run on the
ADORE host.

On Windows, run these two commands in the package folder, each in its own window,
with the same data folder:

```powershell
python\python.exe -I -B -m adore.web.server --home <data-folder> --host 192.0.2.10 --port 18443 --tls-cert <file> --tls-key <file>
python\python.exe -I -B -m adore.web.commands --home <data-folder>
```

Change the initial administrator password on loopback before you open the address.

### Certificate and key

- Both files are PEM. The certificate file holds the server certificate first, then
  its chain, and never the key: ADORE does not check who can read this file.
  ADORE creates no certificates.
- The key has no passphrase, belongs to the account that runs ADORE and has mode
  `0600`. ADORE refuses a key that other accounts can open. A symbolic link is
  allowed; the file behind it counts.
- On Windows, ADORE cannot check this and prints a warning. Restrict the key to the
  service account in the file's security settings.
- Restart the web service after a renewal; it keeps the old certificate until then.
- Forwarding headers are ignored. Do not put a proxy in front of this address.

### A reverse proxy in front of ADORE

Without a certificate, ADORE serves plain HTTP on loopback only; on a Linux server,
use `--listen 127.0.0.1:8765` without the certificate options. Run the TLS proxy on the
same host and let it overwrite `X-Forwarded-Proto` and `X-Forwarded-For`; ADORE trusts these headers from loopback.

## Command line

For command help, use **ADORE.cmd --help** on Windows or **./adore.sh --help** on
Linux. The package-root README documents launcher arguments. The in-app help
covers normal project operations; the source repository retains the exhaustive
configuration, deployment and CLI references for specialized administration.

[Back to the user guide](README.md) · [Troubleshooting](Troubleshooting.md)

## New-job workflow default

In project Settings > Implementation, **Default workflow** selects automatic AEGIS
detection (`auto`) or Direct (`direct`) for new jobs. Manual Start and Restart
allow a per-job choice; Retry keeps the saved workflow. The fixed pre-release
schema and explicit reset procedure are described above.
