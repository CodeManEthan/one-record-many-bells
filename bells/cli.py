"""bells — one record, many bells. The CLI.

    bells init                        scaffold comms into the CURRENT project
    bells post alice "hi" --sender bob --bell env
    bells drain alice                 print + archive every pending record
    bells arm alice --timeout 3600    LOCAL receive: block until woken
    bells wrap alice -- <your command...>
                                    DISCORD receive: run YOUR launch command
                                    with the channel grafted on
    bells launch alice                sugar: bells wrap alice -- claude --agent alice
    bells setup                       one-time machine setup (plugin install)

bells is installed once (``pip install one-record-many-bells``) and used from
inside YOUR project — the project root is discovered git-style (see
``bells.config``), and all state (``mailboxes/``, ``config.toml``, ``.env``,
``discord-state/``) lives there, not in this package.
"""

from __future__ import annotations

import argparse
import json
import os
import select
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

from bells import __version__, config, inbox, watcher
from bells.transports import Bell, PrintBell, bell_from_env, load_env_file

PLUGIN_ID = "discord@bells"
MARKETPLACE_NAME = "bells"


# ---------------------------------------------------------------- helpers


def _project() -> Path:
    root = config.find_project_root()
    load_env_file(root / ".env")  # secrets — deny-walled; never printed
    return root


def _root_arg(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--root", default=None,
                    help="mailbox root (default: from config.toml / MAILBOX_ROOT)")


def _mailboxes(args: argparse.Namespace, project: Path) -> Path:
    return Path(args.root) if args.root else Path(config.mailbox_root(root=project))


def data_dir() -> Path:
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "bells"


def packaged_plugin_dir() -> Path:
    """The marketplace tree shipped inside this package (bells/plugin)."""
    return Path(__file__).resolve().parent / "plugin"


# ---------------------------------------------------------------- verbs


class DeadBell(Bell):
    """A bell whose transport is down. For demonstrating clause 4 on demand."""

    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        raise ConnectionError("the bell transport is down")


def cmd_post(args: argparse.Namespace) -> int:
    project = _project()
    bell = {"print": PrintBell,
            "env": lambda: bell_from_env(project / ".env", sender=args.sender),
            "none": lambda: None,
            "dead": DeadBell}[args.bell]()
    inbox.post(args.to, args.body, sender=args.sender, type=args.type,
               root=_mailboxes(args, project), bell=bell, verbose=True)
    return 0


def cmd_drain(args: argparse.Namespace) -> int:
    project = _project()
    msgs = inbox.drain(args.name, _mailboxes(args, project))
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


def cmd_arm(args: argparse.Namespace) -> int:
    project = _project()
    root = _mailboxes(args, project)
    watch = watcher.Watch.open(inbox.inbox_dir(args.name, root))
    print(f"[{args.name}] armed on {inbox.inbox_dir(args.name, root)} — blocking, "
          "zero tokens while asleep.", flush=True)
    deadline = None if args.timeout is None else time.monotonic() + args.timeout
    try:
        while True:
            pending = inbox.peek(args.name, root)
            if pending:
                print(f"[{args.name}] WOKEN — {len(pending)} record(s) pending. "
                      f"Drain now: bells drain {args.name}")
                return 0
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0:
                print(f"[{args.name}] timeout — inbox empty. Re-arm or finish.")
                return 2
            if watch.fd is None:  # poll fallback: cap each nap
                remaining = 0.5 if remaining is None else min(0.5, remaining)
                time.sleep(remaining)
                continue
            ready, _, _ = select.select([watch.fd], [], [], remaining)
            for fd in ready:
                try:
                    os.read(fd, 65536)  # consume events; peek arbitrates
                except BlockingIOError:
                    continue
    finally:
        watch.close()


# ------------------------------------------------------- discord channel


def webhook_id_from_url(url: str) -> str | None:
    """The numeric webhook id, without ever exposing the URL's token half."""
    parts = url.rstrip("/").split("/")
    try:
        i = parts.index("webhooks")
    except ValueError:
        return None
    if len(parts) > i + 1 and parts[i + 1].isdigit():
        return parts[i + 1]
    return None


