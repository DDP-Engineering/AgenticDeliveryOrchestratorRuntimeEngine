"""Real worker processes around a fake container whose model never answers."""

import functools
import json
from pathlib import Path
import sys

from adore import cli
from adore.diagnosis import diagnose
from adore.web import supervisor
from adore.web.processes import ProcessTree

from tests.test_model_connection import Runtime


def ask(folder: Path, arguments: list[str]) -> int:
    """Run `adore` and record every container command in `folder/commands.jsonl`."""
    runtime = Runtime(folder, "run_connection_test_endpoint", "--hang")

    def runner(argv, **options):
        with (folder / "commands.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps(list(argv)) + "\n")
        return runtime.runner(argv, **options)

    cli.run_command = runner
    cli.diagnose = functools.partial(diagnose, popen=runtime.popen)
    return cli.main(arguments)


def work(folder: Path, arguments: list[str]) -> int:
    """Run the project's worker; only its `adore` child is replaced."""
    def spawn(argv, environment):
        assert argv[:3] == [sys.executable, "-m", "adore"], argv
        return ProcessTree([sys.executable, "-m", "tests.diagnosis_helper", "ask",
                            str(folder), *argv[3:]], environment)

    supervisor.ProjectWorker = functools.partial(supervisor.ProjectWorker, spawn=spawn)
    sys.argv = ["supervisor", *arguments]
    return supervisor.main()


if __name__ == "__main__":
    raise SystemExit({"ask": ask, "work": work}[sys.argv[1]](Path(sys.argv[2]), sys.argv[3:]))
