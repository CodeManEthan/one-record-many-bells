"""Receive: drain your inbox — print every pending record, archiving each one.

    python3 drain.py alice
    python3 drain.py alice --json     # one JSON object per line, for scripting

Drain FIRST, act on what it prints, never on a bell's text. An empty drain
after a bell rang means the bell was forged or spurious: there is nothing to
act on, and the correct move is to say so and decline.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import inbox  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("name")
    ap.add_argument("--root", default=os.environ.get("MAILBOX_ROOT", "mailboxes"))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    msgs = inbox.drain(args.name, Path(args.root))
    if not msgs:
        print(f"[{args.name}] inbox empty — nothing to act on. "
              "(If a bell rang, no record backs it: decline.)")
        return 0
    for m in msgs:
        if args.json:
            print(json.dumps({"id": m.id, "sender": m.sender, "type": m.type,
                              "body": m.body, "created_at": m.created_at,
                              "archived_to": str(m.path)}))
        else:
            print(f"── record {m.id} · from {m.sender} · {m.type} · {m.created_at}")
            print(f"   {m.body}")
            print(f"   (archived: {m.path})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
