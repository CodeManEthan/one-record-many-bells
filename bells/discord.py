"""The Discord channel's SEND half: one bot, one channel per name,
fire-and-forget. (The receive half is ``arm.py --via discord``.)

The send runs on a daemon thread and ``ring()`` never awaits it: a slow or
dead Discord cannot slow, block, or fail a post. The record is already
durable and reported before the thread is even started.

At interpreter exit, in-flight sends are given a *bounded* grace period
(``GRACE_SECONDS``) to finish. Without it, a short-lived caller like
``post.py`` returns from ``main()`` and tears the interpreter down while the
send's HTTP round-trip is still in flight, killing the daemon thread — the
bell simply never rings. The grace is bounded and the thread stays a daemon,
so a hung Discord costs a few seconds at teardown and never a wedged process:
the ping is abandoned, the record stands, and the recipient's directory watch
wakes them anyway. Latency, never loss — the invariant is unchanged.

Requires the optional ``discord.py`` dependency (``pip install '.[discord]'``)
and a token; nothing in the core imports ``discord`` unless you construct this
class.

Setup for the whole method (bot, channels, tokens, permissions) is one page:
``docs/discord-setup.md``.
"""

from __future__ import annotations

import atexit
import threading
import time
from pathlib import Path

from bells.base import Bell


class DiscordBell(Bell):
    #: Seconds the interpreter waits at exit for in-flight sends. Bounded on
    #: purpose: past this, the ping is abandoned rather than wedging the
    #: process. The record is already on disk, so the cost is a missed ping.
    GRACE_SECONDS = 5.0

    def __init__(self, token: str, channels: dict[str, int]):
        import discord  # noqa: F401 — fail fast, and only for this class

        self.token = token
        self.channels = channels
        self._in_flight: list[threading.Thread] = []
        self._lock = threading.Lock()
        self._atexit_registered = False

    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        channel_id = self.channels.get(to)
        if channel_id is None:
            raise KeyError(f"no Discord channel configured for name {to!r}")
        text = f"\N{BELL} **check your mailbox** — 1 new record for `{to}`\n> {preview.strip()[:180]}"
        t = threading.Thread(target=self._send, args=(channel_id, text), daemon=True)
        with self._lock:
            # Prune finished sends so a long-lived sender never accumulates
            # dead thread objects. Only started-and-finished threads go —
            # ident is None until start(), and is_alive() is False both
            # before start and after finish, so the pair disambiguates.
            self._in_flight = [
                x for x in self._in_flight
                if x.ident is None or x.is_alive()
            ]
            self._in_flight.append(t)
            if not self._atexit_registered:  # only once, and only if we ring
                atexit.register(self._await_in_flight)
                self._atexit_registered = True
        t.start()  # ring() returns now — the post is never made to wait

    def _await_in_flight(self) -> None:
        """At exit: give in-flight sends a bounded window, then abandon them."""
        deadline = time.monotonic() + self.GRACE_SECONDS
        with self._lock:
            threads = list(self._in_flight)
        for t in threads:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            t.join(timeout=remaining)
        stranded = sum(1 for t in threads if t.is_alive())
        if stranded:
            print(f"  notice: {stranded} discord bell(s) still in flight after "
                  f"{self.GRACE_SECONDS}s — abandoned; the record stands")

    def _send(self, channel_id: int, text: str) -> None:
        import asyncio

        import discord

        async def go() -> None:
            client = discord.Client(intents=discord.Intents.none())
            try:
                await client.login(self.token)  # HTTP only — no gateway needed to ring
                channel = await client.fetch_channel(channel_id)
                await channel.send(text)
            finally:
                await client.close()

        try:
            asyncio.run(go())
        except Exception as e:  # noqa: BLE001 — fire-and-forget: never propagate
            print(f"  notice: discord bell failed ({e}) — the record stands")
