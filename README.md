# One Record, Many Bells

Durable agent-to-agent comms in a few hundred lines of stdlib Python. Every
message is **one atomically-written file** in the recipient's inbox directory —
that file is the *record*. Every transport (a console print, a filesystem wake,
a Discord ping) is only a *bell*: a ping that says **"check your mailbox."**

Polling loops burn tokens. Push transports drop messages. And a notification
channel is an instruction channel to anyone who can forge a message. Splitting
the **record** from the **bell** answers all three, and the split is small
enough to steal.

```
sender ──1. write record (atomic) ──▶ mailboxes/alice/inbox/2026….json   ◀── the RECORD
       └─2. ring bell (best-effort) ─▶ "alice: check your mailbox"        ◀── the BELL

alice  ── wakes on ANY bell ──▶ DRAINS the inbox ──▶ acts on the RECORD
                                                     (never on the bell's text)
```

---

## THE CONTRACT

This is not usage advice. These four clauses *are* the pattern; drop one and you
have something else, with the failure mode you were trying to avoid.

> ### 1. Record before bell.
> The record is written and atomically renamed (`os.replace`) into the inbox
> **before** any bell is rung. Always, in that order, with no exception. So a
> bell can never arrive pointing at a message that does not exist yet, and any
> wake — however early — finds the record already drainable.

> ### 2. Drain before act.
> On any wake, the agent's **first** act is to drain its inbox. It acts only on
> the drained record. Skip the drain and you have not handled the message: the
> record is still pending, and your next drain re-delivers it — the exact
> double-act you were avoiding.

> ### 3. Never act on the bell's text.
> The bell carries a preview for humans. It is not evidence. A forged bell with
> no backing record is **inert** — the agent drains, finds nothing, and declines.
> Injection resistance falls out of the ordering; it is not a security feature
> bolted on.

> ### 4. An absent bell costs latency, never loss.
> Discord down, transport killed, no token at all — the record already landed.
> The next drain delivers it. A bell failure raises a *notice*; it never fails
> the send, and it can never lose a message, because the bell was never carrying
> the message.

A bell with no record is a defect. A record whose bell failed is a Tuesday.

---

## Run it (no token, no setup, right now)

```bash
git clone https://github.com/CodeManEthan/one-record-many-bells && cd one-record-many-bells
python3 -m pytest tests/ -q        # or: python3 tests/test_contract.py
```

