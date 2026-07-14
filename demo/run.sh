#!/usr/bin/env bash
# post -> RECORD -> bell -> drain -> act, in two panes. No token needed, ever.
#
#   demo/run.sh              two agents converse; output is prefixed A| and B|
#   demo/run.sh --kill-bell  same, but the bell transport is dead: zero loss
#
# Pane A (A|): alice + bob, asleep on their bells, polling nothing.
# Pane B (B|): the operator posts one record. For literal panes, open two
# terminals and run the A / B commands from the README. Watch the order:
#   RECORD landed ... -> bell -> alice: check your mailbox -> alice drains -> acts.
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT="${MAILBOX_ROOT:-mailboxes}"
PY="${PYTHON:-python3}"
KILL_BELL=0
[[ "${1:-}" == "--kill-bell" ]] && KILL_BELL=1

rm -rf "$ROOT"; mkdir -p "$ROOT"

if [[ $KILL_BELL -eq 1 ]]; then
  echo "=== bell transport KILLED (no listener, no FIFO). Records must still land. ==="
  $PY demo/post.py alice "the bell is dead; you will still get this" --root "$ROOT" || true
  $PY demo/post.py alice "...and this one too" --root "$ROOT" || true
  echo "--- alice drains anyway (the record was never the bell's to lose) ---"
  $PY - <<'EOF'
import inbox
for m in inbox.drain("alice"):
    print(f"[alice] drained RECORD {m.id}: {m.body}")
EOF
  exit 0
fi

echo "=== PANE A: two agents, asleep on their bells ==="
$PY demo/agent.py alice --peer bob   --replies 1 --root "$ROOT" 2>&1 | sed 's/^/A| /' &
$PY demo/agent.py bob   --peer alice --replies 1 --root "$ROOT" 2>&1 | sed 's/^/A| /' &

# wait for both listeners to be asleep on their bells
for _ in $(seq 1 50); do
  [[ -p "$ROOT/alice/bell.fifo" && -p "$ROOT/bob/bell.fifo" ]] && break
  sleep 0.1
done
sleep 0.3

echo
echo "=== PANE B: the operator posts ONE record ==="
$PY demo/post.py alice "stand up the talk demo — reply to bob" --root "$ROOT" 2>&1 | sed 's/^/B| /'
echo
wait

echo
echo "=== bob replied AFTER alice went away: her bell had no listener, so the ==="
echo "=== ring failed. The record did not. Her next drain delivers it:        ==="
$PY - <<'EOF' | sed 's/^/  /'
import inbox
for m in inbox.drain("alice"):
    print(f"[alice] drained RECORD {m.id} from {m.sender}: {m.body}")
EOF

echo
echo "=== the archive: every record survived its own consumption ==="
find "$ROOT" -path '*/archive/*.json' | sort | sed 's/^/  /'
