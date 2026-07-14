"""Post one record from the operator's terminal (pane B).

    python demo/post.py alice "wake up and tell bob the talk is at 5"

Prints the record path FIRST and the bell SECOND, because that is the order the
send actually happens in — and the audience should see it happen.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import inbox  # noqa: E402
from bell import bell_from_env  # noqa: E402
from demo.localbell import FifoBell  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("to")
    ap.add_argument("body")
    ap.add_argument("--sender", default="operator")
    ap.add_argument("--root", default=os.environ.get("MAILBOX_ROOT", "mailboxes"))
    ap.add_argument("--bell", choices=["fifo", "env", "none"], default="fifo",
                    help="fifo = wake a local demo agent; env = print/Discord by token")
    args = ap.parse_args()

    root = Path(args.root)
    bell = {"fifo": lambda: FifoBell(root), "env": bell_from_env,
            "none": lambda: None}[args.bell]()

    inbox.post(args.to, args.body, sender=args.sender, root=root,
               bell=bell, verbose=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
