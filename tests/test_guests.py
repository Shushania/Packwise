import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from packwise.pairing import Owner
from packwise.telegram import ApiFailure, Bot


class InvitationTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "owner"
        self.api = Mock()
        self.restart()
        self.send(1, "/start " + self.bot.owner.issue())

    def restart(self):
        self.bot = Bot(self.api, None, Owner(self.file, "ExampleBot"))

    def send(self, uid, text, *, kind="private", sender=None, update_id=1):
        self.api.reset_mock()
        self.bot.process({"update_id": update_id,
                          "message": {"chat": {"type": kind, "id": uid},
                                      "from": {"id": sender or uid}, "text": text}})
        if self.api.called:
            self.assertEqual(self.api.call_args.kwargs["chat_id"], uid)
            return self.api.call_args.kwargs["text"]

    def invite(self, label=""):
        reply = self.send(1, "/invite " + label)
        match = re.search(r"https://t.me/ExampleBot\?start=(guest_[a-zA-Z0-9_-]+)", reply)
        self.assertIsNotNone(match)
        self.assertLessEqual(len(match[1]), 64)
        if label:
            self.assertNotIn(label, reply)
        return "/start " + match[1]

    def test_owner_only_single_use_and_revoke(self):
        self.assertIsNone(self.send(2, "/invite"))
        start = self.invite("Гость А")
        self.assertIn("ждёт запуска", self.send(1, "/friends"))
        self.assertIsNone(self.send(2, start, kind="group"))
        self.assertIsNone(self.send(2, start, sender=3))
        self.assertIsNone(self.send(2, "/start guest_неверно"))
        self.assertIn("принято", self.send(2, start))
        self.assertIsNone(self.send(3, start))
        self.assertIn("Гость А · есть доступ", self.send(1, "/friends"))
        self.assertIn("ДЕМО", self.send(2, "Яйца"))
        for command in ("/invite", "/friends", "/revoke 1", "/revoke_1"):
            self.assertIn("владелец", self.send(2, command))
        self.assertIn("/leave", self.send(2, "/help"))
        self.assertNotIn("/invite", self.send(2, "/help"))
        self.assertIn("/invite", self.send(1, "/help"))
        self.assertIn("отозван", self.send(1, "/revoke_1"))
        self.assertIsNone(self.send(2, "Яйца"))
        self.assertIsNone(self.send(2, start))
        self.assertIn("ДЕМО", self.send(1, "Яйца"))

    def test_restart_and_leave(self):
        start = self.invite()
        pending = self.invite()
        self.send(2, start)
        path = self.bot.guests.path
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("guest_", path.read_text())
        self.restart()
        self.assertIsNone(self.send(3, pending))
        self.assertIn("ДЕМО", self.send(2, "Молоко 2,5%"))
        self.assertIn("удалена", self.send(2, "/leave"))
        self.restart()
        self.assertIsNone(self.send(2, "Яйца"))
        self.assertIn("№3", self.send(1, "/invite"))

    def test_cancel_or_expire_link(self):
        old = self.invite()
        self.assertIn("отменена", self.send(1, "/revoke 1"))
        self.assertIsNone(self.send(2, old))
        with patch("time.time", return_value=100):
            stale = self.invite()
        with patch("time.time", return_value=100 + 86400):
            self.assertIsNone(self.send(2, stale))
            self.assertIn("ссылок нет", self.send(1, "/friends"))

    def test_do_not_consume_link_if_already_authorized(self):
        self.send(2, self.invite())
        start = self.invite()
        self.send(1, start)
        self.send(2, start)
        self.assertIn("принято", self.send(3, start))
        self.send(1, "/revoke 1")
        self.assertIn("ДЕМО", self.send(3, "Яйца"))

    def test_registration_mismatch_fails_closed(self):
        self.send(2, self.invite())
        self.file.write_text("ExampleBot 42")
        with self.assertRaises(ValueError):
            self.restart()

    def test_failed_write_does_not_grant_access(self):
        start = self.invite()
        with patch("os.replace", side_effect=OSError):
            self.assertIsNone(self.send(2, start))
        self.assertIsNone(self.send(2, "Яйца"))
        self.assertIn("принято", self.send(2, start))

    def test_retry_reuses_one_invitation(self):
        self.api.side_effect = [ApiFailure(429), True, True]
        with self.assertRaises(ApiFailure):
            self.send(1, "/invite", update_id=7)
        link = self.api.call_args.kwargs["text"]
        self.assertTrue(link == self.send(1, "/invite", update_id=7))
        self.assertEqual(self.bot.guests.next_id, 2)

    def test_bounded_guest_list(self):
        with patch("packwise.guests.LIMIT", 1):
            self.send(2, self.invite())
            self.assertIn("Уже есть", self.send(1, "/invite"))
            self.send(2, "/leave")
            self.invite()
