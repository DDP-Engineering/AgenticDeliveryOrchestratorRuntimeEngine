"""Show the state of the installation without changing anything."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re

from .checks import default_root, service_account
from .layout import (
    BUNDLE,
    Account,
    Layout,
    ServerError,
    Settings,
    read_deployment,
    read_release,
    say,
)
from .services import (
    UNIT_FOLDER,
    UNITS,
    WEB,
    WORKER,
    Service,
    health,
    override_files,
    read_service,
    read_unit,
    readiness,
    render_units,
    run,
    service_log,
)
from .switch import read_change
from .work import own_pauses, read_active_work

PI_PACKAGE_FILE = "/opt/pi/lib/node_modules/@earendil-works/pi-coding-agent/package.json"


def image_pi_version(runtime: list[str], image: str) -> tuple[str, str]:
    """
    Read the Pi version inside an image from a short-lived container without network.
    Returns: The version, or an empty text and the reason.
    """
    try:
        found = run([*runtime, "image", "inspect", "--format", "{{.Id}}", image], timeout=20)
        if found.returncode:
            text = found.stderr.lower()
            missing = "no such image" in text or "image not known" in text
            return "", ("the image is not present" if missing else
                        f"{runtime[0]} cannot be used: "
                        + (found.stderr.strip().splitlines() or ["no message"])[-1])
        result = run([*runtime, "run", "--rm", "--pull=never", "--network", "none",
                      "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
                      "--entrypoint", "cat", image, PI_PACKAGE_FILE], timeout=60)
        version = json.loads(result.stdout)["version"] if result.returncode == 0 else None
    except (ServerError, ValueError, KeyError, TypeError) as error:
        return "", str(error)
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        return "", "the image contains no Pi of ADORE"
    return version, ""


def read_images(home: Path, pi_version: str) -> list[str]:
    """
    Describe the image of each project and mark those older or newer than the release.
    home: ADORE data folder.
    pi_version: Pi version of the running release; empty when unknown.
    """
    from adore.config import load_config
    from adore.doctor import inventory_runtime_argv
    from adore.profiles import ProfileStore

    profiles = ProfileStore(home)
    found: list[tuple[str, str, tuple[str, ...]]] = []
    lines = []
    for profile in profiles.list_profiles():
        if profile.archived:
            continue
        try:
            config = load_config(profiles.config_path(profile.name))
        except (OSError, ValueError, TypeError) as error:
            lines.append(f"{profile.name}: cannot read the configuration ({error})")
            continue
        if config.execution.backend == "local":
            lines.append(f"{profile.name}: none, jobs run natively on this server")
            continue
        runtime = inventory_runtime_argv(config.container.runtime.strip())
        image = config.container.image
        if not runtime or not image or image.startswith("-"):
            lines.append(f"{profile.name}: {image or 'no image'}, cannot be inspected")
            continue
        found.append((profile.name, image, tuple(runtime)))
    unique = sorted({(image, runtime) for _, image, runtime in found})
    with ThreadPoolExecutor(max_workers=4) as pool:
        versions = dict(zip(unique, pool.map(
            lambda item: image_pi_version(list(item[1]), item[0]), unique), strict=True))
    for name, image, runtime in found:
        version, problem = versions[image, runtime]
        text = f"Pi {version}" if version else f"Pi version unknown: {problem}"
        if version and pi_version and _numbers(version) < _numbers(pi_version):
            text += f", OUTDATED: this release has Pi {pi_version}"
        elif version and pi_version and _numbers(version) > _numbers(pi_version):
            text += f", NEWER: this release has Pi {pi_version}"
        lines.append(f"{name}: {image}, {text}")
    return sorted(lines)


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def describe_service(service: Service, folder: Path | None) -> tuple[str, bool]:
    """
    Say in one line how a service is.
    folder: The release that it should run from.
    Returns: The text and whether the service is as it should be.
    """
    values, good = service.values, False
    if values["LoadState"] == "not-found" and not service.active:
        return "not installed", False
    if service.running:
        text = f"running since {values['ActiveEnterTimestamp']}, process {service.pid}"
        running = service.release_folder()
        good = running is not None and running == folder
        if running is None:
            text += ", its folder cannot be read"
        elif not good:
            text += f", but from {running}"
        if values["NRestarts"] not in ("", "0"):
            text += f", restarts after a failure: {values['NRestarts']}"
    elif service.crashed:
        text = f"failed ({values['Result']}, {service.ending})"
        if values["ActiveState"] != "failed":
            text += ", systemd tries again every few seconds"
    elif values["ActiveState"] == "inactive":
        text = "stopped"
    else:
        text = values["ActiveState"]
    if not service.enabled:
        text += ", does not start with the server"
        good = False
    if values["LoadState"] != "loaded":
        text += f" ({values['LoadState']})"
        good = False
    return text, good


def status(args: argparse.Namespace) -> int:
    """
    Show the installation without sudo and without changing anything.
    Returns: 0 when both services run from the current release and are ready, otherwise 1.
    """
    account = service_account()
    layout = Layout(args.root.expanduser().resolve() if args.root else default_root(account))
    services = {unit: read_service(unit) for unit in UNITS}
    name = layout.current_name()
    if name is None:
        say(f"ADORE is not installed in {layout.root}")
        for unit, service in services.items():
            if service.values["LoadState"] != "not-found":
                say(f"{unit} exists, but does not belong to this folder: "
                    f"{service.values['FragmentPath'] or 'no unit file'}")
        return 1
    folder, problems = layout.releases / name, []
    pi_version = ""
    try:
        release = read_release(folder)
        pi_version = release.pi_version
        say(release.title)
    except ServerError as error:
        say("ADORE, version and commit unknown")
        problems.append(str(error))
    try:
        deployment = read_deployment(layout)
        if deployment is None:
            problems.append(f"{layout.record} is missing; the installation was not finished. "
                            "Run install again with all its options")
        elif deployment.current != name:
            problems.append(f"{layout.record} names the release {deployment.current}, but "
                            f"{layout.current} points to {name}")
        if change := read_change(layout):
            problems.append(f"the {change.title} was interrupted, or is at work now. Finish or "
                            f"undo it with: {layout.current / 'adore-server.sh'} {change.kind}")
    except ServerError as error:
        deployment = None
        problems.append(str(error))
    say(f"Release:      {folder}")
    previous = (deployment.previous or "none") if deployment else "unknown"
    if deployment and deployment.previous and not (layout.releases / previous).is_dir():
        previous += " (its folder is missing)"
    say(f"Previous:     {previous}")
    say(f"Address:      {deployment.settings.url if deployment else 'unknown'}")
    say(f"Data:         {deployment.settings.home if deployment else 'unknown'}")
    healthy = not problems
    for label, unit in (("Web:", WEB), ("Worker:", WORKER)):
        service = services[unit]
        text, good = describe_service(service, folder.resolve())
        healthy = healthy and good
        say(f"{label:<13} {text}")
        if service.crashed:
            lines = service_log(service) or [f"see: sudo journalctl -u {unit} -n 50"]
            for line in lines:
                say(f"{'':<13} {line}")
        if overrides := override_files(unit):
            problems.append(f"{unit} is changed by {', '.join(overrides)}")
        elif deployment and service.values["LoadState"] != "not-found":
            problems += changed_unit(layout, deployment.settings, account, service)
    if layout.current.resolve() != BUNDLE:
        say(f"Units:        not compared, use {layout.current / 'adore-server.sh'}")
    if deployment is None:
        for label in ("Health:", "Readiness:", "Active jobs:", "Images:"):
            say(f"{label:<13} unknown")
    else:
        alive, ready = health(deployment.settings), readiness(deployment.settings)
        healthy = healthy and alive == "alive" and ready == "ready"
        say(f"Health:       {alive}\nReadiness:    {ready}")
        show_work(deployment.settings.home, pi_version)
    for problem in problems:
        say(f"Problem:      {problem}")
    return 0 if healthy and not problems else 1


def changed_unit(layout: Layout, settings: Settings, account: Account,
                 service: Service) -> list[str]:
    """Report a unit file that is not the one of this release or not the one in use."""
    path = UNIT_FOLDER / service.unit
    try:
        text = read_unit(service.unit).text
        if text is None:
            return [f"{path} is missing"]
        # Only the installed release knows its own unit text.
        if (layout.current.resolve() == BUNDLE
                and text != render_units(layout, settings, account)[service.unit]):
            return [f"{path} was changed after the installation"]
        if service.values["NeedDaemonReload"] == "yes":
            return [f"systemd still uses an earlier content of {path}; run install again"]
    except (ServerError, OSError) as error:
        return [str(error)]
    return []


def show_work(home: Path, pi_version: str) -> None:
    """Print active jobs and project images; what cannot be read is named."""
    try:
        work = read_active_work(home)
        unread = f"cannot read {'; '.join(work.problems)}" if work.problems else ""
        lines = work.jobs + ([unread] if unread else []) or ["none"]
        if work.running or work.waiting:
            lines.append(f"operations: {work.running} running, {work.waiting} waiting")
    except (OSError, ValueError, RuntimeError) as error:
        lines = [f"cannot be read ({error})"]
    try:
        if paused := own_pauses(home):
            lines.append(f"ticket pickup paused by adore-server: {', '.join(paused)}. If none is "
                         "at work, resume it with: adore-server update")
    except (OSError, ValueError, RuntimeError) as error:
        lines.append(f"pauses cannot be read ({error})")
    say(f"Active jobs:  {lines[0]}")
    for line in lines[1:]:
        say(f"{'':<13} {line}")
    try:
        images = read_images(home, pi_version) or ["none, no projects"]
    except (OSError, ValueError, RuntimeError) as error:
        images = [f"cannot be read ({error})"]
    say(f"Images:       {images[0]}")
    for line in images[1:]:
        say(f"{'':<13} {line}")
