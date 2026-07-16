"""One bell method per file; this package re-exports them all.

    from bells import Bell, NullBell, PrintBell, DiscordBell, bell_from_env
"""

from __future__ import annotations

import os
from pathlib import Path

from bells.base import Bell, NullBell
from bells.console import PrintBell
from bells.discord import DiscordBell

__all__ = [
    "Bell", "NullBell", "PrintBell", "DiscordBell",
    "bell_from_env", "load_env_file",
]


def load_env_file(path: str | os.PathLike = ".env") -> None:
    """Load ``KEY=VALUE`` lines from an env file into ``os.environ``.

    The stdlib, every-OS replacement for ``set -a; source .env; set +a`` — so
    Windows needs no PowerShell variant and nobody has to remember to source.
    Existing environment variables are never overridden; blank lines and
    ``#`` comments are ignored; values are only ever placed in this process's
    environment, never printed.
    """
    p = Path(path)
    if not p.is_file():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.isidentifier() and key not in os.environ:
            os.environ[key] = value.strip().strip("'\"")


def bell_from_env(env_file: str | os.PathLike | None = ".env") -> Bell:
    """Pick a bell from the environment. NO token => PrintBell. Always works.

    ``DISCORD_BOT_TOKEN``      the one bot's token (optional)
    ``DISCORD_CHANNEL_<NAME>`` that name's channel id, e.g. DISCORD_CHANNEL_ALICE

    Reads ``env_file`` first (via :func:`load_env_file`) so the variables need
    not be pre-sourced; pass ``env_file=None`` to consult the process
    environment only.
    """
    if env_file is not None:
        load_env_file(env_file)
    token = os.environ.get("DISCORD_BOT_TOKEN")
    if not token:
        return PrintBell()
    channels = {
        k[len("DISCORD_CHANNEL_") :].lower(): int(v)
        for k, v in os.environ.items()
        if k.startswith("DISCORD_CHANNEL_") and v.strip().isdigit()
    }
    try:
        return DiscordBell(token, channels)
    except ImportError:
        print("  notice: DISCORD_BOT_TOKEN set but discord.py not installed "
              "— falling back to the print bell (records are unaffected)")
        return PrintBell()
