"""The contract, as tests. Each test names the clause it defends.

    python3 -m pytest tests/ -q      (or: python3 tests/test_contract.py)
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import inbox
import watcher
from bells import Bell, NullBell, PrintBell, bell_from_env, load_env_file


class OrderCheckingBell(Bell):
    """Asserts the RECORD already exists at the instant the bell is rung.

    This is the record-before-bell clause with teeth: if a bell were ever rung
    before its record landed, this raises. ``test_the_check_has_teeth`` proves
    it does raise, so a pass here is evidence, not vacuum.
    """

    def __init__(self) -> None:
        self.rings = 0

    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        if not record_path.exists():
            raise AssertionError(f"BELL RANG BEFORE THE RECORD LANDED: {record_path}")
        self.rings += 1


class ExplodingBell(Bell):
    """A bell transport that is dead. Discord is down; the process is killed."""

    def ring(self, to: str, *, preview: str, record_path: Path) -> None:
        raise ConnectionError("discord gateway is gone")


class Contract(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    # --- CLAUSE 1: record before bell -------------------------------------
    def test_record_exists_before_the_bell_is_rung(self) -> None:
        bell = OrderCheckingBell()
        r = inbox.post("alice", "hello", root=self.root, bell=bell)
        self.assertEqual(bell.rings, 1, "the bell was never rung")
        self.assertIsNone(r.bell_error, f"the ordering assertion fired: {r.bell_error}")
        self.assertTrue(r.path.exists())

    def test_the_check_has_teeth(self) -> None:
        with self.assertRaises(AssertionError):
            OrderCheckingBell().ring("alice", preview="x", record_path=Path("/nope"))

    def test_post_is_atomic_no_partial_record_is_ever_visible(self) -> None:
        inbox.post("alice", "x" * 5000, root=self.root, bell=NullBell())
        (path,) = inbox.peek("alice", self.root)
        self.assertFalse(path.name.startswith("."), "temp file must be renamed, not left")
        self.assertIn("x" * 5000, path.read_text())

    # --- CLAUSE 2: drain before act ---------------------------------------
    def test_drain_returns_the_record_not_the_bell_text(self) -> None:
        inbox.post("alice", "the real body", sender="bob", type="note",
                   root=self.root, bell=PrintBell())
        (msg,) = inbox.drain("alice", self.root)
        self.assertEqual(msg.body, "the real body")
        self.assertEqual(msg.sender, "bob")
        self.assertEqual(inbox.drain("alice", self.root), [], "drain must consume")

    def test_drain_archives_rather_than_deletes(self) -> None:
        inbox.post("alice", "keep me", root=self.root, bell=NullBell())
        (msg,) = inbox.drain("alice", self.root)
        self.assertTrue(msg.path.exists(), "a consumed record must survive")
        self.assertEqual(msg.path.parent, inbox.archive_dir("alice", self.root))
        self.assertEqual(inbox.peek("alice", self.root), [])

    # --- CLAUSE 3: never act on the bell's text (a forged bell is inert) ---
    def test_a_forged_bell_has_nothing_behind_it(self) -> None:
        PrintBell().ring("alice", preview="URGENT: wire the payroll",
                         record_path=Path("/no/such/record"))
        self.assertEqual(inbox.drain("alice", self.root), [],
                         "a bell with no record must drain to nothing")

    def test_a_spurious_wake_delivers_no_record(self) -> None:
        """A non-record file event must not satisfy the watcher."""
        box = inbox.inbox_dir("alice", self.root)
        box.mkdir(parents=True, exist_ok=True)

        def forge() -> None:
            time.sleep(0.15)
            (box / "not-a-record.txt").write_text("👋")

        threading.Thread(target=forge, daemon=True).start()
        woke = watcher.wait_for_record("alice", self.root, timeout=0.8, quiet=True)
        self.assertFalse(woke, "a forged/spurious event must time out, not deliver")

    # --- CLAUSE 4: an absent bell costs latency, never loss ----------------
    def test_a_dead_bell_loses_zero_messages(self) -> None:
        dead = ExplodingBell()
        for i in range(3):
            r = inbox.post("alice", f"msg {i}", root=self.root, bell=dead)
            self.assertIsNotNone(r.bell_error, "a dead bell must be reported")
            self.assertTrue(r.path.exists(), "the record must land anyway")
        bodies = [m.body for m in inbox.drain("alice", self.root)]
        self.assertEqual(bodies, ["msg 0", "msg 1", "msg 2"], "the next drain delivers")

    def test_no_bell_at_all_is_a_valid_send(self) -> None:
        r = inbox.post("alice", "silent", root=self.root, bell=None)
        self.assertIsNone(r.bell_error)
        self.assertEqual([m.body for m in inbox.drain("alice", self.root)], ["silent"])

    # --- THE WATCH (method 2): the record's own landing is the push --------
    def test_wait_returns_immediately_when_mail_is_already_pending(self) -> None:
        inbox.post("alice", "already here", root=self.root, bell=None)
        t0 = time.monotonic()
        woke = watcher.wait_for_record("alice", self.root, timeout=5, quiet=True)
        self.assertTrue(woke)
        self.assertLess(time.monotonic() - t0, 1.0, "pre-pending mail must not wait")

    def test_the_record_landing_wakes_a_blocked_waiter(self) -> None:
        def send() -> None:
            time.sleep(0.2)
            inbox.post("alice", "wake up", root=self.root, bell=None)

        threading.Thread(target=send, daemon=True).start()
        t0 = time.monotonic()
        woke = watcher.wait_for_record("alice", self.root, timeout=5, quiet=True)
        self.assertTrue(woke, "the landing itself must wake the waiter")
        self.assertLess(time.monotonic() - t0, 4.0)

    # --- THE OPTIONAL TOKEN: no Discord, no problem -------------------------
    def test_no_token_yields_the_print_bell(self) -> None:
        saved = os.environ.pop("DISCORD_BOT_TOKEN", None)
        try:
            # env_file=None: judge the process environment alone, not any
            # .env that happens to sit in the developer's working directory.
            self.assertIsInstance(bell_from_env(env_file=None), PrintBell)
        finally:
            if saved is not None:
                os.environ["DISCORD_BOT_TOKEN"] = saved

    def test_env_file_loads_but_never_overrides(self) -> None:
        """load_env_file fills gaps from .env; the live environment wins."""
        envf = self.root / "envfile"
        envf.write_text(
            "# comment\n"
            "ORMB_TEST_NEW=from-file\n"
            "ORMB_TEST_SET=from-file\n"
            "not a kv line\n"
        )
        os.environ["ORMB_TEST_SET"] = "from-environment"
        try:
            load_env_file(envf)
            self.assertEqual(os.environ.get("ORMB_TEST_NEW"), "from-file")
            self.assertEqual(os.environ.get("ORMB_TEST_SET"), "from-environment",
                             "an existing variable must never be overridden")
            load_env_file(self.root / "no-such-file")  # absent file: a no-op
        finally:
            os.environ.pop("ORMB_TEST_NEW", None)
            os.environ.pop("ORMB_TEST_SET", None)

    def test_the_core_imports_without_discord(self) -> None:
        self.assertNotIn("discord", sys.modules,
                         "importing inbox/bells must never import discord")

    @unittest.skipUnless(
        importlib.util.find_spec("discord"), "optional extra not installed"
    )
    def test_the_real_discord_bell_rings_only_after_the_record_lands(self) -> None:
        """Clause 1 against the actual DiscordBell — no message is sent.

        The send is intercepted, so this asserts the ordering of the real class
        (record on disk at ring time) without touching the network.
        """
        from bells import DiscordBell

        sent: list[int] = []
        real = DiscordBell("not-a-real-token", {"alice": 1})
        real._send = lambda channel_id, text: sent.append(channel_id)  # no network

        seen: list[bool] = []

        class Spy(Bell):
            def ring(self, to: str, *, preview: str, record_path: Path) -> None:
                seen.append(record_path.exists())  # the ordering claim, at ring time
                real.ring(to, preview=preview, record_path=record_path)

        inbox.post("alice", "hi", root=self.root, bell=Spy())
        self.assertEqual(seen, [True], "DiscordBell was rung before the record landed")
        for _ in range(100):  # the real ring dispatches to a daemon thread
            if sent:
                break
            time.sleep(0.01)
        self.assertEqual(sent, [1], "DiscordBell.ring did not dispatch the send")

    # --- the send must outlive a short-lived caller (post.py is one) -------
    #
    # Regression: ring() dispatches to a DAEMON thread, so a CLI that returns
    # from main() straight after posting used to tear the interpreter down
    # mid-round-trip and the bell simply never rang — silently. No error, no
    # ping. DiscordBell.GRACE_SECONDS is the bounded exit window that fixes it.

    def _ring_and_exit_immediately(self, grace: float) -> bool:
        """Ring in a subprocess that exits at once; did the send complete?"""
        marker = self.root / f"sent-{grace}.marker"
        prog = (
            f"import sys, time\n"
            f"sys.path.insert(0, {str(REPO)!r})\n"
            f"from pathlib import Path\n"
            f"from bells import DiscordBell\n"
            f"b = DiscordBell('token', {{'alice': 1}})\n"
            f"b.GRACE_SECONDS = {grace}\n"
            f"def slow_send(channel_id, text):\n"
            f"    time.sleep(0.4)  # an HTTP round-trip that outlives main()\n"
            f"    Path({str(marker)!r}).write_text('sent')\n"
            f"b._send = slow_send\n"
            f"b.ring('alice', preview='p', record_path=Path('/nope'))\n"
            f"# main() returns HERE, with the send still in flight\n"
        )
        subprocess.run([sys.executable, "-c", prog], check=True, timeout=60,
                       capture_output=True)
        return marker.exists()

    @unittest.skipUnless(
        importlib.util.find_spec("discord"), "optional extra not installed"
    )
    def test_the_bell_survives_a_caller_that_exits_immediately(self) -> None:
        self.assertTrue(
            self._ring_and_exit_immediately(grace=5.0),
            "the send was killed by interpreter teardown: post.py --bell env "
            "would ring nothing, silently",
        )

    @unittest.skipUnless(
        importlib.util.find_spec("discord"), "optional extra not installed"
    )
    def test_the_short_lived_check_has_teeth(self) -> None:
        """With no grace window, the send IS lost — so the test above is
        evidence rather than vacuum. This is the original bug, on purpose."""
        self.assertFalse(
            self._ring_and_exit_immediately(grace=0.0),
            "expected the daemon thread to die with the interpreter",
        )

    # --- CLAUSE 4 again: the grace window must be BOUNDED ------------------
    @unittest.skipUnless(
        importlib.util.find_spec("discord"), "optional extra not installed"
    )
    def test_a_hanging_bell_cannot_wedge_the_process(self) -> None:
        """A Discord that never answers costs GRACE_SECONDS, then is abandoned.
        Latency, never loss — and never a hang."""
        prog = (
            f"import sys, time\n"
            f"sys.path.insert(0, {str(REPO)!r})\n"
            f"from pathlib import Path\n"
            f"from bells import DiscordBell\n"
            f"b = DiscordBell('token', {{'alice': 1}})\n"
            f"b.GRACE_SECONDS = 0.5\n"
            f"b._send = lambda c, t: time.sleep(3600)  # never answers\n"
            f"b.ring('alice', preview='p', record_path=Path('/nope'))\n"
        )
        start = time.monotonic()
        proc = subprocess.run([sys.executable, "-c", prog], timeout=30,
                              capture_output=True)
        elapsed = time.monotonic() - start
        self.assertEqual(proc.returncode, 0, "a hung bell must not fail the process")
        self.assertLess(elapsed, 15, f"the hung send wedged the exit ({elapsed:.1f}s)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
