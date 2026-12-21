"""Stand-ins for subprocess.Popen as adore.util.run_command drives it."""

from __future__ import annotations

import subprocess


def popen_from_run(execute):
    """
    Adapt a `subprocess.run`-style fake to the Popen interface run_command uses.
    execute: Callable `(argv, **launch_options) -> result` with `returncode`,
             `stdout` and `stderr` bytes; raising it models a spawn failure.
    Returns: A Popen replacement class.
    """
    class Process:
        """One launched fake command; communicate() returns the scripted result."""

        pid = 0

        def __init__(self, argv, **kwargs):
            assert kwargs.get("stdout") == kwargs.get("stderr") == subprocess.PIPE
            self.args = argv
            self.returncode = None
            self._result = execute(argv, **kwargs)

        def communicate(self, timeout=None):
            self.returncode = self._result.returncode
            return self._result.stdout, self._result.stderr

        def kill(self):
            """Nothing to stop."""

        def wait(self, timeout=None):
            return self.returncode

    return Process
