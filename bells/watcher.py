"""The local channel's RECEIVE half: sleep until a record lands in an inbox.

The local channel needs no bell class at all, and that is the point: the
send half is the record write itself — the ``rename`` doubles as the ring.
An agent "arms" itself by blocking on :func:`wait_for_record` (or by running
``python3 arm.py <name>``) and is woken by the filesystem the instant
``os.replace`` drops a record in.

inotify (via ctypes — still stdlib) on Linux; an honest short-poll fallback
elsewhere. Spurious events are inert by construction: :func:`wait_for_record`
reports mail only when a real record is pending, so a forged wake with nothing
behind it times out instead of delivering.
"""

from __future__ import annotations

import ctypes
import os
import select
import time
from pathlib import Path

from bells import inbox

_IN_CREATE = 0x00000100
_IN_MOVED_TO = 0x00000080  # os.rename INTO the watched dir — how records land


class Watch:
    """A wake source for one inbox directory.

    ``fd`` is a selectable file descriptor when inotify is available, else
    ``None`` (callers should short-poll). Use :meth:`open`; close when done.
    """

    def __init__(self, fd: int | None, box: Path):
        self.fd = fd
        self.box = box

    @classmethod
    def open(cls, box: Path, *, quiet: bool = False) -> "Watch":
        box.mkdir(parents=True, exist_ok=True)
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            libc.inotify_init1.argtypes = [ctypes.c_int]
            libc.inotify_add_watch.argtypes = [
                ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32,
            ]
            fd = libc.inotify_init1(os.O_NONBLOCK)
            if fd < 0:
                raise OSError(ctypes.get_errno(), "inotify_init1 failed")
            wd = libc.inotify_add_watch(
                fd, os.fsencode(str(box)), _IN_MOVED_TO | _IN_CREATE
            )
            if wd < 0:
                os.close(fd)
                raise OSError(ctypes.get_errno(), "inotify_add_watch failed")
            return cls(fd, box)
        except (OSError, AttributeError, TypeError, ValueError):
            # macOS: CDLL(None) loads but has no inotify_* -> AttributeError.
            # Windows: CDLL(None) itself is invalid (exception type varies by
            # Python version — unverified on a real box, hence the wide net).
            # Any failure means the same thing: fall back, honestly.
            if not quiet:
                print("  notice: inotify unavailable — falling back to a 0.5s "
                      "poll (wakes are slower, never lost)")
            return cls(None, box)

    def block(self, timeout: float | None) -> None:
        """Sleep until a filesystem event or ``timeout`` seconds, whichever first."""
        if self.fd is None:
            time.sleep(0.5 if timeout is None else max(0.0, min(0.5, timeout)))
            return
        ready, _, _ = select.select([self.fd], [], [], timeout)
        if ready:
            try:
                os.read(self.fd, 65536)  # consume the events; peek() is the arbiter
            except BlockingIOError:
                pass

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def wait_for_record(
    name: str,
    root: Path | None = None,
    timeout: float | None = None,
    *,
    quiet: bool = False,
) -> bool:
    """Block until ``name`` has at least one PENDING RECORD; True = mail waiting.

    The watch is installed *before* the first peek, so a record that lands in
    the gap cannot be missed. Wake events themselves prove nothing — after any
    event this re-peeks, and only a real pending record returns True. Returns
    False on timeout (inbox still empty).
    """
    box = inbox.inbox_dir(name, root)
    deadline = None if timeout is None else time.monotonic() + timeout
    watch = Watch.open(box, quiet=quiet)
    try:
        while True:
            if inbox.peek(name, root):
                return True
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0:
                return False
            watch.block(remaining)
    finally:
        watch.close()
