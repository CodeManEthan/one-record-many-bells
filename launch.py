"""Launch a Claude Code session with its Discord bell connected from breath one.

    python3 launch.py alice            # → claude --agent alice, channel armed by the HARNESS
    python3 launch.py bob --continue   # extra args pass through to claude

This is the receive half of the **discord** channel, and the whole point of
it: the thing that holds the Discord connection is Claude Code itself (via
the forked channel plugin in ``plugins/discord/``), not a script the agent
runs. A message landing in the agent's channel wakes the idle session and
boots a turn. The agent arms nothing, re-arms nothing, spends nothing while
idle, and cannot forget to listen — the sender's ring IS the wake. On any
wake the agent's first act is still ``drain.py``: the Discord message is only
ever the bell, never the record.

The topology is **one shared bot + one webhook per channel**. Every session's
plugin connects as the one bot (its ears); every bell rides the *recipient
channel's webhook* (see ``bells/discord.py`` for why that split is what makes
the wake possible at all). Each session wakes only on its own channel — the
allowlist this script generates is scoped to exactly that.

What this script does before handing off to ``claude``:

1. Reads ``.env`` (never sourced by you, never printed) for the bot token,
   this agent's channel id and webhook, and the operator's user id.
2. Generates ``discord-state/<name>/access.json`` — who may ring this agent:
   the operator plus this channel's webhook, scoped to this agent's own
   channel; DMs disabled outright (the bot is shared — the channel is the
   only door). Fresh every launch; never hand-edited.
3. On first run, registers the repo's own local plugin marketplace
   (``plugins/`` → marketplace ``ormb``) and installs the vendored fork from
   it (kept default-disabled globally — only bell sessions enable it). Then
   replaces itself (``exec``) with ``claude`` carrying the exact flag set
   that arms the channel:

       claude --agent <name>
         --settings '{"enabledPlugins": {"discord@ormb": true}}'
         --dangerously-load-development-channels plugin:discord@ormb

   Hard-won flag facts (proven by live spike, twice): channel registration
   resolves the plugin id against the INSTALLED-marketplace registry — a
   bare ``--plugin-dir`` load is invisible to it (the session shows "plugin
   not installed" and rings never wake it), which is why the marketplace
   install exists. ``--channels`` requires a managed-settings allowlist and
   silently skips anything else, so the ``--dangerously-load-...`` flag —
   scoped to exactly our plugin id — is the arming form. It raises a
   one-keystroke confirmation at startup on every launch: that is Claude
   Code asking you to vouch for locally-authored channel code. You
   wrote/vendored it, so confirm.

Two config surfaces by trust level (see docs/discord-setup.md):

    .env          SECRETS — gitignored, mode 600, deny-walled, human-pasted:
                    DISCORD_BOT_TOKEN          the one shared bot's token
                    DISCORD_WEBHOOK_<NAME>     each channel's webhook URL
    config.toml   CONFIGURATION — committable, agent-readable (config.py
                  is the reader; copy config.toml.example):
                    [channels] <name>          each agent's inbox channel id
                    operator_id                your Discord user id
                    mailbox_root               optional mailbox relocation
                  (env vars DISCORD_CHANNEL_<NAME> / DISCORD_OPERATOR_ID /
                  MAILBOX_ROOT override it — the 12-factor escape hatch.)

The token goes into the child process environment only — never argv, never a
file this script writes, never printed. The webhook URL is read only to parse
its numeric id; the URL itself is never printed either.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
from bells import load_env_file  # noqa: E402

# The plugin is carried by the repo's own local marketplace (plugins/
# .claude-plugin/marketplace.json, name "ormb") and INSTALLED from it, so the
# channels subsystem can resolve the id — a bare --plugin-dir load registers
# under the reserved session marketplace "inline", which channel registration
# does NOT resolve against (observed live on claude 2.1.216: the session
# banner reads "plugin not installed" and rings never wake it).
PLUGIN_ID = "discord@ormb"
MARKETPLACE_NAME = "ormb"
MARKETPLACE_DIR = "plugins"
PLUGIN_DIR = "plugins/discord"
STATE_ROOT = "discord-state"


def ensure_plugin_installed(claude_bin: str) -> bool:
    """One-time (idempotent) registration: add the repo's marketplace and
    install the plugin from it. Detection reads the harness's own registry
    files; the mutating commands run only when actually needed."""
    plugins_home = Path.home() / ".claude" / "plugins"
    try:
        marketplaces = (plugins_home / "known_marketplaces.json").read_text()
    except OSError:
        marketplaces = ""
    if f'"{MARKETPLACE_NAME}"' not in marketplaces:
        print(f"[setup] registering local plugin marketplace '{MARKETPLACE_NAME}'…")
        if subprocess.run([claude_bin, "plugin", "marketplace", "add",
                           str(Path(MARKETPLACE_DIR).resolve())]).returncode != 0:
            return False
    try:
        installed = (plugins_home / "installed_plugins.json").read_text()
    except OSError:
        installed = ""
    if f'"{PLUGIN_ID}"' not in installed:
        print(f"[setup] installing {PLUGIN_ID} from the local marketplace…")
        if subprocess.run([claude_bin, "plugin", "install", PLUGIN_ID]).returncode != 0:
            return False
        # Default-off globally: only bell sessions (this launcher) enable it,
        # so ordinary claude sessions never connect the bot.
        subprocess.run([claude_bin, "plugin", "disable", PLUGIN_ID])
    return True


def webhook_id_from_url(url: str) -> str | None:
    """Parse the numeric webhook id out of a webhook URL, without ever
    exposing the URL's token half. Shape: .../api/webhooks/<id>/<token>."""
    parts = url.rstrip("/").split("/")
    try:
        i = parts.index("webhooks")
    except ValueError:
        return None
    if len(parts) > i + 1 and parts[i + 1].isdigit():
        return parts[i + 1]
    return None


