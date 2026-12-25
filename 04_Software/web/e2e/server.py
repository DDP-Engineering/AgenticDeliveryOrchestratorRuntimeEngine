"""
Isolated real-API server for offline browser regression tests.
Creates disposable profiles and identities; all external command
            boundaries use injected runners. Serves the dedicated E2E build.
"""

from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep

from adore.config import default_config
from adore.preparation import resolve_plan
from adore.profiles import ProfileStore
from adore.state import RunState, StateStore, derive_run_id
from adore.util import CommandResult
import adore.web.app as web_app
from adore.web.commands import CommandWorker
from adore.web.configuration import ConfigurationWorker
from adore.web.ownership import WorkerOwner
import adore.web.store as web_store
from adore.web.store import WebStore
from adore.wizard import run_wizard
from argon2 import PasswordHasher
from fastapi import BackgroundTasks, HTTPException, Request
import uvicorn

SOFTWARE = Path(__file__).resolve().parents[2]


def fixture_run(*args, **kwargs) -> RunState:
    """Build current-schema offline job evidence without external commands."""
    run = RunState(*args, **kwargs)
    run.execution = {
        "plan": resolve_plan(default_config()), "resource": {}, "status": "not-required",
        "attempts": 0, "steps": [], "history": [], "reprepare": False,
    }
    return run


def offline_probe(_argv, **_kwargs) -> CommandResult:
    """Reject every setup/readiness probe without invoking host tools."""
    return CommandResult(exit_code=127)


def offline_wizard(*args, **kwargs):
    """Keep project-creation probes on the same simulated boundary."""
    kwargs["runner"] = offline_probe
    return run_wizard(*args, **kwargs)


def simulated_command(argv: list[str], _env: dict[str, str]) -> int:
    """
    Simulate a conductor exit without launching an external process.

    argv: Fixed conductor command produced by the real worker.
    _env: Isolated environment supplied by the worker.
    Returns: Zero for tickets 42 and 44, idle polls and pickup control; seven for ticket 43.
    Raises ValueError: An unexpected command reaches the fake boundary.
    """
    workflow = None
    if "--workflow" in argv:
        index = argv.index("--workflow")
        workflow = argv[index + 1]
        argv = argv[:index] + argv[index + 2:]
    if argv[-2:] == ["run", "--once"]:
        return 0
    if argv[-1] in {"pause", "resume"} and argv[-3] == "--profile":
        # Pickup control changes only local state, as `adore pause/resume` does.
        state = StateStore(Path(os.environ["ADORE_HOME"]) / "state" / argv[-2])
        state.pause() if argv[-1] == "pause" else state.resume()
        return 0
    if argv[-4:-1] == ["run", "--once", "--ticket"]:
        if argv[-1] in {"42", "44"}:
            profiles = ProfileStore(Path(_env["ADORE_HOME"]))
            project = argv[argv.index("--profile") + 1]
            profile = profiles.load(project)
            state = StateStore(profile.store_root or profiles.default_store_root(project))
            ticket = int(argv[-1])
            run_id = derive_run_id("gitlab", "group/subgroup/project", ticket)
            run = fixture_run(run_id, ticket, workflow=workflow or "direct",
                              stage="frame" if workflow == "aegis" else "build")
            with state.run_lock(run_id):
                state.save(run)
                state.save_ticket(run_id, {"iid": ticket, "title": f"Offline ticket {ticket}"})
                state.journal(run_id, "picked", ticket=ticket)
                context = json.loads(_env["ADORE_WORKER_CONTEXT"])
                owner = WorkerOwner(
                    context["owner_id"], context["owner_generation"], context["role"],
                    context["project_id"], context["run_id"])
                web = WebStore(profiles.home / "web.db")
                run_owner = web.register_worker("run", project_id=owner.project_id, run_id=run_id)
                web.acknowledge_start(
                    context["operation_id"], owner=owner,
                    generation=context["generation"], run_id=run_id, run_owner=run_owner)
                run.lifecycle, run.stage = "done", "done"
                state.save(run)
                web.clear_worker(run_owner)
            return 0
        if argv[-1] == "43":
            return 7
    if argv[-2] in {"retry", "cancel"} and argv[-1].startswith("ux-"):
        if argv[-2] == "cancel":
            profiles = ProfileStore(Path(_env["ADORE_HOME"]))
            project = argv[argv.index("--profile") + 1]
            profile = profiles.load(project)
            state = StateStore(profile.store_root or profiles.default_store_root(project))
            run = state.load(argv[-1])
            run.lifecycle = "cancelled"
            state.save(run)
        return 7 if argv[-2] == "retry" else 0
    raise ValueError("unsupported offline test command")


