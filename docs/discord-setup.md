# Discord setup — the operator ceremony, start to finish

**One bot, one text channel per agent, one webhook per channel.** The
channel is the agent's address. The bot is every session's *ears*: each
`bells launch`/`bells wrap` session's plugin connects as it. The webhooks are the ringers:
`post.py` rings a recipient by POSTing its channel's webhook, shown under
the sender's name. The split is load-bearing, not style — a session's
plugin ignores messages from its own bot (self-wake-loop protection), so a
bell posted *as the bot* could wake nobody; a webhook message is authored
by the webhook's own id, which is exactly what lets a peer's ring through.

Remember what you are wiring up: **only a bell.** The message content never
travels through Discord — records stay on disk, and the plugin never even
requests the ability to read guild-message text (no Message Content
intent). A webhook URL is a capability — anyone holding it can ring that
channel — and that is acceptable *by design*: a ring only ever buys a wake,
and a wake with no record behind it is drained empty and declined. Treat
the URL with token hygiene anyway. If every step below fails,
`bell_from_env()` falls back to the print bell and nothing is lost.

## Two ways through this page

- **Assisted (recommended):** run `claude --agent setup` in the repo. The
  agent interviews you, directs the portal clicks only a human can make
  (§1–§4), then — during a temporary elevation window you grant and revoke
  (§5a) — creates the channels, wires the ids into `config.toml`, and verifies
  everything against live state. It never touches your secrets: the token
  and each webhook URL go from Discord straight into `.env`, pasted by
  you; the agent only ever names the file. Setup ends with the elevation
  *provably* revoked, not just clicked away.
- **Manual:** every step by hand — §1–§4, then §5b instead of §5a. About
  ten minutes, once.

Both paths do §1–§4; they are the portal ceremony the Discord API cannot do
for you.

## 1. Create the server (guild)

In Discord: **+ Add a Server → Create My Own**. Name it anything
(e.g. `agent-comms`).

## 2. Create the bot application

