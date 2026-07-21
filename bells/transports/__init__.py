"""One bell method per file; this package re-exports them all.

    from bells.transports import Bell, NullBell, PrintBell, WebhookBell, bell_from_env
"""

from __future__ import annotations

import os
from pathlib import Path

from bells.transports.base import Bell, NullBell
from bells.transports.console import PrintBell
from bells.transports.discord import WebhookBell

__all__ = [
    "Bell", "NullBell", "PrintBell", "WebhookBell",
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


def bell_from_env(env_file: str | os.PathLike | None = ".env",
                  sender: str | None = None) -> Bell:
    """Pick a bell from the environment. NO webhooks => PrintBell. Always works.

    ``DISCORD_WEBHOOK_<NAME>``  each name's channel webhook URL, e.g.
                                DISCORD_WEBHOOK_ALICE — created once in the
                                Discord UI (see docs/discord-setup.md)

    The ring POSTs the *recipient's* webhook under the sender's display name.
    No token: the shared bot is only the receive half's ears; the bell rides
    a webhook precisely so it is NOT authored by that bot (whose own messages
    every session's plugin ignores — self-wake-loop protection).

    Reads ``env_file`` first (via :func:`load_env_file`) so the variables need
    not be pre-sourced; pass ``env_file=None`` to consult the process
    environment only.
    """
    if env_file is not None:
        load_env_file(env_file)
    webhooks = {
        k[len("DISCORD_WEBHOOK_") :].lower(): v.strip()
        for k, v in os.environ.items()
        if k.startswith("DISCORD_WEBHOOK_") and v.strip().startswith("https://")
    }
    if not webhooks:
        return PrintBell()
    return WebhookBell(webhooks, sender=sender)
