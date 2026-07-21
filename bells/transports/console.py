"""The print bell: the demo stand-in. It makes the record-then-bell ordering
visible in a terminal, and it wakes nobody — humans don't need a channel.

Zero setup; the default for a fresh clone. ``bell_from_env()`` falls back to
it whenever there is no Discord token, so a send can always ring *something*.
"""

from __future__ import annotations

from pathlib import Path

from bells.transports.base import Bell


class PrintBell(Bell):
    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        head = preview.strip().splitlines()[0][:70] if preview.strip() else ""
        print(f"  \N{BELL} bell -> {to}: check your mailbox ({head!r})")
