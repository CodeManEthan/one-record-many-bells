"""The BELL half of the pattern: an attention ping. Never a transport.

A bell says exactly one thing: *"check your mailbox."* It carries a preview of
the body for humans, and that preview is not evidence of anything — the agent
acts on the drained record, never on the bell's text.

One bell = one file in this package:

    bells/base.py      Bell (the interface) and NullBell (no ping at all)
    bells/console.py   PrintBell — the demo stand-in; zero setup, the default
    bells/discord.py   WebhookBell — the Discord channel's send half (stdlib, no token)

The local channel has no bell class at all, and that is the point: its send
half is the record write itself (``inbox.post``), and its receive half is the
directory watch (``watcher.py`` / ``arm.py``).
"""

from __future__ import annotations

from pathlib import Path


class Bell:
    """The pluggable transport interface. Rung AFTER the record is on disk."""

    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        raise NotImplementedError


class NullBell(Bell):
    """No ping at all. The record still lands; it is just noticed later."""

    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        return None
