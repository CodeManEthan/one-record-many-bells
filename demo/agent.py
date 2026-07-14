"""One terminal "agent". It sleeps on a bell, drains, and only then acts.

    python demo/agent.py alice --peer bob --replies 2

The whole receive discipline is the loop below, and it is four lines long:

    wake on the bell  ->  DRAIN the inbox  ->  act on the drained RECORD
                                            -> (never on the bell's text)
"""

from __future__ import annotations

import argparse
import os
import select
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import inbox  # noqa: E402
from demo.localbell import FifoBell  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--peer", required=True)
    ap.add_argument("--replies", type=int, default=2, help="acts, then exits")
    ap.add_argument("--root", default=os.environ.get("MAILBOX_ROOT", "mailboxes"))
    ap.add_argument("--idle-timeout", type=float, default=20.0)
    args = ap.parse_args()

    root = Path(args.root)
    bell = FifoBell(root)
    fifo = bell.make(args.name)
    # Held open for the agent's whole life so a ring never finds no listener.
    fd = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
    print(f"[{args.name}] up. asleep on the bell ({fifo}). polling nothing.", flush=True)

    acted = 0
    while acted < args.replies:
        # 1. DRAIN FIRST — always, before acting, and before waiting again.
        for msg in inbox.drain(args.name, root):
            print(f"[{args.name}] drained RECORD {msg.id} from {msg.sender}: {msg.body}",
                  flush=True)
            # 2. ACT — on the drained record. The bell told us nothing but "look".
            acted += 1
            reply = f"re {msg.id}: {args.name} handled it (act #{acted})"
            print(f"[{args.name}] acting -> posting record to {args.peer}", flush=True)
            inbox.post(args.peer, reply, sender=args.name, root=root, bell=bell,
                       verbose=True)
            if acted >= args.replies:
                break
        if acted >= args.replies:
            break
        # 3. SLEEP on the bell. No poll loop, no timer, zero tokens burned.
        ready, _, _ = select.select([fd], [], [], args.idle_timeout)
        if not ready:
            print(f"[{args.name}] idle timeout — exiting.", flush=True)
            break
        os.read(fd, 64)

    os.close(fd)
    print(f"[{args.name}] done ({acted} acts).", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
