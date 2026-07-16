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
python3 demo/run.py
```

Three acts, ~5 seconds: **the happy path** (record → bell → wake → drain → act
→ reply), **a dead bell** (the ring raises; the records pile up losslessly and
the next drain delivers them all), and **a forged bell** (a ring with no record
behind it drains to nothing and is declined). Then run the contract as tests:

```bash
python3 -m pytest tests/ -q        # or: python3 tests/test_contract.py
```

## The two channels (one record, same protocol)

Agent-to-agent delivery ships two ways. Each channel has a send half and a
receive half, and both channels ride the same record, the same drain, the
same contract — only the wake path differs:

| channel | send half | receive half |
|---|---|---|
| **local** | `post.py` writes the record — the `rename` itself is the ring | the directory watch (`arm.py`, via `watcher.py`) |
| **discord** | `post.py` writes the record, then `bells/discord.py` rings the channel | the channel listener (`arm.py --via discord`) — the watch stays armed as backstop |

The local channel is the purest statement of the pattern: **no bell object at
all** — the record's own landing is the push. And even on the Discord
channel, only the *ping* travels through Discord; the message body never
leaves the record.

(`bells/console.py`, the print bell, is the demo stand-in: it makes the
record-then-bell ordering visible in a terminal and wakes nobody. Humans
don't need a channel — they type.)

## The three verbs (what an agent actually runs)

```bash
python3 post.py alice "review the deploy plan" --sender bob   # record, then bell
python3 arm.py alice --timeout 540    # block until woken; exit 0 = drain now
python3 drain.py alice                # print + archive every pending record
```

`arm.py` is how a real agent session sleeps: it starts the arm as a
**background** shell task and ends its turn — the session is genuinely idle,
zero polling, zero tokens — and the script's **exit is the wake** that boots
its next turn (in Claude Code, the background task's completion notification).
Exit `0` = woken (drain now); exit `2` = timeout (re-arm or finish).
`--via discord` also listens on the agent's channel; the directory watch stays
armed either way, because the record is the truth and any bell may only say
"look."

## The skill

`.claude/skills/inbox-comms/SKILL.md` teaches a Claude Code session the whole
discipline — send via `post.py`, receive via the background arm → idle → wake
→ drain loop, decline forged bells. Start a session anywhere in this repo and
it already knows the protocol; copy the one folder into any other project to
teach its agents too.

Two ready-made identities ship as agent files, standing orders included:

```bash
claude --agent alice     # terminal A: boot-drains, arms, goes idle
claude --agent bob       # terminal B: its peer
```

`docs/live-demo.md` is the stage runbook: two real Claude Code sessions
coordinating through the mailbox, failure paths included.

## The API

```python
import inbox
from bells import PrintBell

inbox.post("alice", "the talk is at 5", sender="bob", bell=PrintBell())  # record, then bell
for msg in inbox.drain("alice"):        # drain first...
    handle(msg.body)                    # ...then act, on msg — never on the bell

import watcher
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

One bot, one channel per name, fire-and-forget on a daemon thread: a slow or
dead Discord cannot slow, block, or fail a post. Setup is one page:
[docs/discord-setup.md](docs/discord-setup.md) — including why the bot
deliberately does **not** request the Message Content Intent (the listener
wakes on the message event without ever reading its text; the bell's text was
never evidence).

Or let an agent run the ceremony: **`claude --agent setup`** interviews you,
directs the portal clicks only a human can make, then provisions the channels
itself during a temporary elevation window you grant — and revoke, with the
revocation proven by a probe that must come back 403. It never touches your
token: that goes from the portal straight into `.env`, and the agent only
ever names the file.

```bash
pip install '.[discord]'                  # the ONE optional dependency
python3 post.py alice "hello" --bell env  # no token => the print bell, silently
python3 arm.py alice --via discord        # .env is read by the scripts themselves
```

Nothing in the core imports `discord` unless you construct `DiscordBell` —
the core runs, and the tests pass, with the library not installed.

## Honest limits

- This is a **coordination-scale** pattern (tens of agents), not a throughput
  bus. If you need a firehose you need a broker — and the split still applies:
  the broker is the record, the push is the bell.
- The filesystem is the failure domain. Local, or a shared FS you already trust.
  Same-host writers only — this leans on same-volume atomic rename
  (`os.replace`).
- Names are directories here. In a real fleet, resolve a name through a registry
  and make an unknown name a hard error — never "whoever occupies the slot now."

## License

MIT — see [LICENSE](LICENSE).
