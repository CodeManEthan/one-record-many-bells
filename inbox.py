"""The RECORD half of the pattern: a durable file inbox.

One message = one atomically-written JSON file in the recipient's inbox
directory. That file is the SOLE record. The bell (see ``bells/``) is only an
attention ping and is rung AFTER the record lands.

Layout::

    mailboxes/<name>/inbox/     pending records  (drain reads these)
    mailboxes/<name>/archive/   consumed records (drain moves them here)

Stdlib only. No network, no database, no broker.
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_ROOT = Path(os.environ.get("MAILBOX_ROOT", "mailboxes"))


@dataclass(frozen=True)
class Message:
    """One drained record, parsed from its on-disk JSON file."""

    id: str
    to: str
    sender: str
    type: str
    body: str
    created_at: str
    path: Path  # where the record now lives (the archive) after draining


@dataclass(frozen=True)
class PostResult:
    """The outcome of a post. ``path`` is the record; the bell may have failed.

    A non-None ``bell_error`` is a NOTICE, never a failed send: the record is on
    disk and the next drain will deliver it. Degradation is latency, never loss.
    """

    path: Path
    bell_error: str | None = None


def inbox_dir(name: str, root: Path | None = None) -> Path:
    return (root or DEFAULT_ROOT) / name / "inbox"


def archive_dir(name: str, root: Path | None = None) -> Path:
    return (root or DEFAULT_ROOT) / name / "archive"


def post(
    to: str,
    body: str,
    *,
    sender: str = "operator",
    type: str = "note",
    root: Path | None = None,
    bell=None,
    verbose: bool = False,
) -> PostResult:
    """Write ONE record into ``to``'s inbox, then ring the bell. In that order.

    The record is written to a temp file and ``os.replace``d into place (atomic
    on POSIX and Windows alike), so a concurrent drain never reads a
    half-written file: the record either exists whole or does not exist at all.

    The bell is rung only after ``os.replace`` has returned — the record is
    already durable and drainable at the instant the bell is rung. A bell that
    raises is caught and reported as ``bell_error``; it never fails the send.
    """
    box = inbox_dir(to, root)
    box.mkdir(parents=True, exist_ok=True)

    created_at = datetime.now(timezone.utc).isoformat()
    msg_id = uuid.uuid4().hex[:12]
    payload = {
        "id": msg_id,
        "to": to,
        "sender": sender,
        "type": type,
        "body": body,
        "created_at": created_at,
    }
    stamp = created_at.replace(":", "").replace("-", "").replace(".", "")
    final = box / f"{stamp}-{msg_id}.json"
    tmp = box / f".{final.name}.tmp"
    tmp.write_text(json.dumps(payload, indent=2))

    # --- RECORD LANDS HERE (atomic) --------------------------------------
    os.replace(tmp, final)
    # --- ...and only now may the bell ring -------------------------------

    if verbose:
        print(f"  RECORD landed: {final} (exists={final.exists()})")

    bell_error = None
    if bell is not None:
        try:
            bell.ring(to, preview=body, record_path=final)
        except Exception as e:  # noqa: BLE001 — a bell is best-effort by design
            bell_error = f"{e.__class__.__name__}: {e}"
            if verbose:
                print(f"  BELL FAILED ({bell_error}) — latency, never loss: the "
                      f"record stands and {to}'s next drain delivers it.")

    return PostResult(path=final, bell_error=bell_error)


def peek(name: str, root: Path | None = None) -> list[Path]:
    """The pending record paths, oldest-first. Reads nothing, consumes nothing."""
    box = inbox_dir(name, root)
    if not box.is_dir():
        return []
    return sorted(box.glob("*.json"))


def drain(name: str, root: Path | None = None) -> list[Message]:
    """Read + ARCHIVE every pending record for ``name``, oldest-first.

    Drain does not delete: each consumed record is ``os.replace``d into
    ``mailboxes/<name>/archive/`` so the record survives its own consumption
    (grep your comms log). An unparseable file is left in place, loudly, rather
    than being lost.
    """
    arc = archive_dir(name, root)
    arc.mkdir(parents=True, exist_ok=True)
    out: list[Message] = []
    for path in peek(name, root):
        try:
            doc = json.loads(path.read_text())
            fields = (doc["id"], doc["to"], doc["sender"], doc["type"], doc["body"])
        except (OSError, ValueError, KeyError) as e:
            print(f"  notice: unreadable record left in place: {path} ({e})")
            continue
        dest = arc / path.name
        os.replace(path, dest)
        out.append(
            Message(
                id=fields[0],
                to=fields[1],
                sender=fields[2],
                type=fields[3],
                body=fields[4],
                created_at=doc.get("created_at", ""),
                path=dest,
            )
        )
    return out
