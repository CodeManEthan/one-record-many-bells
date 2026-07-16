"""Arm yourself on your inbox: block until you are woken, then exit.

    python3 arm.py alice --timeout 540
    python3 arm.py alice --via discord --timeout 540

Exit codes:
    0  woken — a record is pending (or a bell rang): DRAIN NOW (``drain.py``)
    2  timeout — inbox still empty; re-arm or finish
    3  misconfiguration (``--via discord`` without token/channel/discord.py)

An agent (a Claude Code session, say) runs this as a BACKGROUND shell task and
then ends its turn: the session goes fully idle — no polling loop, no tokens
burned while asleep — and this command's *exit* is the wake that boots its
next turn. ``--via discord`` additionally listens for a ping in the agent's
Discord channel; the directory watch stays armed either way, because the
record is the truth and a bell may only ever say "look".

A wake is not evidence. Whatever woke you, the next act is the drain — and if
the drain is empty, the bell was forged or spurious, and you decline.
"""

from __future__ import annotations

import argparse
import os
import select
import socket
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import inbox  # noqa: E402
import watcher  # noqa: E402
from bells import load_env_file  # noqa: E402


def _start_discord_listener(name: str, notify_sock: socket.socket) -> str:
    """Listen for any message in ``name``'s channel; poke the socket on one.

    Deliberately requests NO Message Content Intent: this listener cannot read
    the bell's text even if it wanted to — the text was never evidence.
    """
    token = os.environ.get("DISCORD_BOT_TOKEN")
    channel = os.environ.get(f"DISCORD_CHANNEL_{name.upper()}", "")
    if not token or not channel.strip().isdigit():
        raise SystemExit(
            f"--via discord needs DISCORD_BOT_TOKEN and "
            f"DISCORD_CHANNEL_{name.upper()} (see docs/discord-setup.md)"
        )
    try:
        import discord
    except ImportError:
        raise SystemExit("--via discord needs discord.py: pip install '.[discord]'")
    channel_id = int(channel)

    def run() -> None:
        import asyncio

        intents = discord.Intents.default()
        intents.message_content = False  # the bell's text is not evidence
        client = discord.Client(intents=intents)

        @client.event
        async def on_message(message: "discord.Message") -> None:
            if message.channel.id == channel_id:
                try:
                    notify_sock.send(b"\x07")
                except OSError:
                    pass

        try:
            asyncio.run(client.start(token))
        except Exception as e:  # noqa: BLE001 — the watch is still armed
            print(f"  notice: discord listener died ({e}) — the directory "
                  "watch is still armed; records cannot be missed", flush=True)

    threading.Thread(target=run, daemon=True).start()
    return f"#{name}"


def main() -> int:
    load_env_file()  # .env, if present — read by us, never sourced by you

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("name")
    ap.add_argument("--root", default=os.environ.get("MAILBOX_ROOT", "mailboxes"))
    ap.add_argument("--timeout", type=float, default=None,
                    help="seconds until exit 2; default: wait forever")
    ap.add_argument("--via", choices=["watch", "discord"], default="watch",
                    help="discord = ALSO listen on the agent's channel")
    args = ap.parse_args()
    root = Path(args.root)

    # A socketpair, not os.pipe(): on Windows, select() accepts only sockets.
    notify_r, notify_w = socket.socketpair()
    notify_r.setblocking(False)
    ears = [f"{inbox.inbox_dir(args.name, root)}"]
    if args.via == "discord":
        ears.append(_start_discord_listener(args.name, notify_w) + " (discord)")

    watch = watcher.Watch.open(inbox.inbox_dir(args.name, root))
    print(f"[{args.name}] armed on {' + '.join(ears)} — blocking, zero tokens "
          "while asleep.", flush=True)

    import time
    deadline = None if args.timeout is None else time.monotonic() + args.timeout
    rfds = [notify_r] + ([watch.fd] if watch.fd is not None else [])
    bell_rang = False
    try:
        while True:
            pending = inbox.peek(args.name, root)
            if pending:
                print(f"[{args.name}] WOKEN — {len(pending)} record(s) pending. "
                      f"Drain now: python3 drain.py {args.name}")
                return 0
            if bell_rang:
                print(f"[{args.name}] WOKEN by a discord bell, but no record is "
                      "pending. Drain to arbitrate — an empty drain means the "
                      "bell was forged: decline.")
                return 0
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0:
                print(f"[{args.name}] timeout — inbox empty. Re-arm or finish.")
                return 2
            if watch.fd is None:  # poll fallback: cap each nap
                remaining = 0.5 if remaining is None else min(0.5, remaining)
            ready, _, _ = select.select(rfds, [], [], remaining)
            for fd in ready:
                if fd is notify_r:
                    try:
                        if notify_r.recv(65536):
                            bell_rang = True
                    except BlockingIOError:
                        continue
                else:
                    try:
                        os.read(fd, 65536)  # consume inotify events; peek arbitrates
                    except BlockingIOError:
                        continue
    finally:
        watch.close()
        notify_r.close()
        notify_w.close()


if __name__ == "__main__":
    raise SystemExit(main())
