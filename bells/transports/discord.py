"""The Discord channel's SEND half: one webhook POST per ring, pure stdlib.

(The receive half is the forked channel plugin in ``plugins/discord/``, armed
by Claude Code itself at launch — see ``launch.py``. Nothing on either half
requires ``discord.py``, or any pip install at all.)

Ringing a Discord bell is one HTTP POST to the **recipient channel's
webhook** — no bot token, no auth header, no gateway. The webhook URL (from
``DISCORD_WEBHOOK_<NAME>`` in ``.env``) is the whole capability, and that is
a deliberate, honest design point rather than a corner cut:

- **A webhook can wake the recipient where the shared bot cannot.** Every
  agent session's plugin runs the one shared bot, and ignores that bot's own
  messages (self-wake-loop protection). A webhook message is authored by the
  *webhook's* id, not the bot's — so it passes the self-drop, flows the
  normal allowlist gate, and wakes the session.
- **The bell needs no authority, so its transport needs no trust.** Anyone
  holding the URL can ring the channel under any display name — and all
  that buys them is a wake: the agent drains, and an empty drain is a
  declined bell (contract clause 3). The record on disk is the only thing
  with authority. Treat the URL like the token anyway (it lives in ``.env``,
  never in chat or argv): hygiene, not load-bearing security.
- **The sender's name rides the ring** (the webhook ``username`` field), so
  bob's bell in #alice reads as bob's. Cosmetic attribution — same trust
  level as the record's own ``--sender`` field.

The send runs on a daemon thread and ``ring()`` never awaits it: a slow or
dead Discord cannot slow, block, or fail a post. The record is already
durable and reported before the thread is even started.

At interpreter exit, in-flight sends are given a *bounded* grace period
(``GRACE_SECONDS``) to finish. Without it, a short-lived caller like
``post.py`` returns from ``main()`` and tears the interpreter down while the
send's HTTP round-trip is still in flight — the bell simply never rings. The
grace is bounded and the thread stays a daemon, so a hung Discord costs a few
seconds at teardown and never a wedged process: the ping is abandoned, the
record stands, and the recipient reads it on their next wake. Latency, never
loss — the invariant is unchanged.
"""

from __future__ import annotations

import atexit
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from bells.transports.base import Bell

# Discord rejects urllib's default User-Agent at the edge; an explicit
# DiscordBot UA is required even for webhook posts.
USER_AGENT = "DiscordBot (https://github.com/CodeManEthan/one-record-many-bells, 0.1)"


class WebhookBell(Bell):
    #: Seconds the interpreter waits at exit for in-flight sends. Bounded on
    #: purpose: past this, the ping is abandoned rather than wedging the
    #: process. The record is already on disk, so the cost is a missed ping.
    GRACE_SECONDS = 5.0

    def __init__(self, webhooks: dict[str, str], sender: str | None = None):
        """``webhooks`` maps recipient name -> that channel's webhook URL;
        ``sender`` (if given) is shown as the ring's display name."""
        self.webhooks = webhooks
        self.sender = sender
        self._in_flight: list[threading.Thread] = []
        self._lock = threading.Lock()
        self._atexit_registered = False

    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        url = self.webhooks.get(to)
        if url is None:
            raise KeyError(f"no Discord webhook configured for name {to!r}")
        text = (f"\N{BELL} **check your mailbox** — 1 new record for `{to}`\n"
                f"> {preview.strip()[:180]}")
        t = threading.Thread(target=self._send, args=(url, text), daemon=True)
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

    def _send(self, url: str, text: str) -> None:
        body: dict[str, str] = {"content": text}
        if self.sender:
            body["username"] = self.sender
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                resp.read()
        except urllib.error.HTTPError as e:
            # Never echo the URL (it is the capability); status + reason only.
            print(f"  notice: discord bell failed (HTTP {e.code} {e.reason}) "
                  "— the record stands")
        except Exception as e:  # noqa: BLE001 — fire-and-forget: never propagate
            print(f"  notice: discord bell failed ({e.__class__.__name__}) "
                  "— the record stands")