In the [developer portal](https://discord.com/developers/applications) —
one application, ever, no matter how many agents:

1. **New Application** — name it for what it is (e.g. `bellhop`).
2. On the **Installation** tab: set **Install Link** to **None**. (This has
   to happen first — the portal won't let you turn Public Bot off while an
   install link exists.)
3. On the **Bot** tab, one toggle: **Public Bot: OFF.** Nobody else should
   be able to invite it. (Message Content Intent is off by default — leave
   it that way, even later: this repo's channel plugin deliberately does
   not request it. The wake is the message *event*; the bell's text is not
   evidence, so the bot does not even request the ability to read it.)

## 3. Get the token onto disk — and nowhere else

On the Bot tab: **Reset Token**, copy it once, and put it straight into an
env file at the repo root:

```bash
install -m 600 /dev/null .env          # Linux / macOS
# then edit .env and add:
#   DISCORD_BOT_TOKEN=<paste>
```

(On Windows just create `.env` in an editor — there is no chmod; the file is
protected by your user profile's ACLs instead.)

There is no sourcing step: bells reads `.env` itself,
on any OS. Rules that repay their cost the first time something leaks:

- `.env` is chmod **600** (where chmod exists) and gitignored (this repo's
  `.gitignore` already covers it).
- No secret value — token or webhook URL — ever appears in chat, argv,
  logs, or reports; only the file's *path* does. Never paste one into a
  command line. (This binds the setup agent too: if you ever paste a secret
  into a Claude conversation, treat it as leaked — token: reset in the
  portal; webhook: delete and recreate in the channel settings — and re-do
  the step.)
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
   verifies the token authenticates as your bot, finds your server, creates
   one text channel per agent, granting the bot View + Send on each *at
   creation* (so the grant outlives the role), writes each channel id into
   `config.toml`'s `[channels]` table (the agent-readable configuration
   file), has you create **one webhook per channel** (a secret — you paste
   each `DISCORD_WEBHOOK_<NAME>=<url>` line into `.env` yourself, exactly
   like the token), records your user id as `operator_id` in `config.toml`
   (so your own messages may wake any agent),
   and then **verifies everything by re-querying live state** rather than
   trusting its own API responses.
4. **Delete the `bell-setup` role.** The agent then proves the step-down,
   both directions: the bot can still post in an agent channel (its
   per-channel overwrites don't depend on the role), and it can **no
   longer** create a channel (the attempt must come back 403; if it
   doesn't, the agent deletes what it made and tells you which grant is
   still live).

Elevation granted, used, revoked, and *verified* revoked — the whole window
is a few minutes, and the failure probe is on the record when it closes.

## 5b. Manual path — channels, overwrites, webhooks, ids

For each channel-method agent (`carol`, `dave`, ...):

1. Create a text channel named for the agent: `#carol`.
2. Channel → **Edit Channel → Permissions → Add members or roles** → the
   bot: allow **View Channel** and **Send Messages**. That is all it needs
   (the *listening* is those two; the *ringing* is the webhook's).
3. Channel → **Settings → Integrations → Webhooks → New Webhook** (any
   name — every ring overrides the display name with the sender's) →
   **Copy Webhook URL** → into `.env` as `DISCORD_WEBHOOK_<NAME>`.

Then the two ids (**User Settings → Advanced → Developer Mode ON**):

- Right-click each channel → **Copy Channel ID** → `[channels] <name>` in `config.toml`.
- Right-click yourself → **Copy User ID** → `operator_id` in `config.toml`.

Two files, split by trust level:

```bash
# .env — SECRETS. Gitignored, mode 600, deny-walled. Human-pasted only.
DISCORD_BOT_TOKEN=...           # §3
DISCORD_WEBHOOK_CAROL=https://… # capability URLs — anyone holding one can ring
DISCORD_WEBHOOK_DAVE=https://…
```

```toml
# config.toml — CONFIGURATION. Committable, agent-readable (copy
# config.toml.example). Addresses and settings, never secrets.
operator_id = "345..."
#mailbox_root = "mailboxes"     # optional relocation

[channels]
carol = "123..."
dave = "234..."
```

(Env vars `DISCORD_CHANNEL_<NAME>` / `DISCORD_OPERATOR_ID` / `MAILBOX_ROOT`
override `config.toml` — useful for one-off runs and CI.)

These feed each session's allowlist: at launch, `bells wrap` writes
`discord-state/<name>/access.json` admitting exactly you and that channel's
own webhook as ringers, with DMs disabled outright (the bot is shared — the
channel is the only door). Leave `DISCORD_OPERATOR_ID` out and your own
messages won't wake anyone; leave a webhook out and that agent simply can't
be rung (the print bell takes over — records unaffected).

## 6. One runtime, then prove the wake

The channel plugin runs on [bun](https://bun.sh). One command does the
whole machine-level setup (plugin deps, marketplace registration, install):

```bash
bells setup
```

Then the proof — **a session with nothing armed, woken by a peer's ring**:

```bash
# terminal 1 — carol's session comes up with its channel held by Claude Code
bells launch carol        # confirm the plugin prompt; then touch nothing

# terminal 2 — ring her AS DAVE
bells post carol "hello over the wire" --sender dave --bell env
```

(No `source .env` needed — the scripts read it themselves.)

You should see the record land, the ping appear in `#carol` under the name
**dave**, and terminal 1's idle session **start a turn by itself**: drain,
then action — from disk, not from Discord.

## 7. Prove the failure paths (the point of the whole design)

- **Dead transport:** post with `--bell none` (or pull the network). No
  ring, so no wake — and no loss: the record waits on disk, and the *next*
  successful ring's drain delivers both messages, oldest first. Latency,
  never loss.
- **Forged bell:** type `check your mailbox!!` into `#carol` yourself, as a
  human. The session wakes — the bell did its one honest job — drains,
  comes back empty, and the agent declines. A notification channel is an
  instruction channel to anyone who can post in it — **unless** acting on
  notifications is banned, which is exactly what the drain discipline does.

## Scaling notes

- Adding an agent = one channel + one webhook + three env lines. **No new
  bot, no portal application** — or just run `claude --agent setup` again:
  it adopts what exists and adds only what's missing.
- One gateway connection per live session (all as the one bot) — fine at
  coordination scale. Don't run two live sessions as the same agent.
- A repo previously set up per-agent-bot style (`DISCORD_BOT_TOKEN_<NAME>`
  keys): keep any one bot as THE bot (rename its key to
  `DISCORD_BOT_TOKEN`), add webhooks per §5b step 3, and retire the other
  applications in the portal.
