"""``config.toml`` — the configuration file (addresses + settings, never secrets).

Two files, split by trust level:

    .env          SECRETS — bot token, webhook URLs. Gitignored, mode 600,
                  deny-walled (agents cannot read it), human-pasted only.
    config.toml   CONFIGURATION — channel ids, the operator's user id, the
                  mailbox root. Committable, agent-readable, agent-writable.

Shape (see ``config.toml.example``):

    operator_id = "345678901234567890"
    mailbox_root = "mailboxes"          # optional

    [channels]
    alice = "123456789012345678"
    bob   = "234567890123456789"

Precedence everywhere a value is consumed: command-line flag → real
environment variable (``MAILBOX_ROOT``, ``DISCORD_CHANNEL_<NAME>``,
``DISCORD_OPERATOR_ID`` — the 12-factor override, and the pre-split
backward-compat path) → ``config.toml`` → default.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

_HERE = Path(__file__).resolve().parent
CONFIG_PATH = _HERE / "config.toml"


def load_config(path: Path | None = None) -> dict:
    """Parse ``config.toml`` (absent file → empty config, never an error)."""
    p = path or CONFIG_PATH
    try:
        with open(p, "rb") as fh:
            return tomllib.load(fh)
    except FileNotFoundError:
        return {}
    except tomllib.TOMLDecodeError as e:
        raise SystemExit(f"Error: {p} is not valid TOML: {e}")


def channel_for(name: str, cfg: dict | None = None) -> str:
    """The agent's inbox channel id. Env override first, then [channels]."""
    env = os.environ.get(f"DISCORD_CHANNEL_{name.upper()}", "").strip()
    if env:
        return env
    cfg = load_config() if cfg is None else cfg
    return str(cfg.get("channels", {}).get(name.lower(), "")).strip()


def operator_id(cfg: dict | None = None) -> str:
    """The operator's Discord user id. Env override first."""
    env = os.environ.get("DISCORD_OPERATOR_ID", "").strip()
    if env:
        return env
    cfg = load_config() if cfg is None else cfg
    return str(cfg.get("operator_id", "")).strip()


def mailbox_root(cfg: dict | None = None) -> str:
    """The mailbox root. Env override first; default: mailboxes/ next to
    the scripts (cwd-independent on purpose)."""
    env = os.environ.get("MAILBOX_ROOT", "").strip()
    if env:
        return env
    cfg = load_config() if cfg is None else cfg
    val = str(cfg.get("mailbox_root", "")).strip()
    if val:
        # A relative mailbox_root is relative to the repo, not the cwd.
        return str((_HERE / val).resolve()) if not Path(val).is_absolute() else val
    return str(_HERE / "mailboxes")
