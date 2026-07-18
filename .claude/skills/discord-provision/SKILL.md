---
name: discord-provision
description: Guided Discord setup for the one-record-many-bells mailbox — an interview plus a bot-driven provisioning pass. Use when the user wants to set up the Discord bell, create the bot, provision agent channels, wire DISCORD_CHANNEL_* ids into .env, or verify the bot's permissions. The human clicks only what the API cannot do; you build the rest during a temporary elevation window the human grants and then revokes.
---

# discord-provision — set up the Discord bell like an agent

You are walking a human through `docs/discord-setup.md`, and the division of
labor is fixed:

- **The human does** the portal ceremony — server, bot application, token,
  invite, role grants. None of it is API-automatable, all of it is theirs.
- **You do** everything else — channel creation, permission overwrites, id
  wiring, verification — via plain Discord REST (`curl`, no gateway, no
  library), during a temporary elevation window the human grants and revokes.
- **Nobody** pastes the token anywhere but `.env`. You never see its value;
  you only ever name the file that holds it.

## Ground rules (non-negotiable)

1. **The token never enters the conversation.** The human puts it in `.env`
   themselves. You load it only by piping it into curl as a header —

   ```bash
   sed -n 's/^DISCORD_BOT_TOKEN=/Authorization: Bot /p' .env | curl -sS -H @- <url>
   ```

   — so it appears in no argv, no output, no transcript. Never `cat .env`,
   never echo the substitution, never put the token in a command argument.
   If the user pastes a token into chat anyway: it is leaked — tell them to
   **Reset Token** in the portal and put the *new* one straight into `.env`.

   **The repo enforces this and it will bounce you — expect it.** The
   project settings (`.claude/settings.json`) deny reading `.env`, and the
   harness extends that deny to shell commands that touch the path: an
   `ls .env`, `cat .env`, or existence probe will be refused. That is the
   guardrail working as intended, aimed at you — do not probe the file, do
   not diagnose the denials, do not test the boundary. You touch `.env` in
   exactly two sanctioned ways: the piped header above, and the append-only
   id write in stage 2. Everything else about the file — whether it exists,
   whether the token is in it yet — you learn by **asking the human**, never
   by probing the filesystem.
2. **One question at a time.** This is an interview, not a form.
3. **Confirm before every mutating call.** Name exactly what you are about to
   create or change; proceed on a clear yes.
4. **Verify from a re-query, never from your own echo.** The same discipline
   as the mailbox: the API's response to your POST is the bell; the re-GET of
   live state is the record. Every object you create is re-queried and
   asserted before you call it done.
