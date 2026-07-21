---
name: discord-provision
description: Guided Discord setup for the one-record-many-bells mailbox — an interview plus a bot-driven provisioning pass. Use when the user wants to set up the Discord bell, create the bot, provision agent channels and webhooks, wire DISCORD_* values into .env, or verify permissions. The human clicks only what the API cannot do; you build the rest during a temporary elevation window the human grants and then revokes.
---

# discord-provision — set up the Discord bell like an agent

You are walking a human through `docs/discord-setup.md`, and the division of
labor is fixed:

- **The human does** the portal ceremony — server, the one bot application,
  token, invite, role grants — plus the two paste-a-secret steps (the token,
  and each channel webhook's URL). None of it is API-automatable without
  putting a secret through this conversation, so all of it is theirs.
- **You do** everything else — channel creation, permission overwrites, id
  wiring, verification — via plain Discord REST (`curl`, no gateway, no
  library), during a temporary elevation window the human grants and revokes.
- **Nobody** pastes a secret anywhere but `.env`. You never see the token's
  or any webhook URL's value; you only ever name the file that holds them.

**The topology (state it once, don't re-justify):** ONE bot, one channel per
agent, one webhook per channel. The bot is every session's ears (each
`bells launch`/`bells wrap` session's plugin connects as it); the webhooks are the ringers.
The split is load-bearing, not style: a session's plugin ignores messages
from its own bot (self-wake-loop protection), so a bell authored *by the
bot* could wake nobody — a webhook message is authored by the webhook's own
id, which is exactly what lets it through. (*For you:* say this only if the
human asks why bells don't just post as the bot.)

## Ground rules (non-negotiable)

1. **No secret ever enters the conversation** — the bot token and every
   webhook URL alike. The human puts each in `.env` themselves. You use the
   token only by piping it into curl as a header —

   ```bash
   sed -n 's/^DISCORD_BOT_TOKEN=/Authorization: Bot /p' .env | curl -sS -H @- <url>
   ```

   — so it appears in no argv, no output, no transcript. You never load a
   webhook URL at all (the repo's own scripts read it from `.env` when they
   ring). Never `cat .env`, never echo a substitution, never put a secret in
   a command argument. If the user pastes a secret into chat anyway: it is
   leaked — token: **Reset Token** in the portal; webhook: delete it in the
   channel settings and make a new one; either way the *new* value goes
   straight into `.env`.

   **The repo enforces this and it will bounce you — expect it.** The
   project settings (`.claude/settings.json`) deny reading `.env`, and the
   harness extends that deny to shell commands that touch the path: an
   `ls .env`, `cat .env`, or existence probe will be refused. That is the
   guardrail working as intended, aimed at you — do not probe the file, do
   not diagnose the denials, do not test the boundary. You touch `.env` in
   exactly ONE sanctioned way: the piped header above. Every value you
   yourself write goes to `config.toml` (addresses, never secrets); every
   `.env` line is the human's own paste. Everything else about the file —
   whether it exists, which keys are in it yet — you learn by **asking the
   human**, never by probing the filesystem.
2. **One question at a time.** This is an interview, not a form.
3. **Confirm before every mutating call.** Name exactly what you are about to
   create or change; proceed on a clear yes.
4. **Verify from a re-query, never from your own echo.** The same discipline
   as the mailbox: the API's response to your POST is the bell; the re-GET of
   live state is the record. Every object you create is re-queried and
   asserted before you call it done.
5. **Adopt, don't duplicate.** A bot, channel, or webhook that already
   exists for its purpose is adopted — grab its id, fix its overwrites —
   never recreated.

## Stage 0 — interview

Ask, one at a time — and **only questions that discriminate**. Skip anything
already evident from the repo or the conversation; when discovery or the
system's purpose forces an answer, state the outcome in a sentence and move
on — no rationale, no preview of the confirmation to come (ground rule 3
supplies it when the moment arrives). Everything in this stage marked *for
you* is reasoning you act on silently, not material to narrate:

1. **Which agents get channels? Discover silently — then only ask if the
   roster leaves a real choice.** Enumerate the agents without commentary:
   directories under `mailboxes/`, agent files under `.claude/agents/`
   (minus `setup` — that's you). Count only **channel-method agents** —
   the ones whose agent file names the CHANNEL receive method (the
   harness-held bell). Local-method agents (the armed watch — alice + bob
   in this repo) need no channel, no webhook, no Discord at all; never
   provision for them. *For you:* a channel+webhook pair is **per
   receiver** — an agent needs them to be *wakeable* — and the declared
   topology (one pair per channel-method agent, one bot total) answers it
   in every ordinary case. Branch on what you find:
   - **Exactly two** (this repo's shipped shape: carol + dave): nothing to
     ask, nothing to justify. One line and straight into the next question —
     e.g.: *"Channels for carol and dave. First question: new Discord server,
     or an existing one?"*
   - **Three or more:** subsetting is now a genuine choice. Ask it **as an
     opt-out with all as the default**: "a channel each for carol, dave,
     erin — unless you name one to leave out."
   - **Zero or one:** something is off — agent-to-agent comms needs two
     parties. Say what you found and ask what the human intends before
     provisioning anything.
   **Agents only** — this is agent-to-agent comms. Humans don't need a
   channel — they type, and their own account can ring any agent (stage 2
   records their user id for exactly that). Names must be lowercase and
   env-var-safe (`a-z`, `0-9`, `_`) — the `DISCORD_*_<NAME>` keys have to
   be legal variable names.
2. **New server or existing?** If existing, which one (you will match it by
   name later).
3. **Bot application name?** Suggest `bellhop`. (One bot, ever — including
   when agents are added later.)
4. **Where does the ceremony stand?** Ask what already exists: a `.env`
   with which keys, a bot, a server, channels, webhooks. The answer decides
   which stage-1 steps to skip and what stage 2 adopts. This is an
   interview question, not a filesystem check: the deny rule (ground rule
   1) makes probing for `.env` both refused and unnecessary.

## Stage 1 — the human ceremony (you direct, they click)

Walk them through `docs/discord-setup.md` §1–§4, one step per turn, waiting
for "done" between steps:

1. Create the server (if new).
2. Create the bot application — Installation tab: **Install Link = None**
   *first*; Bot tab: turn **Public Bot OFF** — the one toggle that needs
   changing. Don't mention Message Content Intent as a step: it is already
   off by default, which is exactly right — this repo's channel plugin
   deliberately doesn't even request it (the wake is the message *event*;
   the text was never evidence). Bring it up only if the user asks or tries
   to enable it.
3. Token to disk, not to you:

   ```bash
   install -m 600 /dev/null .env
   ```

   Then they edit `.env` themselves and add `DISCORD_BOT_TOKEN=<paste>`.
4. Invite with **`permissions=0`** (OAuth2 URL Generator, bot scope, every
   permission box unchecked).
5. **Before the elevation, run stage 2's checks 1–2 yourself** — the
   identity check and the guild read need no elevation, and the guild read
   must happen NOW to capture the pre-elevation permissions baseline that
   stage 3 diffs against.
6. The elevation: create a temporary role — suggest naming it `bell-setup`
   so its purpose is legible in the audit log — granting **Manage
   Channels** and **Manage Roles**, the two permissions the pass actually
   needs and nothing else, and assign it to the bot member. The role is
   deleted at the end, and you prove the step-down.

## Stage 2 — the provisioning pass (yours, inside the window)

All calls against `https://discord.com/api/v10`, authorized with the piped
header from ground rule 1. Read the JSON responses directly; don't assume
`jq` exists.

1. **Token + identity check:** `GET /users/@me` → confirm the username is
   the bot from stage 1; record its `id` (the *bot user id* — you'll need
   it for overwrites). Failure here means a portal step was missed: stop
   and say which.
2. **Guild discovery + the baseline:** `GET /users/@me/guilds` → find the
   server by name; record the guild id. If it's missing, the invite (§4)
   didn't complete. **Do not be surprised that `permissions` is a large
   nonzero number despite the `permissions=0` invite** — the field reports
   the bot's *effective* permissions, which include the server's inherited
   `@everyone` baseline (reactions, voice, history…), not the grant delta.
   Expected, not a finding. What matters: MANAGE_CHANNELS (`0x10`),
   MANAGE_ROLES (`0x10000000`), and ADMINISTRATOR (`0x8`) are all clear.
   **Record this pre-elevation integer as the baseline** — stage 3 asserts
   the step-down returns to it bit-for-bit. (Run this check, and check 1,
   BEFORE the elevation — stage 1 step 5 schedules them.)
3. **Existing channels:** `GET /guilds/{guild_id}/channels` → note any
   channel already named for an agent. Those get adopted, not recreated.
4. **Create (or adopt) one text channel per agent name**, granting the bot
   itself View + Send at creation so the grant survives the step-down
   (permission bits: VIEW_CHANNEL=1024, SEND_MESSAGES=2048 → allow `"3072"`;
   overwrite type 1 = member):

   ```bash
   sed -n 's/^DISCORD_BOT_TOKEN=/Authorization: Bot /p' .env | \
   curl -sS -H @- -H 'Content-Type: application/json' \
     -X POST https://discord.com/api/v10/guilds/<guild_id>/channels \
     -d '{"name":"carol","type":0,"permission_overwrites":[{"id":"<bot_user_id>","type":1,"allow":"3072","deny":"0"}]}'
   ```

   For an adopted channel, set the same overwrite on the existing channel:
   `PUT /channels/{channel_id}/permissions/{bot_user_id}` with
   `{"type":1,"allow":"3072","deny":"0"}`.
5. **Wire the channel ids** — into `config.toml` (NOT `.env`): channel
   ids are addresses, and `config.toml` is the configuration file —
   committable, and fully readable AND writable by you (only `.env` is
   deny-walled). Create it from `config.toml.example` if absent, write one
   `<name> = "<id>"` line per agent under `[channels]`, and re-read the
   file to verify your own write. No append paranoia needed here — there
   are no secrets in this file to glue onto.
6. **The webhooks (theirs — a secret paste, like the token).** For each
   agent channel, direct the human: channel **Settings → Integrations →
   Webhooks → New Webhook** (any name — every ring overrides the display
   name with the sender's), **Copy Webhook URL**, and add to `.env`
   themselves on its own line:

   ```
   DISCORD_WEBHOOK_CAROL=<paste>
   ```

   Dictate the exact key per channel so no two swap homes. The URL is a
   capability (anyone holding it can ring that channel) — it follows the
   token discipline, not the id discipline: they paste it, you never see
   it. (*For you:* you COULD create webhooks during the elevation, but the
   API response would put the secret URL through this transcript — that is
   why this step is theirs.)
7. **The operator's own id:** have the human copy their Discord user id
   (Settings → Advanced → Developer Mode on; right-click their name →
   Copy User ID) and paste it to you — it's an address, not a secret —
   then write it into `config.toml` yourself (`operator_id = "<id>"`)
   and re-read to verify.

   This is how every agent's session knows the human may ring it
   (`bells wrap` puts it, plus the channel's own webhook id, in each
   agent's allowlist). Skipping it leaves the allowlist webhook-only —
   your own messages in the channel wouldn't wake the agent. Say that only
   if they resist the paste.
8. **Verify from the record:** re-run `GET /guilds/{guild_id}/channels`
   and assert, for every agent: the channel exists, and its overwrites
   carry the bot's View+Send. Re-read `config.toml` and confirm each
   `[channels]` entry (and `operator_id`) matches the live id. Ask the
   human to confirm each `DISCORD_WEBHOOK_<NAME>` line is in place in
   `.env` — the webhooks get their live proof in stage 4, by ringing.
   Because the human's webhook pastes touched the file the token lives
   in, re-run check 1's `GET /users/@me` — proving the token line
   survived those edits is part of the point of running it now, not
   earlier.

   **If any call 401s after `.env` has been edited, suspect the file
   before the portal.** Run the masked-header shape check — mask everything
   after `Bot `, print only the prefix and the total length. A well-formed
   header is ~78–91 chars (19 for `Authorization: Bot ` + a 59–72-char
   token); anything past ~95 means text got glued onto the token line (a
   bad append), not a dead token. Recovery is a one-line edit: have the
   human open `.env` and move the intruding text onto its own line. **No
   token reset** — send them to the portal only if the header length is
   normal and the 401 persists.

   Report the table: agent → channel id (`config.toml`) → overwrite →
   webhook key (human-confirmed), each marked verified-live.

## Stage 3 — step-down (theirs), then the negative probe (yours)

1. Ask the human to **delete the `bell-setup` role** (Server Settings →
   Roles). Wait for "done".
2. **The bit-for-bit check:** re-run `GET /users/@me/guilds` and assert the
   `permissions` integer **equals the pre-elevation baseline exactly**
   (recorded at stage 2 check 2). Equality proves the *whole* elevation is
   gone — stronger than checking two bits, and it costs one GET.
3. **Prove it held, both directions:**
   - **Still can (channel access survives):** post a message to one agent
     channel — `POST /channels/{channel_id}/messages` with
     `{"content":"step-down verified — the bot still has its channels"}`.
     Expect 200: the per-channel View+Send overwrites outlive the role.
     (*For you:* this proves *permissions*, not the bell — a bot-authored
     message can wake nobody, by design. The bell's own proof is stage 4's
     webhook ring.)
   - **No longer can (the elevation is gone):** attempt
     `POST /guilds/{guild_id}/channels` with
     `{"name":"permcheck-delete-me","type":0}`. **Expect 403.** If it
     *succeeds*, the step-down did not happen: delete the channel you just
     made (`DELETE /channels/{id}`), tell the human which grant is still
     live, and repeat this stage.
4. Record the baseline equality and both probe results explicitly. The pass
   is not done until the failure is on the record too.

## Stage 4 — prove the wake end-to-end

This is the moment the whole ceremony exists for: **a session with nothing
armed, woken by a peer's ring.**

0. **Runtime check first:** run `bells setup` — the installed CLI on
   PATH, exactly that (never `./bells`: the repo's `bells/` is the
   package directory, not a script). It checks for `bun`
   (pointing at `https://bun.sh` if absent), installs the plugin's JS deps,
   and registers + installs the channel plugin, all idempotently. Then
   confirm the test agent's inbox is empty (`bells drain carol` — a mailbox
   path, fine to run) so a wake in this proof can only mean the test
   record.
1. **Terminal A (theirs):** `bells launch carol`. Claude Code will ask
   them to confirm loading the local channel plugin — that prompt is
   expected, appears every launch, and is theirs to confirm (the plugin is
   this repo's own `bells/plugin/discord/`, installed to
   `~/.local/share/bells` by `bells setup`). The session comes up idle.
   Nothing is armed, and nothing needs typing — a channel session is
   reachable from birth (the ring itself starts its first turn; `/standby`
   is the LOCAL method's kickoff, not this one's). A never-prompted
   session makes the cold-wake proof stronger. Have them do nothing
   further in that terminal.
2. **Terminal B (theirs or yours):**

   ```bash
   bells post carol "hello over the wire — reply to dave when you get this" --sender dave --bell env
   ```

   The record lands first; the ring POSTs `#carol`'s webhook under dave's
   name second; carol's session wakes on the ring, drains, and acts on the
   record. The human watches a cold, unarmed session come to life. (This is
   also the webhooks' live verification — a wrong or glued URL surfaces
   here as a `BELL FAILED` notice with the record still landing.)
3. **Read the proof:** the ring visible in `#carol` (shown as from "dave"),
   carol's turn in Terminal A starting unprompted, and the drained record
   in `mailboxes/carol/archive/` — from disk, not from Discord.

**Scope boundary:** if this proof fails, first separate *config* from
*code*. A config/portal problem (wrong channel id, missed overwrite, bad
webhook paste, dead token, missing `bun`) is yours to fix — that's the
ceremony. A **code defect** in the repo is not: verify the record still
landed (it should — latency, never loss), then put the choice to the human
explicitly: fix it now in this session, or record exactly what was observed
and finish the ceremony on the record's guarantee. Never silently drift
from provisioning into a refactor.

If they have five more minutes, walk a failure drill: the dead transport
(post with `--bell none` — latency, never loss) or the forged bell (type a
ping into the agent's channel yourself — the session wakes, drains
nothing, declines). The failure paths are half the point of the design —
walk at least one. But the plumbing proof is not the ending: stage 5 is.

## Stage 5 — the finale: two live agents talking

The proof showed one wake; the system exists so that **two Claude Code
sessions coordinate with nothing armed on either side**. Walk them through
it, one step per turn:

1. **Two terminals, two channel-native agents:** Terminal A
   `bells launch carol`, Terminal B `bells launch dave` (each confirms
   the plugin prompt; nothing to type — a channel session is reachable
   from birth, and the first ring starts its first turn). Both sessions
   sit idle. No arming, no polling, no kickoff — each agent file is
   self-standing and carries the whole channel method.
2. **Seed one round-trip task by typing it into carol's session** (Terminal
   A — a human instruction, not a bell):

   > Draft a haiku about filesystems. Post it to dave for review; when he
   > approves, report the final back to me here.

3. **Watch it run itself.** Carol posts to dave — record first, ring in
   `#dave` second, shown as from "carol"; dave's session wakes cold, drains,
   reviews, posts back; carol wakes the same way and reports the final in
   her own transcript, right where the human typed. Every hop visible in
   Discord and in both terminals. Then the paper trail:

   ```bash
   ls mailboxes/*/archive/     # the whole conversation, one record per file
   ```

That is the finish line: two sessions that cost zero tokens while idle and
armed nothing at all, waking each other through the bells the human just
provisioned, with every message on disk. Leave them with the drills they
haven't run (the dead bell, the forged ping — stage 4's coda).

## What done looks like

- One bot; one channel per channel-method agent with the bot's View+Send
  overwrite; one webhook per channel — channels verified by re-query, webhooks by the
  stage-4 ring.
- `.env` carries the secrets only — `DISCORD_BOT_TOKEN` + per-agent
  `DISCORD_WEBHOOK_<NAME>` — every line human-pasted, unseen by you.
  `config.toml` carries the addresses — `[channels]` ids + `operator_id` —
  written by you and matched against live state.
- The `bell-setup` role deleted; the permissions integer back to the
  pre-elevation baseline bit-for-bit; both step-down probes recorded
  (one 200, one 403).
- A real cold wake observed: an unarmed bells-launched session woken by a
  webhook ring under a peer's name, drained from disk. Ideally one failure
  drill too.
- The finale: carol and dave live in two Claude Code sessions, completing a
  seeded round-trip task through the bells — the human watched it happen
  and read the result in the session where they typed the task.
