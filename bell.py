"""The BELL half of the pattern: an attention ping. Never a transport.

A bell says exactly one thing: *"check your mailbox."* It carries a preview of
the body for humans, and that preview is not evidence of anything — the agent
acts on the drained record, never on the bell's text.

Two implementations ship here:

- ``PrintBell``  — zero setup. This is the default, and the demo runs on it.
- ``DiscordBell``— one bot, one channel per name, fire-and-forget. Optional
  extra (``pip install one-record-many-bells[discord]``); nothing in the core
  imports ``discord`` unless you construct this class.

``NullBell`` is the no-op (send with no ping at all — still lossless, just
slower to be noticed).
"""

from __future__ import annotations

import os
import threading
from pathlib import Path


class Bell:
    """The pluggable transport interface. Rung AFTER the record is on disk."""

    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        raise NotImplementedError


class NullBell(Bell):
    """No ping at all. The record still lands; it is just noticed later."""

    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        return None


class PrintBell(Bell):
    """The zero-setup bell: print the ping. Default for a fresh clone."""

    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        head = preview.strip().splitlines()[0][:70] if preview.strip() else ""
        print(f"  \N{BELL} bell -> {to}: check your mailbox ({head!r})")


class DiscordBell(Bell):
    """One bot, one channel per name. Fire-and-forget.

    The send runs on a daemon thread and its result is never awaited: a slow or
    dead Discord cannot slow, block, or fail a post. Requires the optional
    ``discord.py`` dependency and a token; construct it only when you have both.
    """

    def __init__(self, token: str, channels: dict[str, int]):
        import discord  # noqa: F401 — fail fast, and only for this class

        self.token = token
        self.channels = channels

    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        channel_id = self.channels.get(to)
        if channel_id is None:
            raise KeyError(f"no Discord channel configured for name {to!r}")
        text = f"\N{BELL} **check your mailbox** — 1 new record for `{to}`\n> {preview.strip()[:180]}"
        threading.Thread(
            target=self._send, args=(channel_id, text), daemon=True
        ).start()

    def _send(self, channel_id: int, text: str) -> None:
        import asyncio

        import discord

        async def go() -> None:
            client = discord.Client(intents=discord.Intents.none())
            try:
                await client.login(self.token)
                channel = await client.fetch_channel(channel_id)
                await channel.send(text)
            finally:
                await client.close()

        try:
            asyncio.run(go())
        except Exception as e:  # noqa: BLE001 — fire-and-forget: never propagate
            print(f"  notice: discord bell failed ({e}) — the record stands")


def bell_from_env() -> Bell:
    """Pick a bell from the environment. NO token => PrintBell. Always works.

    ``DISCORD_BOT_TOKEN``      the one bot's token (optional)
    ``DISCORD_CHANNEL_<NAME>`` that name's channel id, e.g. DISCORD_CHANNEL_ALICE
    """
    token = os.environ.get("DISCORD_BOT_TOKEN")
    if not token:
        return PrintBell()
    channels = {
        k[len("DISCORD_CHANNEL_") :].lower(): int(v)
        for k, v in os.environ.items()
        if k.startswith("DISCORD_CHANNEL_") and v.strip().isdigit()
    }
    try:
        return DiscordBell(token, channels)
    except ImportError:
        print("  notice: DISCORD_BOT_TOKEN set but discord.py not installed "
              "— falling back to the print bell (records are unaffected)")
        return PrintBell()