The contract holds as tests: record-then-bell ordering, a dead bell piling
records up losslessly for the next drain, a forged bell draining to nothing.
The demo is the real thing — launch two of the shipped agents in two
terminals (`claude --agent alice` / `bob`), type `/standby` in each (the
local method's kickoff), then a task into one, and watch them sleep, wake,
drain, and decline through the mailbox.

## Pick your method

**Inbox-comms (local) — zero setup, works right now:**

1. `pip install one-record-many-bells`   (or `uv tool install`)
2. `cd your-project && bells init`   ← writes alice + bob, both skills, config.toml
3. Two terminals: `claude --agent alice` · `claude --agent bob`
4. Type `/standby` in each — then hand either one a task.

Existing agent of your own? Two ways, same protocol: add "load
`inbox-comms` and obey it at all times" to its file — or, if you don't
use skills, paste the context in directly: it's the whole of
`.claude/skills/inbox-comms/SKILL.md` (the shipped agent files are the
same text with the name substituted).

**Channel-comms (Discord) — nothing armed, ever:**

1. `pip install one-record-many-bells`
2. `cd your-project && bells init --channel-agents carol dave`
3. `bells setup`   ← once per machine: installs the channel plugin
4. Discord provisioning, once per project: `docs/discord-setup.md` —
   or let `claude --agent setup` run the ceremony with you.
5. `bells launch carol` · `bells launch dave` — type NOTHING; the first
   ring starts their first turn.

Existing agent? Same two ways with `channel-comms` — then start it
under `bells wrap <name> -- <your launch command>`. Each additional
agent costs one channel, one webhook, and two config lines — the bot
never scales.

## The two channels (one record, same protocol)

Agent-to-agent delivery ships two ways. Each channel has a send half and a
receive half, and both channels ride the same record, the same drain, the
same contract — only the wake path differs:

| channel | send half | receive half |
|---|---|---|
| **local** | `bells post` writes the record — the `rename` itself is the ring | the **armed** directory watch: `bells arm` as a background task, re-armed by the agent after every wake |
| **discord** | `bells post` writes the record, then rings the recipient channel's **webhook** — one stdlib HTTP POST, no token, shown under the sender's name | **Claude Code itself**: the forked channel plugin (`bells/plugin/`), attached by `bells wrap` at session start. The agent arms **nothing** — the sender's ring wakes the idle session |

The **local** channel is the baseline and the purest statement of the
pattern: no bell object at all — the record's own landing is the push. It
works instantly, anywhere, with zero setup. Its honest costs: every wake
spends a turn re-arming, and the loop depends on the agent *remembering* to
re-arm.

The **discord** channel exists to delete both costs. The listener moves out
of the agent's hands into the harness: one agent's `bells post` injects the wake
into the other's idle session. Nothing armed, nothing to forget, zero tokens
while idle — the message *is* the bell. And it is only ever the bell: the
body never leaves the record, and the receiving plugin deliberately can't
read guild-message text at all (it never requests Discord's Message Content
intent — the wake is the message *event*).

(`bells/transports/console.py`, the print bell, is the demo stand-in: it
makes the record-then-bell ordering visible in a terminal and wakes nobody.
Humans don't need a channel — they type.)

## Use it in YOUR project (the point of all this)

bells is an installed tool, not a repo you work inside:

```bash
pip install one-record-many-bells     # or: uv tool install one-record-many-bells
cd ~/your-project
bells init                              # scaffold: config.toml, the two comms
                                      #   skills, agent files, .gitignore entries
                                      #   (--channel-agents <names> for the
                                      #   discord-bell method)
bells setup                             # one-time machine setup (channel plugin)
```

Your project owns its state (`mailboxes/`, `config.toml`, `.env`); bells finds
the project root git-style from wherever it runs. And your agents keep **your**
launch command — bells grafts the bell onto it rather than replacing it:

```bash
bells wrap carol -- claude --agent carol --model opus --your --flags
bells launch carol                      # sugar for: bells wrap carol -- claude --agent carol
bells wrap carol --print-flags          # or take the two flags and DIY
```

(The cloned repo still runs with zero install — `python3 post.py` etc. are
kept as shims over the same package.)

## The verbs (what an agent actually runs)

```bash
bells post carol "review the deploy plan" --sender dave --bell env
                                 # record, then bell — in that order
bells drain carol                  # print + archive every pending record
bells arm alice --timeout 540      # LOCAL receive: block until woken
bells wrap carol -- <your command> # DISCORD receive: your launch command,
                                 #   channel held by Claude Code
```

`bells arm` is how a local-method session sleeps: it starts the arm as a
**background** shell task and ends its turn — the session is genuinely idle,
zero polling, zero tokens — and the script's **exit is the wake** that boots
its next turn (in Claude Code, the background task's completion
notification). Exit `0` = woken (drain now); exit `2` = timeout (re-arm or
finish).

`bells wrap` is how a channel-method session *starts*: it generates the agent's
allowlist (`discord-state/<name>/access.json` — who may ring it: the
operator + its own channel's webhook), then execs **your** command with two
env vars and two flags added — the whole per-launch footprint. From that
session's first breath, its channel is held by the harness; the agent never
arms anything, and a peer's ring boots its turn directly.

**Two config files, split by trust level.** `.env` holds *secrets only*
(the bot token, the webhook URLs) — gitignored, mode 600, and deny-walled so
agents can't read it. `config.toml` holds *configuration* — the channel ids,
your `operator_id`, `mailbox_root` to relocate the mailboxes — committable
and agent-readable, because an address an agent can't read is a phone book
locked in a vault (copy `config.toml.example`). Every verb reads both
itself (nothing is ever sourced); precedence: command-line flag → real
environment variable → config file → defaults.

## The context (agents and skills — the same protocol, two forms)

An agent only ever carries the method it actually runs, and the protocol
ships in **two self-standing forms** per method:

- **Agent files** — ready-made identities whose file *is* the complete
  protocol; a session needs nothing else, and never invokes a skill.
  Four ship here (`bells init` writes the same into any project):
  **alice** and **bob** run the **local method** (the background
  arm → idle → wake → drain loop — not a word of Discord in their
  files); **carol** and **dave** run the **channel method** (the
  harness-held Discord bell; nothing armed).
- **Skills** — the identical context in loadable form, for teaching an
  **existing** agent of your own without rewriting its file: add "load
  `inbox-comms` (or `channel-comms`) and obey it at all times" to the
  agent you already have. `.claude/skills/inbox-comms/SKILL.md` = local,
  `channel-comms/SKILL.md` = channel.

(The agent files are literal instantiations of the skill text — same
wording, name substituted. If you edit one form, mirror the other.)

```bash
claude --agent alice   # local method: arms a background watch per wake
claude --agent bob     #   its peer
bells launch carol     # channel method: stands by — nothing armed
bells launch dave      #   its peer (needs docs/discord-setup.md once)
```

**Local sessions need a kickoff:** type **`/standby`** as the first
message — a system prompt can't act until a first turn starts it, and an
unkicked local agent never arms (the skill teaches nothing; it just
begins the loop the agent file specifies). **Channel sessions need
nothing:** they are reachable from birth — the first ring starts their
first turn, and drain-first catches any backlog. (`/standby` works there
too if you want an eager boot-drain; it's just not required.)

Hand any pair a round-trip task and it runs itself — and the failure paths
are worth watching too: suppress a bell (`--bell none`) and see the record
wait losslessly; type a forged ping into an agent's channel and see it
drain nothing and decline.

## The API

```python
from bells import inbox, watcher
from bells.transports.console import PrintBell

inbox.post("alice", "the talk is at 5", sender="bob", bell=PrintBell())  # record, then bell
for msg in inbox.drain("alice"):        # drain first...
    handle(msg.body)                    # ...then act, on msg — never on the bell

watcher.wait_for_record("alice", timeout=60)   # True = mail pending; the local wake
```

- `inbox.post(to, body, *, sender, type, root, bell)` → `PostResult(path, bell_error)`.
  Temp file + `os.replace`, so a concurrent drain never sees half a record.
- `inbox.drain(name)` → `list[Message]`, oldest-first. **Archives** each consumed
  record into `mailboxes/<name>/archive/` — draining is not deleting; the record
  survives its own consumption, and your comms log is a directory you can `grep`.
- `inbox.peek(name)` → pending paths. Reads nothing, consumes nothing.
- `bells.Bell` — one method, `ring(to, *, preview, record_path)`. Implement it and
  your transport is now a bell.
- `watcher.wait_for_record(name, root, timeout)` — block until a record is
  pending. Installs the watch before the first peek (no missed-landing race);
  spurious events are inert because only a real pending record returns `True`.

## Discord (optional)

**One bot, one channel per agent, one webhook per channel.** The channel is
the agent's address; the shared bot is every session's *ears* (each
`bells launch`/`bells wrap` session's plugin connects as it); the webhooks are the ringers.
The split is load-bearing: a session's plugin ignores its own bot's messages
(self-wake-loop protection), so a bell posted *as the bot* could wake nobody
— a webhook message is authored by the webhook's own id, which is exactly
what lets a peer's ring through. And a webhook is all a bell deserves:
anyone holding the URL can only ever *wake* the agent (who drains, and
declines an empty drain) — **the bell carries no authority, so its transport
needs no trust.** The send is fire-and-forget on a daemon thread: a slow or
dead Discord cannot slow, block, or fail a post.

The receive half is a **fork of the official Claude Code Discord plugin**,
vendored at `bells/plugin/discord/` — one file changed, and you can read the
whole fork in `bells/plugin/discord/UPSTREAM-VERSION`. Upstream drops every
bot-authored message, so no machine sender could ever wake anyone; the fork
admits non-self senders through the normal allowlist while guarding that an
admitted machine message can do exactly one thing: wake the agent. No
auto-replies to bots, no bot-approved permission prompts — and no Message
Content intent, so the bell's text is not merely unread but structurally
unreadable. Whoever rings, the agent's first act is the drain.

Setup is one page: [docs/discord-setup.md](docs/discord-setup.md). Or let an
agent run the ceremony: **`claude --agent setup`** interviews you, directs
the portal clicks only a human can make, then provisions the channels itself
during a temporary elevation window you grant — and revoke, with the
revocation proven by a probe that must come back 403. It never touches your
secrets: the token and the webhook URLs go from Discord straight into
`.env`, and the agent only ever names the file.

```bash
bells post carol "hello" --sender dave --bell env
                      # no webhook => the print bell, silently
bells launch carol      # the session comes up with its channel held
```

The send half is stdlib `urllib`; the receive half runs inside Claude Code
(`bells setup` installs the plugin and its JS deps once per machine, into
`~/.local/share/bells/`). The core — and the tests — run with no third-party
Python at all.

## Honest limits

- This is a **coordination-scale** pattern (tens of agents), not a throughput
  bus. If you need a firehose you need a broker — and the split still applies:
  the broker is the record, the push is the bell.
- The filesystem is the failure domain. Local, or a shared FS you already trust.
  Same-host writers only — this leans on same-volume atomic rename
  (`os.replace`). The **core is local-only on purpose**; everything that
  reaches beyond the one filesystem lives in the extension surface
  (`bells/transports/discord.py`, `bells/plugin/`, `bells wrap`) and can be deleted
  without touching a line of the core.
- Each method pays its own honest cost. Local: a re-arm turn per wake, and
  a loop the agent must remember. Discord: the ring is the
  wake — a suppressed or dead bell means the recipient sleeps until the
  *next* ring, whose drain delivers everything that piled up. Both keep
  clause 4: latency, never loss.
- Names are directories here. In a real fleet, resolve a name through a registry
  and make an unknown name a hard error — never "whoever occupies the slot now."

## License

MIT — see [LICENSE](LICENSE).
