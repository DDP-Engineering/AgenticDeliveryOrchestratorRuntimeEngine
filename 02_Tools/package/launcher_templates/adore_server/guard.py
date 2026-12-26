"""One command at a time, and an orderly end when it is stopped."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import fcntl
import os
import signal

from .layout import Interrupted, ServerError
from .services import UNIT_FOLDER


@contextmanager
def only_one(inherited: int | None = None) -> Iterator[int]:
    """
    Let one adore-server change this host at a time; the lock leaves no file.
    inherited: Descriptor of the command that handed over; its lock is still held.
    Returns: The descriptor, which keeps the lock also in a program that inherits it.
    Raises ServerError: Another one is at work.
    """
    if inherited is None:
        descriptor = os.open(UNIT_FOLDER, os.O_RDONLY | os.O_DIRECTORY)
    else:
        descriptor = inherited
        try:
            same = os.path.samestat(os.fstat(descriptor), os.stat(UNIT_FOLDER))
        except OSError:
            same = False
        if not same:
            raise ServerError("take-over is started only by another adore-server command")
        os.set_inheritable(descriptor, False)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ServerError("another adore-server command is at work on this host") from None
        yield descriptor
    finally:
        os.close(descriptor)


_STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def ignore_stops(*signals: signal.Signals) -> None:
    """Ignore these signals, or all that stop, here and in the commands started from now on."""
    for item in signals or _STOP_SIGNALS:
        signal.signal(item, signal.SIG_IGN)


@contextmanager
def orderly_stop() -> Iterator[None]:
    """
    Turn a stop signal into an exception, so that a half-done step is undone.
    A signal that is ignored already stays so; `nohup` works this way.
    """
    def stop(number: int, _frame: object) -> None:
        ignore_stops()
        raise Interrupted(signal.Signals(number).name)

    previous = {item: signal.signal(item, stop) for item in _STOP_SIGNALS
                if signal.getsignal(item) != signal.SIG_IGN}
    try:
        yield
    finally:
        for item, handler in previous.items():
            signal.signal(item, handler)