def write_access_json(name: str, channel_id: str) -> Path:
    """Generate ``discord-state/<name>/access.json`` — who may ring ``name``.

    Scoped to this agent's OWN channel only: the operator (if
    DISCORD_OPERATOR_ID is set) + this channel's webhook id (parsed from
    DISCORD_WEBHOOK_<NAME>). An empty list means the plugin admits anyone in
    the channel — tolerable on a private demo server; the ids tighten it.
    DMs are disabled outright: the bot is shared across sessions, so a DM
    would reach every agent at once — the channel is the only door.
    """
    me = name.upper()
    operator = config.operator_id()
    allow = [operator] if operator else []
    hook_id = webhook_id_from_url(os.environ.get(f"DISCORD_WEBHOOK_{me}", "").strip())
    if hook_id:
        allow.append(hook_id)

    state_dir = Path(STATE_ROOT) / name
    state_dir.mkdir(parents=True, exist_ok=True)
    state_dir.chmod(0o700)
    access = {
        # DMs must be dead (the bot is shared — a DM would reach every
        # session), but NOT via dmPolicy "disabled": the plugin treats
        # "disabled" as a GLOBAL inbound off-switch (gate() drops guild
        # messages too — learned the hard way; it silently killed every
        # wake). "allowlist" + an empty top-level allowFrom drops every DM
        # while leaving the per-channel groups path fully live.
        "dmPolicy": "allowlist",
        "allowFrom": [],
        "groups": {channel_id: {"allowFrom": allow, "requireMention": False}},
        "pending": {},
    }
    path = state_dir / "access.json"
    path.write_text(json.dumps(access, indent=2) + "\n")
    path.chmod(0o600)
    return state_dir


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
        print(__doc__)
        return 2
    name = sys.argv[1].lower()
    passthrough = sys.argv[2:]

    os.chdir(Path(__file__).resolve().parent)  # everything is repo-root-relative
    load_env_file(".env")  # secrets — deny-walled
    cfg = config.load_config()
    me = name.upper()

    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    if not token:
        print(
            "Error: no DISCORD_BOT_TOKEN in .env.\n"
            "Run the setup ceremony first: claude --agent setup — or use the local\n"
            f"channel, which needs none of this: claude --agent {name}",
            file=sys.stderr,
        )
        return 3

    channel = config.channel_for(name, cfg)
    if not channel.isdigit():
        print(
            f"Error: no channel id for {name!r} — set [channels] {name} in config.toml\n"
            f"(copy config.toml.example; see docs/discord-setup.md).",
            file=sys.stderr,
        )
        return 3

    plugin_dir = Path(PLUGIN_DIR)
    if not (plugin_dir / ".claude-plugin").is_dir():
        print(f"Error: vendored plugin not found at {plugin_dir}/.", file=sys.stderr)
        return 3

    # One-time dependency install, done HERE (single process, before exec) and
    # deliberately NOT in the plugin's start script: two sessions launching
    # together would race concurrent `bun install`s in the shared plugin dir
    # (observed: `Failed to link which: EEXIST` — one session's channel then
    # silently never comes up).
    if not (plugin_dir / "node_modules").is_dir():
        if shutil.which("bun") is None:
            print("Error: the channel plugin runs on bun (https://bun.sh) — "
                  "install it first.", file=sys.stderr)
            return 3
        print(f"[{name}] first run: installing plugin dependencies (bun install)…")
        r = subprocess.run(["bun", "install", "--no-summary"], cwd=plugin_dir)
        if r.returncode != 0:
            print("Error: bun install failed in plugins/discord/.", file=sys.stderr)
            return 3

    claude_bin = os.environ.get("CLAUDE_BIN", "").strip() or "claude"
    if not ensure_plugin_installed(claude_bin):
        print("Error: could not register/install the channel plugin — see above.",
              file=sys.stderr)
        return 3

    state_dir = write_access_json(name, channel)

    argv = [
        claude_bin,
        "--agent", name,
        "--settings", json.dumps({"enabledPlugins": {PLUGIN_ID: True}}),
        "--dangerously-load-development-channels", f"plugin:{PLUGIN_ID}",
        *passthrough,
    ]
    env = dict(os.environ)
    env["DISCORD_BOT_TOKEN"] = token          # the plugin reads this (server.ts)
    env["DISCORD_STATE_DIR"] = str(state_dir.resolve())

    print(f"[{name}] discord channel armed by the harness — state: {state_dir}/")
    print(f"[{name}] launching: {' '.join(shlex.quote(a) for a in argv)}")
    print(f"[{name}] claude will ask you to confirm loading the local channel plugin")
    print(f"[{name}] (installed from this repo's {PLUGIN_DIR}/ — you vouch for it): confirm it.")
    try:
        os.execvpe(claude_bin, argv, env)
    except FileNotFoundError:
        print(f"Error: `{claude_bin}` not found — install Claude Code first.", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
