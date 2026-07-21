"""Send: post ONE record to an agent's inbox, then ring a bell. In that order.

    python3 post.py alice "stand up the talk demo" --sender bob
    python3 post.py alice "hello" --bell env        # Discord if a token is set
    python3 post.py alice "hello" --bell dead       # failure demo: bell raises

Prints the record path FIRST and the bell SECOND, because that is the order
the send actually happens in. A "BELL FAILED" line is a notice, not a failed
send: the record is on disk and the recipient's next drain delivers it.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
import inbox  # noqa: E402
from bells import Bell, PrintBell, bell_from_env, load_env_file  # noqa: E402


class DeadBell(Bell):
    """A bell whose transport is down. For demonstrating clause 4 on demand."""

    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        raise ConnectionError("the bell transport is down")


def main() -> int:
    load_env_file(Path(__file__).resolve().parent / ".env")  # secrets — deny-walled
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("to")
    ap.add_argument("body")
    ap.add_argument("--sender", default="operator")
    ap.add_argument("--type", default="note")
    ap.add_argument("--root", default=config.mailbox_root())
    ap.add_argument("--bell", choices=["print", "env", "none", "dead"],
                    default="print",
                    help="print = console ping (default); env = Discord when a "
                         "token is set; none = no ping at all; dead = a bell "
                         "that raises, to watch clause 4 hold")
    args = ap.parse_args()

    bell = {"print": PrintBell,
            "env": lambda: bell_from_env(sender=args.sender),
            "none": lambda: None,
            "dead": DeadBell}[args.bell]()
    inbox.post(args.to, args.body, sender=args.sender, type=args.type,
               root=Path(args.root), bell=bell, verbose=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