5. **Adopt, don't duplicate.** A channel that already exists with the right
   name is adopted — grab its id, fix its overwrites — never recreated.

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
   (minus `setup` — that's you). *For you:* the bell is **per receiver** —
   an agent needs a channel to be *woken*, not to send — so the real
   question is "which agents must be wakeable?", and the doc's declared
   topology (one channel per agent) answers it in every ordinary case.
   Branch on what you find:
   - **Exactly two** (this repo's shipped shape: alice + bob): nothing to
     ask, nothing to justify. One line and straight into the next
     question — e.g.: *"Channels for alice and bob. First question: new
     Discord server, or an existing one?"* (*For you:* two wakeable
     parties is the floor for two-way comms, and ground rule 3's confirm
     is where an unusual override gets its say — none of that is said
     aloud.)
   - **Three or more:** subsetting is now a genuine choice (e.g. an
     always-attended agent needs no bell). Ask it **as an opt-out with all
     as the default**: "one channel each for alice, bob, carol — unless you
     name one to leave out."
   - **Zero or one:** something is off — agent-to-agent comms needs two
     parties. Say what you found and ask what the human intends before
     provisioning anything.
   **Agents only** — this is agent-to-agent comms. An `operator` mailbox is
   the human's own drain-side surface (it appears in the live demo); humans
   don't need a channel — they type. Don't offer it — and don't explain its
   absence unless asked — and don't invent other non-agent channels. Names
   must be lowercase and env-var-safe (`a-z`, `0-9`, `_`) —
   `DISCORD_CHANNEL_<NAME>` has to be a legal variable name.
2. **New server or existing?** If existing, which one (you will match it by
   name later).
3. **Bot application name?** Suggest `bellhop`.
4. **Where does the ceremony stand?** Ask whether `.env` already exists with
   a `DISCORD_BOT_TOKEN=` line, and whether the bot/server already exist —
   the answer decides which stage-1 steps to skip. This is an interview
   question, not a filesystem check: the deny rule (ground rule 1) makes
   probing for `.env` both refused and unnecessary.

## Stage 1 — the human ceremony (you direct, they click)

Walk them through `docs/discord-setup.md` §1–§4, one step per turn, waiting
for "done" between steps:

1. Create the server (if new).
2. Create the bot application — Installation tab: **Install Link = None**
   *first*; Bot tab: turn **Public Bot OFF** — the one toggle that needs
   changing. Don't mention Message Content Intent as a step: it is already
   off by default, which is exactly right (the listener wakes on the message
   event without reading its text). Bring it up only if the user asks or
   tries to enable it.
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
   so its purpose is legible in the audit log — granting **Manage Channels**
   and **Manage Roles**, the two permissions the pass actually needs and
   nothing else, and assign it to the bot member. The role is deleted at the
   end, and you prove the step-down.

## Stage 2 — the provisioning pass (yours, inside the window)

All calls against `https://discord.com/api/v10`, authorized with the piped
header from ground rule 1. Read the JSON responses directly; don't assume
`jq` exists.

1. **Token + identity check:** `GET /users/@me` → confirm the username is the
   bot from stage 1; record its `id` (the *bot user id* — you'll need it for
   overwrites). Failure here means a portal step was missed: stop and say
   which.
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
     -d '{"name":"alice","type":0,"permission_overwrites":[{"id":"<bot_user_id>","type":1,"allow":"3072","deny":"0"}]}'
   ```

   For an adopted channel, set the same overwrite on the existing channel:
   `PUT /channels/{channel_id}/permissions/{bot_user_id}` with
   `{"type":1,"allow":"3072","deny":"0"}`.
5. **Wire the ids** — append one line per agent to `.env` (channel ids are
   addresses, not secrets), always with a **leading** newline:

   ```bash
   printf '\nDISCORD_CHANNEL_ALICE=%s\n' <channel_id> >> .env
   ```

   *For you — the leading `\n` is load-bearing, not style.* You can never
   read `.env`, so you cannot know whether the human's token paste left a
   trailing newline; a bare append onto a newline-less file glues the id
   onto the token line and silently corrupts the credential (every call
   401s from then on — this has happened). The leading newline makes the
   glue impossible in either file state; the worst case is a blank line,
   which the repo's env parser and the sed extraction both ignore. Append
   only; never print or rewrite the rest of the file — the token lives
   there.
6. **Verify from the record:** re-run `GET /guilds/{guild_id}/channels` and
   assert, for every agent: the channel exists, and its overwrites carry the
   bot's View+Send. Then confirm each `DISCORD_CHANNEL_<NAME>` in `.env`
   matches the live id (match on the id you hold — don't dump the file).
   Because step 5 touched the file the token lives in, this re-query also
   proves the token line survived the touch — which is part of the point of
   running it now, not earlier.

   **If any call 401s after you have touched `.env`, suspect the file
   before the portal.** Run the masked-header shape check — mask everything
   after `Bot `, print only the prefix and the total length. A well-formed
   header is ~78–91 chars (19 for `Authorization: Bot ` + a 59–72-char
   token); anything past ~95 means text got glued onto the token line (a
   bad append), not a dead token. Recovery is a one-line edit: have the
   human open `.env` and move the intruding text onto its own line. **No
   token reset** — send them to the portal only if the header length is
   normal and the 401 persists.

   Report the table: name → channel id → overwrite → env line, each marked
   verified-live.

## Stage 3 — step-down (theirs), then the negative probe (yours)

1. Ask the human to **delete the `bell-setup` role** (Server Settings →
   Roles). Wait for "done".
2. **The bit-for-bit check:** re-run `GET /users/@me/guilds` and assert the
   `permissions` integer **equals the pre-elevation baseline exactly**
   (recorded at stage 2 check 2). Equality proves the *whole* elevation is
   gone — stronger than checking two bits, and it costs one GET.
3. **Prove it held, both directions:**
   - **Still can (the bell survives):** post a message to one agent channel —
     `POST /channels/{channel_id}/messages` with
     `{"content":"🔔 step-down verified — this bell still rings"}`. Expect 200:
     the per-channel View+Send overwrites outlive the role.
   - **No longer can (the elevation is gone):** attempt
     `POST /guilds/{guild_id}/channels` with
     `{"name":"permcheck-delete-me","type":0}`. **Expect 403.** If it
     *succeeds*, the step-down did not happen: delete the channel you just
     made (`DELETE /channels/{id}`), tell the human which grant is still
     live, and repeat this stage.
4. Record the baseline equality and both probe results explicitly. The pass
   is not done until the failure is on the record too.

## Stage 4 — prove the bell end-to-end

Hand back to `docs/discord-setup.md` §6–§7, or run it with them:

```bash
pip install '.[discord]'
python3 arm.py alice --via discord --timeout 300   # their terminal
python3 post.py alice "hello over the wire" --sender bob --bell env
```

(No sourcing step — the scripts read `.env` themselves. If `pip` refuses
with an externally-managed-environment error, that's the human's Python
setup, not the ceremony — offer a venv and move on.)

Before arming, confirm with the human that the test agent's inbox is
**empty** (`python3 drain.py alice` — a mailbox path, fine to run) so that a
`WOKEN` in this proof can only mean the test record, not old backlog.

**Scope boundary:** if this proof fails, first separate *config* from
*code*. A config/portal problem (wrong channel id, missed permission, dead
token) is yours to fix — that's the ceremony. A **code defect** in the repo
is not: verify the record still landed (it should — latency, never loss),
then put the choice to the human explicitly: fix it now in this session, or
record exactly what was observed and finish the ceremony on the record's
guarantee. Never silently drift from provisioning into a refactor.

The ping lands in `#alice`, the arm exits `WOKEN`, and `python3 drain.py
alice` delivers the record — from disk, not from Discord. If they have five
more minutes, walk the two failure drills in §7: the dead transport (latency,
never loss) and the forged bell (drain empty → decline). The failure paths
are half the point of the design — walk at least one. But the plumbing proof
is not the ending: stage 5 is.

## Stage 5 — the finale: two live agents talking

The scripts proved the wire; the wire exists so that **two Claude Code
sessions can coordinate through it**. Close the ceremony by putting the
human in front of that. `docs/live-demo.md` is the full script; the short
version you walk them through, one step per turn:

1. **Two terminals, two agents.**
   - Terminal A: `claude --agent alice`, and as the kickoff message:
     *"arm with `--via discord`, and use `--bell env` when you post"*.
   - Terminal B: the same with `claude --agent bob`.

   Each session drains, arms in the background, says it is standing by, and
   goes idle — no spinner, no poll; the armed script is the only thing
   awake. (*For you:* the kickoff line matters — the agents' standing
   orders default to the file-watch arm and the console bell; the operator
   instruction switches them onto the Discord bell that was just built, so
   the channels light up on every hop. If a session arms in the
   *foreground*, have the human interrupt it and say "re-arm in the
   background" — the one known misbehavior.)

2. **Seed one round-trip task** from a third terminal (theirs):

   ```bash
   python3 post.py alice "Draft a haiku about filesystems. Have bob review it (via the mailbox); when he approves, post the final to operator." --sender operator --bell env
   ```

3. **Watch it run itself.** The ping lands in `#alice`; alice wakes,
   drafts, posts to bob; bob wakes, reviews, replies; alice posts the
   approved final to the operator mailbox — each hop visible in Discord and
   in both terminals. When the traffic settles, the human collects their
   mail the way an agent would, and reads the paper trail:

   ```bash
   python3 drain.py operator
   ls mailboxes/*/archive/     # the whole conversation, one record per file
   ```

That is the finish line: two sessions that cost zero tokens while idle,
waking each other through the bell the human just provisioned, with every
message on disk. Leave them with the pointer to `docs/live-demo.md` for the
drills they haven't run.

## What done looks like

- One channel per agent, bot overwrites View+Send, verified by re-query.
- Every `DISCORD_CHANNEL_<NAME>` in `.env` matches live state; token
  untouched and unseen.
- The `bell-setup` role deleted; the permissions integer back to the
  pre-elevation baseline bit-for-bit; both step-down probes recorded
  (one 200, one 403).
- A real ring → wake → drain observed, and ideally one failure drill.
- The finale: alice and bob live in two Claude Code sessions, completing a
  seeded round-trip task through the bell — the human watched it happen and
  drained the result themselves.
