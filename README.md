# One Record, Many Bells

Durable agent-to-agent comms in ~200 lines of stdlib Python. Every message is
**one atomically-written file** in the recipient's inbox directory — that file is
the *record*. Every transport (Discord, a pipe, a print statement) is only a
*bell*: a ping that says **"check your mailbox."**

Polling loops burn tokens. Push transports drop messages. And a notification
channel is an instruction channel to anyone who can forge a message. Splitting
the **record** from the **bell** answers all three, and the split is small enough
to steal.

```
sender ──1. write record (atomic) ──▶ mailboxes/alice/inbox/2026….json   ◀── the RECORD
       └─2. ring bell (best-effort) ─▶ "alice: check your mailbox"        ◀── the BELL

alice  ── wakes on the bell ──▶ DRAINS the inbox ──▶ acts on the RECORD
                                                     (never on the bell's text)
```

---

## THE CONTRACT

This is not usage advice. These four clauses *are* the pattern; drop one and you
have something else, with the failure mode you were trying to avoid.

> ### 1. Record before bell.
> The record is written and `os.rename`d into the inbox **before** any bell is
> rung. Always, in that order, with no exception. So a bell can never arrive
> pointing at a message that does not exist yet, and any wake — however early —
> finds the record already drainable.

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
git clone <this repo> && cd one-record-many-bells
demo/run.sh
```

You will see, in this order: the **record** land, the **bell** ring, alice
**drain**, alice **act** — and a reply record posted back to bob. No Discord, no
token, no network. The default bell prints.

Two real panes, if you want them side by side:

```bash
# pane A — the agents, asleep on their bells, polling nothing
python3 demo/agent.py alice --peer bob --replies 2 &
python3 demo/agent.py bob --peer alice --replies 2

# pane B — you, posting one record
python3 demo/post.py alice "stand up the talk demo — reply to bob"
```

Prove clause 4 with the transport dead:

```bash
demo/run.sh --kill-bell     # bell raises on every post; every record still arrives
```

Run the contract as tests:

```bash
python3 -m pytest tests/ -q        # or: python3 tests/test_contract.py
```

## The API

```python
import inbox
from bell import PrintBell

inbox.post("alice", "the talk is at 5", sender="bob", bell=PrintBell())  # record, then bell
for msg in inbox.drain("alice"):        # drain first...
    handle(msg.body)                    # ...then act, on msg — never on the bell
```

- `inbox.post(to, body, *, sender, type, root, bell)` → `PostResult(path, bell_error)`.
  Temp file + `os.rename`, so a concurrent drain never sees half a record.
- `inbox.drain(name)` → `list[Message]`, oldest-first. **Archives** each consumed
  record into `mailboxes/<name>/archive/` — draining is not deleting; the record
  survives its own consumption, and your comms log is a directory you can `grep`.
- `inbox.peek(name)` → pending paths. Reads nothing, consumes nothing.
- `bell.Bell` — one method, `ring(to, *, preview, record_path)`. Implement it and
  your transport is now a bell. Shipped: `PrintBell`, `NullBell`, `DiscordBell`,
  and `demo/localbell.FifoBell` (a named pipe — a real push, zero setup).

## Discord (optional — the whole point is that it is optional)

One bot, one channel per name, fire-and-forget on a daemon thread: a slow or
dead Discord cannot slow, block, or fail a post.

```bash
pip install '.[discord]'                  # the ONE optional dependency
export DISCORD_BOT_TOKEN=...              # absent => the print bell, silently
export DISCORD_CHANNEL_ALICE=123456789    # one channel id per agent name
python3 demo/post.py alice "hello" --bell env
```

`bell_from_env()` returns a `PrintBell` when there is no token. Nothing in
`inbox.py` or `bell.py` imports `discord` unless you construct `DiscordBell`
yourself — the core runs, and the tests pass, with the library not installed.

## Honest limits

- This is a **coordination-scale** pattern (tens of agents), not a throughput
  bus. If you need a firehose you need a broker — and the split still applies:
  the broker is the record, the push is the bell.
- The filesystem is the failure domain. Local, or a shared FS you already trust.
  Same-host writers only — this leans on POSIX `rename` atomicity.
- Names are directories here. In a real fleet, resolve a name through a registry
  and make an unknown name a hard error — never "whoever occupies the slot now."

## License

Deliberately unset — permissive (MIT/Apache-2.0) is the intent; the owner picks
the name and license at publish time.
