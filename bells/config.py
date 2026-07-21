"""Project discovery + ``config.toml`` — bells works inside YOUR project.

bells is an installed tool, not a repo you work inside. Every project that
uses it owns its comms state at its own root:

    yourproject/
      config.toml       CONFIGURATION — channel ids, operator_id, mailbox
                        root. Committable, agent-readable. (bells init writes it.)
      .env              SECRETS — bot token, webhook URLs. Gitignored,
                        mode 600, deny-walled, human-pasted only.
      mailboxes/        the records (gitignored)
      discord-state/    per-agent plugin state (gitignored)

**Discovery is git-style:** walk up from the current directory until a
directory containing ``config.toml``, ``.env``, or ``mailboxes/`` is found;
that directory is the project root. No marker anywhere → the cwd itself.
``BELLS_PROJECT_ROOT`` overrides discovery outright.

``config.toml`` shape (see the template ``bells init`` writes):

    operator_id = "345678901234567890"
    mailbox_root = "mailboxes"          # optional

    [channels]
    alice = "123456789012345678"
    bob   = "234567890123456789"

Precedence everywhere a value is consumed: command-line flag → real
environment variable (``MAILBOX_ROOT``, ``DISCORD_CHANNEL_<NAME>``,
``DISCORD_OPERATOR_ID`` — the 12-factor override) → ``config.toml`` →
default.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

_MARKERS = ("config.toml", ".env", "mailboxes")


def find_project_root(start: Path | None = None) -> Path:
    """The comms project root: env override, else git-style upward walk."""
    override = os.environ.get("BELLS_PROJECT_ROOT", "").strip()
    if override:
        return Path(override).resolve()
    here = (start or Path.cwd()).resolve()
    for d in (here, *here.parents):
        if any((d / m).exists() for m in _MARKERS):
            return d
    return here


def load_config(root: Path | None = None) -> dict:
    """Parse ``<root>/config.toml`` (absent file → empty config)."""
    root = root or find_project_root()
    p = root / "config.toml"
    try:
        with open(p, "rb") as fh:
            return tomllib.load(fh)
    except FileNotFoundError:
        return {}
    except tomllib.TOMLDecodeError as e:
        raise SystemExit(f"Error: {p} is not valid TOML: {e}")


def channel_for(name: str, cfg: dict | None = None, root: Path | None = None) -> str:
    """The agent's inbox channel id. Env override first, then [channels]."""
    env = os.environ.get(f"DISCORD_CHANNEL_{name.upper()}", "").strip()
    if env:
        return env
    cfg = load_config(root) if cfg is None else cfg
    return str(cfg.get("channels", {}).get(name.lower(), "")).strip()


def operator_id(cfg: dict | None = None, root: Path | None = None) -> str:
    """The operator's Discord user id. Env override first."""
    env = os.environ.get("DISCORD_OPERATOR_ID", "").strip()
    if env:
        return env
    cfg = load_config(root) if cfg is None else cfg
    return str(cfg.get("operator_id", "")).strip()


def mailbox_root(cfg: dict | None = None, root: Path | None = None) -> str:
    """The mailbox root. Env override first; default ``<project>/mailboxes``.
    A relative ``mailbox_root`` is relative to the project root, not the cwd."""
    root = root or find_project_root()
    env = os.environ.get("MAILBOX_ROOT", "").strip()
    if env:
        return env
    cfg = load_config(root) if cfg is None else cfg
    val = str(cfg.get("mailbox_root", "")).strip()
    if val:
        return val if Path(val).is_absolute() else str((root / val).resolve())
    return str(root / "mailboxes")