def write_access_json(project: Path, name: str, channel_id: str) -> Path:
    """Generate ``<project>/discord-state/<name>/access.json`` — who may ring
    ``name``: the operator + this channel's own webhook, scoped to this
    channel only. DMs are dead via allowlist+empty (NOT dmPolicy "disabled" —
    the plugin treats that as a GLOBAL inbound off-switch; learned live)."""
    operator = config.operator_id(root=project)
    allow = [operator] if operator else []
    hook = webhook_id_from_url(
        os.environ.get(f"DISCORD_WEBHOOK_{name.upper()}", "").strip())
    if hook:
        allow.append(hook)
    state_dir = project / "discord-state" / name
    state_dir.mkdir(parents=True, exist_ok=True)
    state_dir.chmod(0o700)
    access = {
        "dmPolicy": "allowlist",
        "allowFrom": [],
        "groups": {channel_id: {"allowFrom": allow, "requireMention": False}},
        "pending": {},
    }
    p = state_dir / "access.json"
    p.write_text(json.dumps(access, indent=2) + "\n")
    p.chmod(0o600)
    return state_dir


def _claude_bin() -> str:
    return os.environ.get("CLAUDE_BIN", "").strip() or "claude"


def sync_plugin_to_data_dir() -> Path:
    """Copy the packaged marketplace tree to ``~/.local/share/bells/plugin``.

    The marketplace is registered at the DATA DIR, never at the package or a
    repo checkout: package paths change on every upgrade/branch switch, and a
    registration pointing into one goes stale silently."""
    src = packaged_plugin_dir()
    dst = data_dir() / "plugin"
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dst, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("node_modules", ".pytest_cache"))
    return dst


def ensure_plugin_installed(quiet: bool = False) -> bool:
    """Idempotent machine setup: plugin deps, marketplace registration (at the
    data dir, with stale-path repair), install, default-disabled."""
    claude = _claude_bin()
    dst = sync_plugin_to_data_dir()

    # Plugin JS deps — installed HERE, single-process (two sessions launching
    # together must never race concurrent bun installs; learned live: EEXIST).
    if not (dst / "discord" / "node_modules").is_dir():
        if shutil.which("bun") is None:
            print("Error: the channel plugin runs on bun (https://bun.sh) — "
                  "install it first.", file=sys.stderr)
            return False
        if not quiet:
            print("[bells setup] installing plugin dependencies (bun install)…")
        if subprocess.run(["bun", "install", "--no-summary"],
                          cwd=dst / "discord").returncode != 0:
            return False

    plugins_home = Path.home() / ".claude" / "plugins"
    try:
        marketplaces = json.loads(
            (plugins_home / "known_marketplaces.json").read_text())
    except (OSError, json.JSONDecodeError):
        marketplaces = {}
    entry = marketplaces.get(MARKETPLACE_NAME)
    if entry and entry.get("installLocation") not in (str(dst),):
        # Stale registration (an old checkout path). Repair loudly.
        if not quiet:
            print(f"[bells setup] re-pointing marketplace '{MARKETPLACE_NAME}' at {dst}…")
        subprocess.run([claude, "plugin", "uninstall", PLUGIN_ID],
                       capture_output=True)
        subprocess.run([claude, "plugin", "marketplace", "remove", MARKETPLACE_NAME],
                       capture_output=True)
        entry = None
    if entry is None:
        if not quiet:
            print(f"[bells setup] registering plugin marketplace '{MARKETPLACE_NAME}'…")
        if subprocess.run([claude, "plugin", "marketplace", "add", str(dst)]
                          ).returncode != 0:
            return False
    try:
        installed = (plugins_home / "installed_plugins.json").read_text()
    except OSError:
        installed = ""
    if f'"{PLUGIN_ID}"' not in installed:
        if not quiet:
            print(f"[bells setup] installing {PLUGIN_ID}…")
        if subprocess.run([claude, "plugin", "install", PLUGIN_ID]).returncode != 0:
            return False
        # Default-off globally: only wrapped sessions enable it, so ordinary
        # claude sessions never connect the bot.
        subprocess.run([claude, "plugin", "disable", PLUGIN_ID],
                       capture_output=True)
    return True


CHANNEL_FLAGS = [
    "--settings", json.dumps({"enabledPlugins": {PLUGIN_ID: True}}),
    "--dangerously-load-development-channels", f"plugin:{PLUGIN_ID}",
]


