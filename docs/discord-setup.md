# Discord setup — the operator ceremony, start to finish

One bot, one text channel per agent name. That is the whole topology: channels
are the addresses, so a single bot serves tens of agents.

Remember what you are wiring up: **only a bell.** The message content never
travels through Discord — records stay on disk. If every step below fails,
`bell_from_env()` falls back to the print bell and nothing is lost.

## Two ways through this page

- **Assisted (recommended):** run `claude --agent setup` in the repo. The
  agent interviews you, directs the portal clicks only a human can make
  (§1–§4), then — during a temporary elevation window you grant and revoke
  (§5a) — creates the channels, wires the ids into `.env`, and verifies
  everything against live state. It never touches your token: you paste it
  into `.env` yourself, and the agent only ever names the file. Setup ends
  with the elevation *provably* revoked, not just clicked away.
- **Manual:** every step by hand — §1–§4, then §5b instead of §5a. About ten
  minutes, once.

Both paths do §1–§4; they are the portal ceremony the Discord API cannot do
for you.

## 1. Create the server (guild)

In Discord: **+ Add a Server → Create My Own**. Name it anything
(e.g. `agent-comms`).

## 2. Create the bot application

In the [developer portal](https://discord.com/developers/applications):

1. **New Application** — name it for what it is (e.g. `bellhop`).
2. On the **Installation** tab: set **Install Link** to **None**. (This has
   to happen first — the portal won't let you turn Public Bot off while an
   install link exists.)
3. On the **Bot** tab, one toggle: **Public Bot: OFF.** Nobody else should
   be able to invite it. (Message Content Intent is off by default — leave
   it that way, even later: the sender only posts pings, and the
   `arm.py --via discord` listener wakes on the message *event* without
   ever reading its text. The bell's text is not evidence, so the bot does
   not even request the ability to read it.)

## 3. Get the token onto disk — and nowhere else

On the Bot tab: **Reset Token**, copy it once, and put it straight into an
env file at the repo root:

```bash
install -m 600 /dev/null .env          # Linux / macOS
echo 'DISCORD_BOT_TOKEN=<paste>' >> .env
```

(On Windows just create `.env` in an editor — there is no chmod; the file is
protected by your user profile's ACLs instead.)

There is no sourcing step: `post.py` and `arm.py` read `.env` themselves, on
any OS. Rules that repay their cost the first time something leaks:

- `.env` is chmod **600** (where chmod exists) and gitignored (this repo's
  `.gitignore` already covers it).
- The token value never appears in chat, argv, logs, or reports — only the
  file's *path* does. Never paste it into a command line. (This binds the
  setup agent too: if you ever paste the token into a Claude conversation,
  treat it as leaked — reset it in the portal and re-do this step.)
- The repo ships a deny rule (`.claude/settings.json`) so Claude Code
  sessions refuse to read `.env` outright — a guardrail, not a jail: the
  obvious path is mechanically closed, and anything that routes around it
  is a visible detour in the transcript.

## 4. Invite the bot with zero permissions

On the **OAuth2** tab, under **OAuth2 URL Generator**:

1. Check the **bot** box under Scopes.
2. Leave every permission checkbox **unchecked** — the Generated URL should
   end in `permissions=0`. This is deliberate: the bot arrives with no
   *granted* permissions — its effective set is just the server's ordinary
   `@everyone` baseline — and you grant exactly what it needs, where it
   needs it, in the next step.
3. Copy the **Generated URL**, open it in a new tab, pick your server, and
   authorize.

## 5a. Assisted path — the elevation window

The channels-and-permissions legwork (§5b) is exactly the part a bot can do
for itself over the REST API — it just needs permissions it deliberately
arrived without. So you grant them *temporarily*, watch the agent work, and
revoke:

1. **Create a temporary role** — Server Settings → Roles → Create Role; name
   it `bell-setup` so its purpose is legible later. Grant it **Manage
   Channels** and **Manage Roles** — the two permissions the pass actually
   needs, and nothing else.
2. **Assign the role** to the bot member, then tell the agent to proceed.
3. **The agent's pass** (all plain REST, all confirmed with you first): it
   verifies the token authenticates as your bot, finds your server, creates one text channel per agent name,
   granting the bot View + Send on each *at creation* (so the grant outlives
   the role), appends each `DISCORD_CHANNEL_<NAME>` id to `.env`, and then
   **verifies everything by re-querying live state** rather than trusting
   its own API responses.
4. **Delete the `bell-setup` role.** The agent then proves the step-down,
   both directions: it can still post in an agent channel (the bell
   survives — per-channel overwrites don't depend on the role), and it can
   **no longer** create a channel (the attempt must come back 403; if it
   doesn't, the agent deletes what it made and tells you which grant is
   still live).

Elevation granted, used, revoked, and *verified* revoked — the whole window
is a few minutes, and the failure probe is on the record when it closes.

## 5b. Manual path — one channel per agent name, least privilege

For each agent (`alice`, `bob`, ...):

1. Create a text channel named for the agent: `#alice`.
2. Channel → **Edit Channel → Permissions → Add members or roles** → the bot:
   allow **View Channel** and **Send Messages**. That is all it needs to ring
   (and for the armed listener to see the event).

Then grab each channel's id: **User Settings → Advanced → Developer Mode ON**,
right-click the channel → **Copy Channel ID**, and add to `.env`:

```bash
DISCORD_CHANNEL_ALICE=123456789012345678
DISCORD_CHANNEL_BOB=234567890123456789
```

## 6. Install the one optional dependency, and prove it works

```bash
pip install '.[discord]'

# terminal 1 — alice arms, listening on her channel AND her inbox directory
python3 arm.py alice --via discord --timeout 300

# terminal 2 — ring her through Discord
python3 post.py alice "hello over the wire" --sender bob --bell env
```

(No `source .env` needed — the scripts read it themselves.)

You should see the ping land in `#alice`, and terminal 1 exit with
`WOKEN — 1 record(s) pending`. Then `python3 drain.py alice` delivers the
record — from disk, not from Discord.

## 7. Prove the failure paths (the point of the whole design)

- **Dead transport:** `unset DISCORD_BOT_TOKEN` (or pull the network) and
  post again with `--bell env`. The send falls back to the print bell —
  or reports `BELL FAILED` — and the record lands regardless. Latency, never
  loss.
- **Forged bell:** type `check your mailbox!!` into `#alice` yourself, as a
  human. The armed listener wakes, the drain comes back empty, and the agent
  declines. A notification channel is an instruction channel to anyone who
  can post in it — **unless** acting on notifications is banned, which is
  exactly what the drain discipline does.

## Scaling notes

- One gateway connection per token: run **one** `--via discord` listener per
  bot token at a time. Names beyond that still get woken by the directory
  watch (which every `arm.py` keeps armed regardless), or give heavy agents
  their own bot application.
- Adding an agent = one channel + one permission overwrite + one env var.
  No code changes; `bell_from_env()` discovers `DISCORD_CHANNEL_*` on its own
  — or just run `claude --agent setup` again: it adopts what exists and adds
  only what's missing.