def main() -> None:
    """
    Run the temporary API and fake-boundary worker on loopback.

    Note: Inherited ADORE_HOME is replaced before profiles or the worker exist.
    Raises RuntimeError: A failed worker prevents server readiness.
    """
    # This disposable process keeps real password checks without production hashing
    # cost on every authenticated request. Python auth contracts retain that cost.
    web_store._HASHER = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1)
    with TemporaryDirectory(prefix="adore-e2e-") as directory:
        home = Path(directory)
        os.environ["ADORE_HOME"] = str(home)
        # Browser fixtures must never inspect the operator's CLI authentication files.
        isolated_home = home / "isolated-cli"
        isolated_home.mkdir()
        for key in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "XDG_CONFIG_HOME",
                    "GH_CONFIG_DIR", "GLAB_CONFIG_DIR"):
            os.environ[key] = str(isolated_home)
        for key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN",
                    "GITLAB_TOKEN", "GITLAB_ACCESS_TOKEN", "OAUTH_TOKEN", "OPENAI_API_KEY",
                    "BRAVE_API_KEY", "TAVILY_API_KEY"):
            os.environ.pop(key, None)
        profiles = ProfileStore(home)
        for name in ("alpha", "beta"):
            root = home / "state" / name
            profiles.create(name, repo=f"offline/{name}", store_root=str(root), platform="gitlab")
            text = (SOFTWARE / "config.example.toml").read_text(encoding="utf-8")
            text = text.replace('store_root = ".adore"',
                                f'store_root = "{root.as_posix()}"')
            profiles.config_path(name).write_text(text, encoding="utf-8")
            state = StateStore(root)
            state.pause()
            state.save(fixture_run(run_id="historical-job", ticket_iid=1, lifecycle="done"))
            # A failed job for fixture ticket 24, so the ticket browser offers Retry.
            state.save(fixture_run(run_id=derive_run_id("gitlab", "group/subgroup/project", 24),
                                ticket_iid=24, lifecycle="failed"))

        web_app._STATIC = SOFTWARE / "web" / ".e2e-dist"
        web_app.run_wizard = offline_wizard
        clone = home / "fixture-clone"
        (clone / ".git").mkdir(parents=True)
        (clone / ".agentic").mkdir()
        for filename in ("aegis.py", "aegis.toml"):
            # REUSE-IgnoreStart
            (clone / ".agentic" / filename).write_text(
                "# Copyright (c) 2026 DDP Engineering\n"
                "# This software is licensed under the PolyForm Noncommercial License 1.0.0.\n"
                "# Commercial use requires a separate commercial license.\n"
                "# See LICENSE.txt. SPDX-License-Identifier: "
                "LicenseRef-PolyForm-Noncommercial-1.0.0\n", encoding="utf-8")
            # REUSE-IgnoreEnd
        workflow_clones = {}
        for workflow, name in (("direct", "direct-fixture"), ("aegis", "aegis-only-fixture"),
                               ("child", "child-fixture"), ("empty", "empty-fixture")):
            folder = home / "repos" / name
            (folder / ".git").mkdir(parents=True)
            (folder / ".git" / "config").write_text(
                '[remote "origin"]\n'
                f'\turl = ssh://git@forge.e2e.invalid:2222/offline/{name}.git\n',
                encoding="utf-8")
            if workflow != "empty":
                manifest = (folder / "service" / "go.mod" if workflow == "child"
                            else folder / "go.mod")
                manifest.parent.mkdir(exist_ok=True)
                manifest.write_text("module fixture\n", encoding="utf-8")
            if workflow == "aegis":
                (folder / ".agentic").mkdir()
                # REUSE-IgnoreStart
                (folder / ".agentic" / "aegis.py").write_text(
                    "# Copyright (c) 2026 DDP Engineering\n"
                    "# This software is licensed under the PolyForm Noncommercial License 1.0.0.\n"
                    "# Commercial use requires a separate commercial license.\n"
                    "# See LICENSE.txt. SPDX-License-Identifier: "
                    "LicenseRef-PolyForm-Noncommercial-1.0.0\n", encoding="utf-8")
                # REUSE-IgnoreEnd
            workflow_clones[workflow] = str(folder)
        probe_mode = {"mode": "failed"}
        # Offline forge tickets shared by the fixture projects (their configs keep the
        # example repository); Stop really removes the ready label here.
        forge_issues = [
                {"iid": 21, "title": "Add export button",
                 "description": "Export the table.\n- [ ] CSV",
                 "labels": ["agent-ready", "P2"], "author": {"username": "ana"}, "state": "opened",
                 "web_url": "https://gitlab.example/offline/alpha/-/issues/21",
                 "created_at": "2026-10-01T10:00:00Z", "updated_at": "2026-10-02T10:00:00Z"},
                {"iid": 22, "title": "<img src=x onerror=alert(1)> Fix login",
                 "description": "<script>window.__ticketInjected = true</script>Steps",
                 "labels": ["P2"], "author": {"username": "ion"}, "state": "opened",
                 "web_url": "javascript:alert(1)",
                 "created_at": "2026-10-01T11:00:00Z", "updated_at": "2026-10-03T10:00:00Z"},
                {"iid": 23, "title": "Paused migration", "description": "Waiting.",
                 "labels": ["agent-hold"],
                 "author": {"username": "ana"}, "state": "opened", "web_url": "",
                 "created_at": "2026-10-01T12:00:00Z", "updated_at": "2026-10-03T11:00:00Z"},
                {"iid": 24, "title": "Retry the flaky build", "description": "Failed once.",
                 "labels": ["P2"],
                 "author": {"username": "ion"}, "state": "opened", "web_url": "",
                 "created_at": "2026-10-01T13:00:00Z", "updated_at": "2026-10-03T12:00:00Z"},
                {"iid": 25, "title": "Unlabelled idea", "description": "Try it.", "labels": [],
                 "author": {"username": "ana"}, "state": "opened", "web_url": "",
                 "created_at": "2026-10-01T14:00:00Z", "updated_at": "2026-10-03T13:00:00Z"},
                {"iid": 43, "title": "Rejected by the engine", "description": "Fails.",
                 "labels": ["agent-ready", "P2"],
                 "author": {"username": "ana"}, "state": "opened", "web_url": "",
                 "created_at": "2026-10-01T15:00:00Z", "updated_at": "2026-10-03T14:00:00Z"},
                {"iid": 44, "title": "Queue me", "description": "Succeeds.",
                 "labels": ["agent-ready", "P2"],
                 "author": {"username": "ion"}, "state": "opened", "web_url": "",
                 "created_at": "2026-10-01T16:00:00Z", "updated_at": "2026-10-03T15:00:00Z"},
        ]
        forge_notes = {
            21: [{"id": 1, "body": "Please keep **bold** headers", "author": {"username": "ana"},
                  "created_at": "2026-10-02T09:00:00Z"},
                 {"id": 2, "body": "added ~agent-ready label", "author": {"username": "bot"},
                  "created_at": "2026-10-02T09:01:00Z", "system": True}],
            22: [{"id": 3, "body": "<b onclick=alert(1)>urgent</b>", "author": {"username": "ion"},
                  "created_at": "2026-10-03T09:00:00Z"}],
        }

        def fixture_forge(argv):
            """Answer glab issue reads and label edits from the offline fixture."""
            issues = forge_issues
            if argv[:3] == ["glab", "issue", "list"]:
                return CommandResult(argv=argv, stdout=json.dumps(issues))
            if argv[:3] in (["glab", "issue", "view"], ["glab", "issue", "update"]):
                match = [item for item in issues if item["iid"] == int(argv[3])]
                if not match:
                    return CommandResult(argv=argv, exit_code=1, stderr="404 Not Found")
                if argv[2] == "update":
                    removed = {argv[i + 1] for i, word in enumerate(argv) if word == "--unlabel"}
                    added = [argv[i + 1] for i, word in enumerate(argv) if word == "--label"]
                    labels = [label for label in match[0]["labels"] if label not in removed]
                    match[0]["labels"] = labels + [label for label in added if label not in labels]
                    return CommandResult(argv=argv, stdout="")
                return CommandResult(argv=argv, stdout=json.dumps(match[0]))
            if argv[:2] == ["glab", "api"] and "/notes" in argv[2]:
                iid = int(argv[2].split("/issues/")[1].split("/")[0])
                return CommandResult(argv=argv, stdout=json.dumps(forge_notes.get(iid, [])))
            return None

        def fixture_probe(argv, **_kwargs):
            """Simulate explicit readiness without any external services."""
            if argv[:1] == ["glab"]:
                answer = fixture_forge(list(argv))
                if answer is not None:
                    return answer
            if argv[:2] in (["glab", "api"], ["tea", "api"]) and any(
                    re.fullmatch(r"(repos/[^/]+/[^/]+|projects/[^/]+)/labels", part.split("?")[0])
                    for part in argv):
                # Repository labels: agent-ready exists, every other label is created;
                # a repository named labels-fail cannot be read.
                if any("labels-fail" in part for part in argv):
                    return CommandResult(argv=argv, exit_code=1, stderr="503 Service Unavailable")
                status = "HTTP/1.1 200 OK"
                if "--method" in argv and argv[argv.index("--method") + 1] == "POST":
                    return CommandResult(argv=argv, stdout="{}", stderr=status)
                return CommandResult(argv=argv, stdout=json.dumps([{"name": "agent-ready"}]),
                                     stderr=status)
            if argv[1:2] == ["images"]:
                # The server's images: docker lists three, podman cannot be queried.
                if argv[0] != "docker":
                    return CommandResult(argv=argv, exit_code=125, stderr="no podman")
                return CommandResult(argv=argv, stdout="adore-executor-base:1.0.0\n"
                                     "adore-executor-base:pi-0.87.1\n<none>:<none>\n"
                                     "adore-test:latest\n")
            if argv[:2] == ["git", "ls-remote"]:
                # A repository URL read: unreachable hosts fail, others report a main branch.
                if "unreachable" in argv[argv.index("--") + 1]:
                    return CommandResult(argv=argv, exit_code=128, stderr="Permission denied")
                return CommandResult(argv=argv, stdout="ref: refs/heads/main\tHEAD\n"
                                     + "c" * 40 + "\tHEAD\n"
                                     + "c" * 40 + "\trefs/heads/main\n"
                                     + "d" * 40 + "\trefs/heads/develop\n"
                                     + "e" * 40 + "\trefs/heads/task/interface\n")
            if argv[:3] == ["tea", "logins", "list"]:
                return CommandResult(argv=argv, stdout=json.dumps(
                    [{"name": "fixture", "url": "http://forge.e2e.invalid:3000"}]))
            if argv[:2] == ["git", "clone"]:
                # Direct and py-only repositories exercise enrollment without installing AEGIS.
                dest = Path(argv[-1])
                (dest / ".git").mkdir(parents=True)
                (dest / ".git" / "config").write_text(
                    f'[remote "origin"]\n\turl = {argv[-2]}\n', encoding="utf-8")
                if "/direct-" not in argv[-2]:
                    (dest / ".agentic").mkdir()
                    items = (("aegis.py",) if "/aegis-only-" in argv[-2]
                             else ("aegis.py", "aegis.toml"))
                    for item in items:
                        # REUSE-IgnoreStart
                        (dest / ".agentic" / item).write_text(
                            "# Copyright (c) 2026 DDP Engineering\n"
                            "# This software is licensed under the "
                            "PolyForm Noncommercial License 1.0.0.\n"
                            "# Commercial use requires a separate commercial license.\n"
                            "# See LICENSE.txt. SPDX-License-Identifier: "
                            "LicenseRef-PolyForm-Noncommercial-1.0.0\n", encoding="utf-8")
                        # REUSE-IgnoreEnd
                return CommandResult(argv=argv)
            if argv[:1] == ["git"] and "-C" in argv:
                recipe = ("jobs:\n  setup:\n    container:\n"
                          "      image: adore-executor-project:latest\n    steps:\n"
                          "      - name: Install project dependencies\n"
                          "        run: uv sync --locked\n")
                if "rev-parse" in argv:
                    output = "a" * 40
                elif "ls-tree" in argv:
                    output = f"100644 blob {'b' * 40}\tprepare.yml\x00"
                elif "-s" in argv:
                    output = str(len(recipe.encode()))
                else:
                    output = recipe
                return CommandResult(argv=argv, stdout=output)
            return CommandResult(argv=argv, exit_code=(
                127 if probe_mode["mode"] == "failed" else 0), stdout="fixture-1.0")

        # Sign-in runs the managed native helper; the fixture stands in for Node/Pi.
        import adore.pi_installation as pi_installation
        managed = pi_installation.ManagedPi(home / "fixture-node", home / "fixture-pi")
        pi_installation.verify_pi = lambda **_kwargs: managed
        chatgpt_fixture = {"approve_after": "4"}

        def fixture_chatgpt(argv, **kwargs):
            """Start the offline ChatGPT helper: native argv is node, script, then the helper's own."""
            argv = [str(part) for part in argv]
            directory = kwargs["env"]["PI_CODING_AGENT_DIR"]
            return subprocess.Popen(  # noqa: S603 - fixed offline test helper
                [sys.executable, "-I", str(SOFTWARE / "tests" / "fake_chatgpt_helper.py"),
                 "--dir", directory, "--approve-after", chatgpt_fixture["approve_after"], *argv[2:]],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

        app = web_app.create_app(home, probe_runner=fixture_probe, chatgpt_popen=fixture_chatgpt,
                                environment_runner=lambda argv, **kwargs: CommandResult(argv=argv))

        @app.post("/__e2e__/provider")
        def provider_fixture(request: Request, value: str) -> dict:
            """
            Switch fixture project alpha between an API key and the ChatGPT subscription.
            request: Test-control header, never present in the shipped API.
            value: `chatgpt` or `openai`.
            Returns: The provider now configured.
            Raises HTTPException: For a missing header or an unsupported value.
            """
            if request.headers.get("X-ADORE-E2E") != "local-test" or value not in {
                    "chatgpt", "openai"}:
                raise HTTPException(403, "test runner header and supported provider required")
            path = profiles.config_path("alpha")
            text = path.read_text(encoding="utf-8")
            model = "gpt-5.6-luna" if value == "chatgpt" else "gpt-5.5"
            text = re.sub(r'(?m)^provider = "(?:openai|chatgpt)"$', f'provider = "{value}"',
                          text, count=1)
            text = re.sub(r'(?m)^model = "(?:gpt-5[.]5|gpt-5[.]6-luna)"$', f'model = "{model}"',
                          text, count=1)
            path.write_bytes(text.encode("utf-8"))
            return {"provider": value}

        @app.post("/__e2e__/chatgpt")
        def chatgpt_fixture_control(request: Request, approve_after: float) -> dict:
            """
            Set how long the offline device code waits before OpenAI "approves" it.
            request: Test-control header, never present in the shipped API.
            approve_after: Seconds, 0.1 to 60.
            Returns: The delay now used by the next sign-in.
            Raises HTTPException: For a missing header or a delay out of range.
            """
            if request.headers.get("X-ADORE-E2E") != "local-test" or not 0.1 <= approve_after <= 60:
                raise HTTPException(403, "test runner header and a delay of 0.1 to 60 s required")
            chatgpt_fixture["approve_after"] = str(approve_after)
            return {"approve_after": approve_after}

        def reset_simulated_starts(name: str) -> None:
            """Remove only terminal offline Start trials from this fixture project."""
            profile = profiles.load(name)
            state = StateStore(profile.store_root or profiles.default_store_root(name))
            for ticket in (42, 44):
                run_id = derive_run_id("gitlab", "group/subgroup/project", ticket)
                with state.run_lock(run_id):
                    if not (state.run_dir(run_id) / "state.json").exists():
                        continue
                    if (store.has_unfinished_operations(name)
                            or store.worker_heartbeats(role="run", project_id=profile.project_id,
                                                       run_id=run_id)
                            or state.load(run_id).lifecycle not in {"done", "failed", "cancelled"}):
                        raise HTTPException(409, "offline Start trial is still owned or unfinished")
                    state.delete_run(run_id)

        @app.post("/__e2e__/jobs")
        def jobs_fixture(request: Request, mode: str = "seed") -> dict:
            """
            Persist realistic offline lifecycle evidence in the disposable profiles.
            request: Test-control header, never present in the shipped API.
            mode: Seed, reset, mutate or corrupt an owned fixture source.
            Returns: Composite identities for the browser assertions.
            Raises HTTPException: For missing authorization or unsupported fixture mode.
            """
            if request.headers.get("X-ADORE-E2E") != "local-test" or mode not in {
                "seed", "reset", "mutate", "corrupt", "legacy-timestamp", "direct", "diagnosis",
                "verification",
            }:
                raise HTTPException(403, "test runner header and supported mode required")
            if mode in {"seed", "reset", "direct", "diagnosis", "verification"}:
                for name in ("alpha", "beta"):
                    reset_simulated_starts(name)
            roots = [StateStore(home / "state" / name) for name in ("alpha", "beta")]
            if mode in {"mutate", "corrupt", "legacy-timestamp"}:
                path = roots[0].run_dir("ux-working") / "state.json"
                if mode == "corrupt":
                    path.write_text("BROKEN_FIXTURE_SECRET", encoding="utf-8")
                else:
                    value = json.loads(path.read_text(encoding="utf-8"))
                    if mode == "legacy-timestamp":
                        value["updated_at"] = "2026-10-05T01:00:00"
                    else:
                        value["outcome"] = "Actual source changed"
                    path.write_text(json.dumps(value), encoding="utf-8")
                return {"mode": mode}
            for state in roots:
                for directory in state.runs_root.glob("ux-*"):
                    if directory.is_dir():
                        # Browser/worker reads may briefly hold Windows file handles.
                        for attempt in range(10):
                            try:
                                shutil.rmtree(directory)
                                break
                            except PermissionError:
                                if attempt == 9:
                                    raise
                                sleep(0.025)
            ids = {name: profiles.load(name).project_id for name in ("alpha", "beta")}
            if mode == "reset":
                return ids
            stamp = "2026-10-05T01:00:00Z"
            cases = {"working": "build", "publishing": "done", "parked-clarification": "build",
                     "awaiting-approval": "done", "in-review": "done",
                     "handoff-pending": "build",
                     "handed-off": "build", "done": "done", "failed": "build",
                     "cancelled": "build", "stale": "build"}
            for lifecycle, stage in cases.items():
                short = {"parked-clarification": "clarification", "awaiting-approval": "approval",
                         "in-review": "review"}.get(lifecycle, lifecycle)
                run_id = "ux-" + short
                run = fixture_run(run_id=run_id, ticket_iid=42, lifecycle=lifecycle, stage=stage,
                               created_at=stamp, updated_at=stamp)
                if lifecycle == "parked-clarification":
                    run.parked_at = stamp
                    run.question_comment_id = 7
                if lifecycle == "awaiting-approval":
                    run.approval_comment_id = 8
                    run.approval_presented_at = stamp
                    run.candidate_fingerprint = "a" * 64
                    run.candidate_base_ref = "b" * 40
                if lifecycle == "in-review":
                    run.mr_url = "https://forge.example/offline/alpha/pulls/3"
                if lifecycle == "done":
                    run.outcome = "done without merge evidence"
                roots[0].save(run)
                path = roots[0].run_dir(run_id) / "state.json"
                value = json.loads(path.read_text(encoding="utf-8"))
                value["updated_at"] = stamp
                path.write_text(json.dumps(value), encoding="utf-8")
                roots[0].save_ticket(run_id, {"iid": 42, "title": f"Actual {short} ticket",
                                            "web_url": "https://forge.example/offline/alpha/issues/42"})
                if lifecycle == "parked-clarification":
                    roots[0].journal(run_id, "parked", stage=stage, ts=stamp,
                                     questions="Which export format? token=fixture-secret")
                elif lifecycle == "awaiting-approval":
                    for observed in ("frame", "build", "validate"):
                        roots[0].journal(run_id, "gate-passed", stage=observed, ts=stamp)
                else:
                    roots[0].journal(run_id, "gate-started", stage=stage, executor="pi", ts=stamp)
            # Completed session history replays real recorded Pi stdout offline.
            fixture = SOFTWARE / "tests/fixtures/pi_rpc/run_tool_calls_chatgpt.jsonl"
            records = [item["record"]
                       for line in fixture.read_text(encoding="utf-8").splitlines()
                       if (item := json.loads(line))["dir"] == "stdout"]
            records.extend([
                {"type": "message_end", "message": {
                    "role": "system", "content": "SYSTEM_SESSION_NEVER_VISIBLE"}},
                {"type": "tool_execution_end", "toolCallId": "fake-key-proof",
                 "toolName": "bash", "isError": False,
                 "result": {"content": [{"type": "text", "text": "API_KEY=fake-exact"}]}},
            ])
            for attempt in (1, 2):
                stem = f"build-attempt-{attempt}"
                folder = roots[0].run_dir("ux-done") / "io" / "archive" / f"{stem}-attempt1"
                folder.mkdir(parents=True)
                (folder / "meta.json").write_text(json.dumps({
                    "created_at": f"2026-11-14T10:0{attempt}:00Z", "archive_stem": stem,
                    "exit_code": 0, "timed_out": False,
                }), encoding="utf-8")
                (folder / "output.jsonl").write_bytes(b"".join(
                    (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
                    for record in records))
            # Cross-project collision, and a run with no saved ticket or journal.
            roots[1].save(fixture_run(run_id="ux-working", ticket_iid=42, lifecycle="working",
                                   stage="build", updated_at=stamp))
            roots[1].save_ticket("ux-working", {"iid": 42, "title": "Actual beta collision",
                                              "web_url": "https://forge.example/offline/beta/issues/42"})
            roots[0].save(fixture_run(run_id="ux-missing", ticket_iid=99, stage="build"))
            if mode == "direct":
                for index, (status, stage, lifecycle) in enumerate([
                    ("passed", "done", "awaiting-approval"),
                    ("failed", "build", "working"),
                    ("timed out", "validate", "failed"),
                    ("not configured", "done", "awaiting-approval"),
                    ("unavailable", "build", "working"),
                    ("empty", "done", "done"),
                    ("whitespace", "done", "awaiting-approval"),
                    ("publication-reset", "publishing", "failed"),
                    ("retried", "done", "awaiting-approval"),
                ]):
                    run_id = "ux-direct-" + status.replace(" ", "-")
                    passed = status in {"empty", "whitespace", "publication-reset", "retried"}
                    evidence = {} if status == "unavailable" else {
                        "verification": "passed" if passed else status}
                    if passed or status in {"passed", "failed", "timed out"}:
                        evidence["verification_result"] = {
                            "command": "   " if status == "whitespace" else
                            "saved-check && echo '<script>literal</script>'",
                            "exit_code": 124 if status == "failed" else 0,
                            "seconds": 0 if status == "empty" else 1.25,
                            "timed_out": status == "timed out",
                            "output": "" if status == "empty" else
                            "  <script>literal tail</script> password=fixture-secret\n" + "x" * 300}
                    roots[0].save(fixture_run(
                        run_id=run_id, ticket_iid=70 + index, workflow="direct", stage=stage,
                        lifecycle=lifecycle, iterations=9, stage_failures=0,
                        validation_evidence=evidence))
                    roots[0].save_ticket(run_id, {"iid": 70 + index,
                                                "title": f"Direct {status} ticket"})
                    if status != "unavailable":
                        roots[0].journal(run_id, "stage-launch", stage="build", attempt=1)
                        roots[0].journal(run_id, "stage-launch", stage="build", attempt=2)
                        if stage != "build":
                            roots[0].journal(run_id, "stage-advanced", current="validate")
                        if stage == "done":
                            roots[0].journal(run_id, "stage-advanced", current="done")
                        if status in {"publication-reset", "retried"}:
                            roots[0].journal(run_id, "reset", stage="publishing")
                            if status == "retried":
                                roots[0].journal(run_id, "operator-retry", stage="done")
            # The next two modes have jobs of their own: the statistics remember the events of a
            # job by its name, and no other mode may bring it back without them.
            if mode == "diagnosis":
                roots[0].save(fixture_run(
                    run_id="ux-diagnosed", ticket_iid=42, lifecycle="failed", stage="build",
                    created_at=stamp, updated_at=stamp,
                    outcome="BUDGET_EXHAUSTED: iteration budget reached (40/40)"))
                roots[0].save_ticket("ux-diagnosed", {"iid": 42, "title": "Actual failed ticket"})
                roots[0].journal("ux-diagnosed", "gate-started", stage="build", executor="pi",
                                 ts=stamp)
                roots[0].journal("ux-diagnosed", "immediate-failure", ts=stamp,
                                 code="BUDGET_EXHAUSTED", evidence="limit")
                markup = "<img src=x onerror=\"window.diagnosisSentinel=true\"> [open](https://x.invalid)"
                assert roots[0].save_diagnosis("ux-diagnosed", {
                    "schema": 1, "failure": {"at": stamp, "code": "BUDGET_EXHAUSTED"},
                    "created_at": stamp, "model": "gpt-offline", "status": "completed",
                    "reason": "", "usage": None, "answer": {
                        "category": "budget", "confidence": "high", "cause": markup,
                        "evidence": ["https://x.invalid/evidence", markup],
                        "next_steps": [{"action": "raise_budget", "text": markup}]}})
            if mode == "verification":
                markup = ("<img src=x onerror=\"window.verificationSentinel=true\"> "
                          "[open](https://x.invalid) https://x.invalid/plain")
                finding = {"file": f"src/{markup}.py", "line": 7, "problem": f"Problem {markup}",
                           "expected": f"Expected\n{markup}"}
                record = {
                    "schema": 1, "result": "changes_requested", "reason": "",
                    "follow_up": "correction",
                    "summary": f"Summary {markup}", "model": "offline-verifier", "round": 1,
                    "findings": [{**finding, "severity": "blocking"},
                                 {**finding, "severity": "note", "problem": "A small remark."}],
                    "commit": "c" * 40, "fingerprint": "a" * 64, "target": "b" * 40, "at": stamp}
                for run_id, saved in (("ux-verified", record),
                                      ("ux-damaged", {**record, "note": "NEVER_SHOWN"})):
                    roots[0].save(fixture_run(
                        run_id=run_id, ticket_iid=42, lifecycle="in-review", stage="done",
                        created_at=stamp, updated_at=stamp, mr_iid=9,
                        candidate_fingerprint="a" * 64, published_fingerprint="a" * 64,
                        candidate_base_ref="b" * 40, checkpoint_remote_commit="c" * 40))
                    roots[0].save_ticket(run_id, {"iid": 42, "title": "Actual verified ticket"})
                    roots[0].journal(run_id, "gate-started", stage="build", executor="pi", ts=stamp)
                    roots[0].journal(run_id, "verification-started", ts=stamp, **{
                        name: record[name] for name in ("commit", "fingerprint", "target")})
                    if run_id == "ux-verified":
                        roots[0].journal(run_id, "stage-launch", stage="verify", attempt=2,
                                         ts=stamp)
                    roots[0].journal(run_id, "verification-result", **{**saved, "ts": stamp})
                folder = (roots[0].run_dir("ux-verified") / "io" / "archive"
                          / "verify-attempt-2-attempt1")
                folder.mkdir(parents=True)
                (folder / "meta.json").write_text(json.dumps({
                    "created_at": stamp, "archive_stem": "verify-attempt-2",
                    "exit_code": 0, "timed_out": False}), encoding="utf-8")
                (folder / "output.jsonl").write_text("".join(json.dumps(
                    {"type": "message_end", "message": {"role": role, "content": text}}) + "\n"
                    for role, text in (("user", f"Question {markup}"),
                                       ("assistant", f"Answer {markup}"))), encoding="utf-8")
            return ids

        original_alpha = profiles.config_path("alpha").read_text(encoding="utf-8")

        @app.post("/__e2e__/settings-workflow")
        def settings_workflow_fixture(request: Request, workflow: str) -> dict:
            """
            Bind disposable alpha settings to an actual offline workflow clone.

            request: Local test-control authorization.
            workflow: Direct, AEGIS or reset to the original fixture config.
            Returns: The selected fixture workflow, without executing repository code.
            Raises HTTPException: An unauthorized or unknown selection is rejected.
            """
            if request.headers.get("X-ADORE-E2E") != "local-test" or workflow not in {
                "direct", "aegis", "reset",
            }:
                raise HTTPException(403, "test runner header and supported workflow required")
            text = original_alpha if workflow == "reset" else original_alpha.replace(
                'repo_path = "../project"',
                f'repo_path = {json.dumps(workflow_clones[workflow])}')
            profiles.config_path("alpha").write_text(text, encoding="utf-8")
            return {"workflow": workflow}

        @app.post("/__e2e__/enrollment")
        def enrollment_fixture(request: Request, mode: str = "failed") -> dict:
            """
            Return disposable server clone and select a fake probe outcome.

            request: Local test-control authorization.
            mode: Failed or partial offline evidence.
            Returns: Temporary clone path owned by this fixture.
            Raises HTTPException: An unauthorized or unknown mode is rejected.
            """
            if request.headers.get("X-ADORE-E2E") != "local-test" or mode not in {
                "failed", "partial",
            }:
                raise HTTPException(403, "test runner header and supported mode required")
            probe_mode["mode"] = mode
            return {"clone": str(clone), "workflows": workflow_clones}
        store = app.state.web_store
        developer = store.create_user("developer", "test-password", "developer")
        store.set_memberships(developer["id"], ["alpha"])
        stop = Event()

        @asynccontextmanager
        async def lifespan(_app):
            """Stop and join the isolated worker on graceful shutdown."""
            supervisor = store.register_worker("supervisor")
            store.set_worker_activity(supervisor, "idle")
            config_owner = store.register_worker("configuration")
            project_owners = [
                store.register_worker("project", project_id=profiles.load(name).project_id)
                for name in ("alpha", "beta")]
            commands = [
                CommandWorker(profiles, store, runner=simulated_command,
                    project_id=owner.project_id, execution_owner=owner,
                    actions=("start", "retry", "restart", "cancel", "delete"))
                for owner in project_owners]
            configuration = ConfigurationWorker(app.state.configuration_tasks, owner=config_owner)
            control_errors = []

            def control():
                """Consume durable configuration with the same offline API collaborators."""
                heartbeat_at = 0.0
                try:
                    while not stop.is_set():
                        now = monotonic()
                        if now >= heartbeat_at:
                            store.touch_worker(supervisor)
                            store.touch_worker(config_owner)
                            for owner in project_owners:
                                store.touch_worker(owner)
                            heartbeat_at = now + 1
                        configuration.tick()
                        for command in commands:
                            command.run_pending()
                        stop.wait(0.025)
                except BaseException as exc:
                    control_errors.append(exc)

            control_thread = Thread(target=control, daemon=True)
            control_thread.start()
            try:
                yield
            finally:
                stop.set()
                control_thread.join(timeout=3)
                configuration.close()
                for owner in project_owners:
                    store.clear_worker(owner)
                if control_thread.is_alive() or control_errors:
                    raise RuntimeError("offline configuration worker did not stop cleanly")
                store.clear_worker(supervisor)

        app.router.lifespan_context = lifespan
        server = uvicorn.Server(uvicorn.Config(
            app, host="127.0.0.1", port=18765, log_level="warning", proxy_headers=False,
        ))

        @app.post("/__e2e__/shutdown")
        def shutdown(request: Request, background: BackgroundTasks) -> dict:
            """
            Allow the local test runner to clean up on Windows too.

            request: Fixture-control header required by teardown.
            background: Runs shutdown after returning the response.
            Returns: Fixture identity and acknowledgement.
            Raises HTTPException: The fixture-control header is absent.
            Note: This route exists only in this disposable test server.
            """
            if request.headers.get("X-ADORE-E2E") != "local-test":
                raise HTTPException(403, "test runner header required")
            background.add_task(setattr, server, "should_exit", True)
            return {"test_server": "stopping"}

        server.run()


if __name__ == "__main__":
    main()