def _channel_env(project: Path, name: str) -> dict[str, str] | None:
    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    if not token:
        print("Error: no DISCORD_BOT_TOKEN in .env — run the Discord setup "
              "(docs/discord-setup.md), or use the local channel (bells arm).",
              file=sys.stderr)
        return None
    channel = config.channel_for(name, root=project)
    if not channel.isdigit():
        print(f"Error: no channel id for {name!r} — set [channels] {name} "
              f"in config.toml.", file=sys.stderr)
        return None
    state_dir = write_access_json(project, name, channel)
    return {
        "DISCORD_BOT_TOKEN": token,
        "DISCORD_STATE_DIR": str(state_dir.resolve()),
    }


def cmd_wrap(args: argparse.Namespace) -> int:
    project = _project()
    if args.print_flags:
        print(" ".join(shlex.quote(a) for a in CHANNEL_FLAGS))
        return 0
    extra = _channel_env(project, args.name)
    if extra is None:
        return 3
    if args.print_env:
        # For launch surfaces we can't exec-wrap (IDEs, supervisors). The
        # token value is deliberately NOT printed; source .env yourself.
        print(f"export DISCORD_STATE_DIR={shlex.quote(extra['DISCORD_STATE_DIR'])}")
        print("# plus DISCORD_BOT_TOKEN from your .env — not printed here")
        return 0
    if not args.command:
        print("Error: bells wrap needs a command: bells wrap alice -- claude --agent alice",
              file=sys.stderr)
        return 2
    if not ensure_plugin_installed(quiet=True):
        return 3
    argv = list(args.command) + CHANNEL_FLAGS
    env = dict(os.environ) | extra
    print(f"[{args.name}] discord channel armed by the harness — "
          f"state: {extra['DISCORD_STATE_DIR']}")
    print(f"[{args.name}] exec: {' '.join(shlex.quote(a) for a in argv)}")
    print(f"[{args.name}] claude will ask you to confirm loading the local "
          "channel plugin — confirm it (it is the vendored fork this tool ships).")
    try:
        os.execvpe(argv[0], argv, env)
    except FileNotFoundError:
        print(f"Error: `{argv[0]}` not found.", file=sys.stderr)
        return 3


def cmd_launch(args: argparse.Namespace) -> int:
    args.command = [_claude_bin(), "--agent", args.name, *args.command]
    args.print_env = args.print_flags = False
    return cmd_wrap(args)


# ------------------------------------------------------------ init/setup


def cmd_init(args: argparse.Namespace) -> int:
    """Scaffold comms into the CURRENT project (never overwrites)."""
    project = Path.cwd()
    tpl = Path(__file__).resolve().parent / "templates"
    local_agents = args.agents or ["alice", "bob"]
    channel_agents = args.channel_agents or []
    wrote: list[str] = []

    cfgp = project / "config.toml"
    if not cfgp.exists():
        # Only channel-method agents need a Discord channel id.
        channels = "\n".join(f'{a} = ""' for a in channel_agents) or \
            '# <name> = ""   (channel-method agents only)'
        cfgp.write_text((tpl / "config.toml").read_text().replace(
            "{{CHANNELS}}", channels))
        wrote.append("config.toml")

    for skill in ("inbox-comms", "channel-comms", "standby"):
        skill_dst = project / ".claude" / "skills" / skill
        if not skill_dst.exists():
            skill_dst.mkdir(parents=True)
            shutil.copy(tpl / f"{skill}-SKILL.md", skill_dst / "SKILL.md")
            wrote.append(f".claude/skills/{skill}/SKILL.md")

    agents_dir = project / ".claude" / "agents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    everyone = [*local_agents, *channel_agents]
    for method, names in (("local", local_agents), ("channel", channel_agents)):
        agent_tpl = (tpl / f"agent-{method}.md").read_text()
        for a in names:
            p = agents_dir / f"{a}.md"
            if not p.exists():
                peers = ", ".join(x for x in everyone if x != a) or "your peers"
                p.write_text(agent_tpl.replace("{{NAME}}", a).replace("{{PEERS}}", peers))
                wrote.append(f".claude/agents/{a}.md")

    sp = project / ".claude" / "settings.json"
    if not sp.exists():
        sp.parent.mkdir(parents=True, exist_ok=True)
        sp.write_text(json.dumps({"permissions": {
            "deny": ["Read(./.env)"],
            "allow": ["Bash(bells *)"],
        }}, indent=2) + "\n")
        wrote.append(".claude/settings.json")
    else:
        print("  note: .claude/settings.json exists — add yourself: "
              'deny Read(./.env); allow "Bash(bells *)".')

    gi = project / ".gitignore"
    wanted = ["# one-record-many-bells runtime + secrets",
              ".env", "mailboxes/", "discord-state/"]
    existing = gi.read_text() if gi.exists() else ""
    missing = [w for w in wanted[1:] if w not in existing.split("\n")]
    if missing:
        with open(gi, "a") as fh:
            fh.write("\n" + "\n".join([wanted[0], *missing]) + "\n")
        wrote.append(".gitignore (+entries)")

    for w in wrote:
        print(f"  wrote {w}")
    if not wrote:
        print("  nothing to do — already scaffolded.")
    print("\nLocal-method agents work now:  claude --agent <name>, then type /standby")
    print("  (the kickoff — an unkicked local agent never arms)")
    print("Channel-method agents (bells init --channel-agents <names>) need")
    print("docs/discord-setup.md once, then:")
    print("  bells wrap <name> -- <your claude command>   # or: bells launch <name>")
    print("  (nothing to type — the first ring starts their first turn)")
    print("Existing agents of your own? Teach them with the skills instead:")
    print("  .claude/skills/inbox-comms/ (local) or channel-comms/ (discord).")
    return 0


