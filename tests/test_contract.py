"""The contract, as tests. Each test names the clause it defends.

    python3 -m pytest tests/ -q      (or: python3 tests/test_contract.py)
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import inbox
from bell import Bell, NullBell, PrintBell, bell_from_env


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

    # --- CLAUSE 1: record-before-bell ordering ---------------------------
    def test_record_exists_before_the_bell_is_rung(self) -> None:
        bell = OrderCheckingBell()
        r = inbox.post("alice", "hello", root=self.root, bell=bell)
        self.assertEqual(bell.rings, 1, "the bell was never rung")
        self.assertIsNone(r.bell_error, f"the ordering assertion fired: {r.bell_error}")
        self.assertTrue(r.path.exists())

    def test_the_check_has_teeth(self) -> None:
        with self.assertRaises(AssertionError):
            OrderCheckingBell().ring("alice", preview="x", record_path=Path("/nope"))

    # --- CLAUSE 2: drain-before-act (the record is the only carrier) ------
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

    def test_post_is_atomic_no_partial_record_is_ever_visible(self) -> None:
        inbox.post("alice", "x" * 5000, root=self.root, bell=NullBell())
        (path,) = inbox.peek("alice", self.root)
        self.assertFalse(path.name.startswith("."), "temp file must be renamed, not left")
        self.assertIn("x" * 5000, path.read_text())

    # --- CLAUSE 3: absent bell = latency, never loss ----------------------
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

    # --- CLAUSE 4: the token is optional -----------------------------------
    def test_no_token_yields_the_print_bell(self) -> None:
        saved = os.environ.pop("DISCORD_BOT_TOKEN", None)
        try:
            self.assertIsInstance(bell_from_env(), PrintBell)
        finally:
            if saved is not None:
                os.environ["DISCORD_BOT_TOKEN"] = saved

    def test_the_core_imports_without_discord(self) -> None:
        self.assertNotIn("discord", sys.modules,
                         "importing inbox/bell must never import discord")

    @unittest.skipUnless(
        importlib.util.find_spec("discord"), "optional extra not installed"
    )
    def test_the_real_discord_bell_rings_only_after_the_record_lands(self) -> None:
        """Clause 1 against the actual DiscordBell — no message is sent.

        The send is intercepted, so this asserts the ordering of the real class
        (record on disk at ring time) without touching the network.
        """
        from bell import DiscordBell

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
