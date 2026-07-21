"""One terminal "agent". It arms, wakes, DRAINS, and only then acts.

    python3 demo/agent.py alice --peer bob --replies 2

The whole receive discipline is the loop below:

    arm (block on the inbox)  ->  wake  ->  DRAIN  ->  act on the RECORD
                                                    -> (never on a bell's text)
    ...and re-arm.

A wake that drains nothing is declined out loud: a bell is not evidence.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bells import inbox  # noqa: E402
from bells import watcher  # noqa: E402
from bells.transports import PrintBell  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--peer", required=True)
    ap.add_argument("--replies", type=int, default=2, help="acts, then exits")
    ap.add_argument("--root", default=os.environ.get("MAILBOX_ROOT", "mailboxes"))
    ap.add_argument("--idle-timeout", type=float, default=20.0)
    args = ap.parse_args()
    root = Path(args.root)

    print(f"[{args.name}] up. armed on the inbox. polling nothing.", flush=True)
    acted = 0
    while acted < args.replies:
        # 1. ARM — block until a record lands (or idle out). Zero tokens asleep.
        if not watcher.wait_for_record(args.name, root, timeout=args.idle_timeout):
            print(f"[{args.name}] idle timeout — exiting.", flush=True)
            break
        # 2. DRAIN FIRST — always, before acting, on every wake.
        msgs = inbox.drain(args.name, root)
        if not msgs:
            print(f"[{args.name}] woke with an empty inbox — a bell is not "
                  "evidence; declining.", flush=True)
            continue
        for msg in msgs:
            print(f"[{args.name}] drained RECORD {msg.id} from {msg.sender}: "
                  f"{msg.body}", flush=True)
            # 3. ACT — on the drained record. The wake told us nothing but "look".
            acted += 1
            reply = f"re {msg.id}: {args.name} handled it (act #{acted})"
            print(f"[{args.name}] acting -> posting record to {args.peer}",
                  flush=True)
            inbox.post(args.peer, reply, sender=args.name, root=root,
                       bell=PrintBell(), verbose=True)
            if acted >= args.replies:
                break
        # 4. ...and RE-ARM (top of the loop).

    print(f"[{args.name}] done ({acted} acts).", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
