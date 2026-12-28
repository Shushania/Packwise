import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from packwise.observations import MOSCOW, parse_observations
from packwise.pairing import Owner
from packwise.service import answer, render
from packwise.telegram import Bot


class PrivateBot(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "owner"
        self.owner = Owner(self.file, "ExampleBot")
        self.api = Mock()
        self.bot = Bot(self.api, None, self.owner)

    def send(self, uid, text, kind="private"):
        self.bot.process({"message": {"chat": {"type": kind, "id": uid},
                                      "from": {"id": uid}, "text": text}})

    def test_require_link_and_ignore_replay(self):
        self.send(1, "/start")
        self.send(1, "/start wrong")
        self.send(1, "/start привет")
        command = "/start " + self.owner.issue()
        self.send(2, command, "group")
        self.api.assert_not_called()
        self.send(1, command)
        self.assertIn("привязан", self.api.call_args.kwargs["text"])
        self.assertNotIn(command, self.api.call_args.kwargs["text"])
        self.assertIsNone(self.owner.issue())
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.send(2, command)
        self.send(2, "Яйца")
        self.api.assert_called_once()
        self.bot = Bot(self.api, None, Owner(self.file, "ExampleBot"))
        self.send(2, "Яйца")
        self.api.assert_called_once()
        self.send(1, "Яйца")
        self.assertEqual(self.api.call_count, 2)
        with self.assertRaises(ValueError):
            Owner(self.file, "OtherBot")

    def test_expired_code(self):
        with patch("time.monotonic", return_value=100):
            command = "/start " + self.owner.issue()
        with patch("time.monotonic", return_value=401):
            self.send(1, command)
        self.api.assert_not_called()
        self.assertFalse(self.file.exists())

    def test_bad_registration_never_reopens_pairing(self):
        for invalid in ("", "ExampleBot 0", "ExampleBot error", "OtherBot 1"):
            self.file.write_text(invalid)
            with self.assertRaises(ValueError):
                Owner(self.file, "ExampleBot")


class ObservationsTest(unittest.TestCase):
    def setUp(self):
        self.data = {"mode": "observations", "city": "Москва", "demo": False,
                     "source": "Источник · https://shop.example",
                     "products": {"a": ["Рис", "g"], "b": ["Сахар", "g"]}, "quotes": []}
        for product, store, price in (("a", "Ёж", 10000), ("b", "Ёж", 18000),
                                      ("a", "Кот", 12000), ("b", "Кот", 13000)):
            self.data["quotes"].append(dict(product=product, store=store, price=price, size=1000,
                                            date="2026-03-01", url="https://shop.example/" + product))

    def reply(self, text):
        return render(parse_observations(self.data, date(2026, 3, 2)), text)

    def test_comparison(self):
        text = self.reply("Рис, сахар")
        self.assertIn("230 ₽", text)
        self.assertIn("Разница 20 ₽", text)
        self.assertIn("неизвестны", text)
        self.assertIn("01.03.2026", text)
        self.assertIn("https://shop.example/b", text)
        self.assertNotIn("В наличии", text)

    def test_per_order_fees_and_units(self):
        text = self.reply("Рис, сахар\nДоставка Еж 40\nДоставка Кот 50")
        self.assertIn("≈ 300 ₽", text)
        self.assertIn("Кот · 250 ₽", text)
        self.assertIn("2 × 1000 г", self.reply("Рис 1,5 кг"))
        self.data["quotes"][0]["weighed"] = True
        self.assertIn("150 ₽", self.reply("Рис 1,5 кг"))
        with self.assertRaises(ValueError):
            self.reply("Сахар\nДоставка Чужой 0")

    def test_reject_broken_sources(self):
        for field, value in [("city", "Омск"), ("demo", True)]:
            with self.assertRaises(ValueError):
                parse_observations(dict(self.data, **{field: value}), date(2026, 3, 2))
        self.data["quotes"][0]["url"] = "file:///tmp/file"
        with self.assertRaises(ValueError):
            self.reply("Сахар")

    def test_tie_prefers_one_order_and_fees_restrict_comparison(self):
        text = self.reply("Рис, сахар\nДоставка Ёж 20\nДоставка Кот 0")
        self.assertIn("Кот · 250 ₽", text)
        self.assertNotIn("Ёж ·", text)
        text = self.reply("Рис\nДоставка Кот 0,50")
        self.assertIn("120,50 ₽", text)
        self.assertNotIn("Ёж ·", text)
        with self.assertRaises(ValueError):
            self.reply("Сахар\nДоставка Еж 10\nДоставка Ёж 50")

    def test_missing_items_never_return_partial_totals(self):
        self.data["quotes"] = self.data["quotes"][:3]
        text = self.reply("Рис, сахар\nДоставка Кот 50")
        self.assertIn("Нет цен — Сахар", text)
        self.assertNotIn("≈", text)

    def test_file_reload_drops_stale_prices_without_demo_fallback(self):
        today = datetime.now(MOSCOW).date()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.json"
            for age in (7, 8):
                for quote in self.data["quotes"]:
                    quote["date"] = (today - timedelta(days=age)).isoformat()
                path.write_text(json.dumps(self.data))
                text = answer("Рис", path)
                self.assertNotIn("ДЕМО", text)
                if age == 7:
                    self.assertIn("100 ₽", text)
                else:
                    self.assertNotIn("₽", text)
            path.write_text("{}")
            self.assertIn("Каталог недоступен", answer("Рис", path))

    def test_expiry_per_quote(self):
        self.data["quotes"][0]["date"] = "2026-02-01"
        self.assertNotIn("Ёж", self.reply("Рис"))
        expired = parse_observations(self.data, date(2026, 3, 9))
        self.assertIn("Свежих наблюдений", render(expired, "Рис"))
        self.data["quotes"][0]["date"] = "2026-05-01"
        with self.assertRaises(ValueError):
            self.reply("Рис")
