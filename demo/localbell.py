"""A local push bell for the two-pane demo — a named pipe, no network.

It exists to prove the point that the bell is *pluggable*: this is a third
transport (neither print nor Discord) and neither ``inbox.py`` nor the agent
changed a line to accept it. It is a real push — the listening agent blocks on
the pipe and burns nothing while it waits.

Kill it (delete the FIFO, ``demo/run.sh --kill-bell``) and the post still lands:
the ring raises, the record stands, the next drain delivers.
"""

from __future__ import annotations

import os
from pathlib import Path

from bell import Bell


class FifoBell(Bell):
    def __init__(self, root: Path):
        self.root = Path(root)

    def fifo(self, name: str) -> Path:
        return self.root / name / "bell.fifo"

    def make(self, name: str) -> Path:
        """Create this name's FIFO (idempotent). Called by the listener."""
        path = self.fifo(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            os.mkfifo(path)
        return path

    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        # O_NONBLOCK: a missing FIFO (bell killed) or an absent listener raises
        # instead of blocking the sender. Fire-and-forget, honestly — and the
        # ping is only announced once it has actually gone out.
        fd = os.open(self.fifo(to), os.O_WRONLY | os.O_NONBLOCK)
        try:
            os.write(fd, b"\x01")
        finally:
            os.close(fd)
        head = preview.strip().splitlines()[0][:60]
        print(f"  \N{BELL} bell -> {to}: check your mailbox ({head!r})")
