#!/usr/bin/env python3
"""Shim: `python3 drain.py ...` == `bells drain ...` (kept so the cloned repo runs
with zero install — the installed `bells` command is the first-class surface)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from bells.cli import main
if __name__ == "__main__":
    raise SystemExit(main(["drain", *sys.argv[1:]]))
