"""Arm yourself on your inbox: block until you are woken, then exit.

    python3 arm.py alice --timeout 540

Exit codes:
    0  woken — a record is pending: DRAIN NOW (``drain.py``)
    2  timeout — inbox still empty; re-arm or finish

This is the receive half of the **local** channel, and the purest statement of
the pattern: there is no bell object at all — the record's own landing in the
watched inbox directory is the push. An agent (a Claude Code session, say) runs
this as a BACKGROUND shell task and then ends its turn: the session goes fully
idle — no polling loop, no tokens burned while asleep — and this command's
*exit* is the wake that boots its next turn.

Honest costs, so you can choose channels with open eyes: waking costs a turn to
re-arm (the watch dies with the process that held it), and the loop relies on
the agent *remembering* to re-arm every time. That is the local channel's tax.
The **discord** channel exists to remove it: ``launch.py`` hands the listening
to Claude Code itself (see ``plugins/discord/``), so the receiving agent arms
nothing, ever — the sender's ring is the wake. Same records, same drain, same
contract; only the wake path differs.

A wake is not evidence. Whatever woke you, the next act is the drain — and if
the drain is empty, the wake was spurious, and you decline.
"""

from __future__ import annotations

import argparse
import os
import select
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
import inbox  # noqa: E402
import watcher  # noqa: E402
from bells import load_env_file  # noqa: E402


def main() -> int:
    load_env_file(Path(__file__).resolve().parent / ".env")  # secrets — deny-walled
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("name")
    ap.add_argument("--root", default=config.mailbox_root())
    ap.add_argument("--timeout", type=float, default=None,
                    help="seconds until exit 2; default: wait forever")
    args = ap.parse_args()
    root = Path(args.root)

    watch = watcher.Watch.open(inbox.inbox_dir(args.name, root))
    print(f"[{args.name}] armed on {inbox.inbox_dir(args.name, root)} — blocking, "
          "zero tokens while asleep.", flush=True)

    deadline = None if args.timeout is None else time.monotonic() + args.timeout
    try:
        while True:
            pending = inbox.peek(args.name, root)
            if pending:
                print(f"[{args.name}] WOKEN — {len(pending)} record(s) pending. "
                      f"Drain now: python3 drain.py {args.name}")
                return 0
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0:
                print(f"[{args.name}] timeout — inbox empty. Re-arm or finish.")
                return 2
            if watch.fd is None:  # poll fallback: cap each nap
                remaining = 0.5 if remaining is None else min(0.5, remaining)
                time.sleep(remaining)
                continue
            ready, _, _ = select.select([watch.fd], [], [], remaining)
            for fd in ready:
                try:
                    os.read(fd, 65536)  # consume inotify events; peek arbitrates
                except BlockingIOError:
                    continue
    finally:
        watch.close()


if __name__ == "__main__":
    raise SystemExit(main())