def cmd_setup(args: argparse.Namespace) -> int:
    return 0 if ensure_plugin_installed() else 1


# ----------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="bells", description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"bells {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("post", help="write a record, then ring a bell — in that order")
    p.add_argument("to")
    p.add_argument("body")
    p.add_argument("--sender", default="operator")
    p.add_argument("--type", default="note")
    p.add_argument("--bell", choices=["print", "env", "none", "dead"], default="print")
    _root_arg(p)
    p.set_defaults(fn=cmd_post)

    p = sub.add_parser("drain", help="print + archive every pending record")
    p.add_argument("name")
    p.add_argument("--json", action="store_true")
    _root_arg(p)
    p.set_defaults(fn=cmd_drain)

    p = sub.add_parser("arm", help="LOCAL receive: block until woken (exit 0 = drain now)")
    p.add_argument("name")
    p.add_argument("--timeout", type=float, default=None)
    _root_arg(p)
    p.set_defaults(fn=cmd_arm)

    p = sub.add_parser("wrap", help="run YOUR launch command with the discord channel grafted on")
    p.add_argument("name")
    p.add_argument("command", nargs=argparse.REMAINDER,
                   help="your command (prefix with --)")
    p.add_argument("--print-env", action="store_true")
    p.add_argument("--print-flags", action="store_true")
    p.set_defaults(fn=cmd_wrap)

    p = sub.add_parser("launch", help="sugar: bells wrap <name> -- claude --agent <name>")
    p.add_argument("name")
    p.add_argument("command", nargs=argparse.REMAINDER,
                   help="extra claude args")
    p.set_defaults(fn=cmd_launch)

    p = sub.add_parser("init", help="scaffold comms into the current project")
    p.add_argument("--agents", nargs="*", default=None,
                   help="local-method agent names (default: alice bob)")
    p.add_argument("--channel-agents", nargs="*", default=None,
                   help="channel-method (discord bell) agent names (default: none)")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("setup", help="one-time machine setup: install the channel plugin")
    p.set_defaults(fn=cmd_setup)

    args = ap.parse_args(argv)
    # argparse.REMAINDER quirks: it keeps a leading "--", and it swallows
    # trailing options (`bells wrap alice --print-flags`) — promote ours back.
    cmd = getattr(args, "command", None)
    if cmd is not None:
        for flag, attr in (("--print-flags", "print_flags"),
                           ("--print-env", "print_env")):
            if flag in cmd and hasattr(args, attr):
                setattr(args, attr, True)
                cmd = [a for a in cmd if a != flag]
        if cmd and cmd[0] == "--":
            cmd = cmd[1:]
        args.command = cmd
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
