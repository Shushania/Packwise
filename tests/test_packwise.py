import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from packwise.catalog import load, parse
from packwise.optimizer import optimize
from packwise.search import shopping_list
from packwise.service import EXAMPLE, answer, render
from packwise.telegram import ApiFailure, Bot

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    data = json.loads((ROOT / "examples/demo.json").read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    data.update(demo=False, observed=(now - timedelta(minutes=3)).isoformat(),
                expires=(now + timedelta(minutes=5)).isoformat())
    for i, store in enumerate(data["stores"]):
        for key, fields in store["offers"].items():
            fields.append(f"https://shop{i}.example/{key}")
    return data


class Comparison(unittest.TestCase):
    def setUp(self):
        self.catalog = load()

    def needs(self, query):
        return shopping_list(query, self.catalog.products)

    def test_russian_amounts(self):
        query = "Где сейчас дешевле купить молоко Простоквашино 2,5% 930 мл?"
        self.assertIn("95,70 ₽/л", answer(query))
        self.assertIn("не хватает 61 ₽", answer(query))
        self.assertEqual(self.needs("Куриное филе 1,25 кг")[0].quantity, 1250)
        self.assertIn("3 × 930 мл, запас 790 мл", answer("2 л молока 2.5%"))
        self.assertIn("16,13 ₽/шт.", answer("Подгузники Aiwibi M 62 штуки"))
        self.assertIn("Капсулы Finish", answer("Капсулы для посудомойки Finish"))

    def test_repeated_items_and_packs(self):
        self.assertEqual(self.needs("рис 500 г, рис 0,5 кг"), self.needs("рис 1 кг"))
        self.assertIn("2 × 10 шт.", answer("eggs x2"))
        self.assertIn("Объедините", answer("яйца x2\nяйца 10 шт"))

    def test_spelled_quantities_match_digits(self):
        for phrase, digits in [
            ("два литра молока 2,5%", "Молоко 2,5% 2 л"),
            ("двадцать яиц", "Яйца 20 шт"),
            ("два десятка яиц", "Яйца 20 шт"),
            ("десяток яиц", "Яйца 10 шт"),
            ("двадцать три яйца", "Яйца 23 шт"),
            ("двести пятьдесят граммов творога", "Творог 250 г"),
            ("две пачки творога", "Творог x2"),
            ("килограмм творога", "Творог 1 кг"),
            ("литр молока 3,2%", "Молоко 3,2% 1 л"),
            ("шестьдесят две штуки подгузников", "Подгузники 62 шт"),
            ("20 яиц", "Яйца 20 шт"),
        ]:
            with self.subTest(phrase=phrase):
                self.assertEqual(self.needs(phrase), self.needs(digits))

    def test_invalid_number_words_do_not_silently_change_the_order(self):
        for phrase in ("два три литра молока", "ноль яиц", "минус три яйца", "пятьдесят рис"):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                self.needs(phrase)

    def test_no_silent_substitution(self):
        self.assertIn("Уточните", answer("Молоко 2 л"))
        self.assertIn("Нет совпадения", answer("Молоко топлёное 2,5%"))
        self.assertIn("Нет совпадения", answer("Подгузники ночные Aiwibi M"))
        self.assertIn("Строка 2", answer("Яйца\nБананы"))
        self.assertNotIn("С доставкой", answer("Яйца\nБананы"))

    def test_bad_amounts_and_limits(self):
        for value in ["яйца 1 кг", "яйца -1 шт.", "рис 0 кг", "рис 1,2 г",
                      "яйца 1 шт 2 шт", "яйца 1,5 шт", "яблоки 0,0001 кг", "рис\n" * 11]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.needs(value)
        self.assertIn("1200", answer("x" * 1201))

    def test_split_saves_five_rubles(self):
        plans, missing = optimize(self.needs(EXAMPLE), self.catalog.stores)
        self.assertEqual(missing, [])
        self.assertEqual([p.total for p in plans], [173100, 173600, 239000])
        self.assertEqual([o.shipping for o in plans[0].orders], [8000, 1000])
        self.assertIn("сэкономите 5 ₽", answer(EXAMPLE))

    def test_second_delivery_outweighs_discount(self):
        plans, _ = optimize(self.needs("Молоко 2,5% 2 л\nТворог 1 кг"), self.catalog.stores)
        self.assertEqual(plans[0].total, 77200)
        self.assertEqual(len(plans[0].orders), 1)
        self.assertEqual(next(p.total for p in plans if len(p.orders) == 2), 80700)

    def test_minimum_and_free_delivery_boundaries(self):
        store = self.catalog.stores[1]
        self.assertIsNone(store.shipping(19999))
        self.assertEqual(store.shipping(20000), 8000)
        self.assertEqual(store.shipping(89999), 8000)
        self.assertEqual(store.shipping(90000), 1000)

    def test_unknown_cost_not_treated_as_zero(self):
        a, b = self.catalog.stores
        for key in ("delivery", "minimum", "fee"):
            result = render(replace(self.catalog, stores=(replace(a, **{key: None}), b)), "Яйца 20 шт")
            self.assertIn("неизвестн", result)
            self.assertIn("С доставкой · 318 ₽", result)
            self.assertNotIn("всего 198 ₽", result)

    def test_tied_totals_prefer_one_order(self):
        a = replace(self.catalog.stores[0], minimum=0, delivery=0, fee=0)
        b = replace(a, name="B")
        plans, _ = optimize(self.needs("Рис, Творог"), (a, b))
        self.assertEqual([len(p.orders) for p in plans], [1, 1, 2])

    def test_missing_stock(self):
        result = answer("Яйца 20 шт\nТворог 100 кг")
        self.assertIn("Недостаточно в наличии — Творог", result)
        self.assertNotIn("С доставкой", result)

    def test_ten_lines(self):
        result = answer(EXAMPLE + "\nМолоко 3,2%\nрис\nподгузники\nтаблетки\nкапсулы\nяблоки")
        self.assertEqual(result.count("• "), 10)
        self.assertIn("не хватает Таблетки", result)


class CatalogTests(unittest.TestCase):
    def test_local_file_and_source_urls(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "export.json"
            path.write_text(json.dumps(fixture()))
            result = answer("Рис", path)
            self.assertNotIn("ДЕМО", result)
            self.assertIn("Проверено", result)
            self.assertIn("https://shop0.example/rice", result)
            self.assertIn("https://shop1.example/rice", result)

    def test_no_fallback_to_fixture(self):
        for path in [ROOT / "examples/demo.json", ROOT / "missing.json"]:
            self.assertIn("устарел", answer("Яйца", path))
            self.assertNotIn("₽", answer("Яйца", path))

    def test_expired_future_naive_and_long_lived(self):
        data = fixture()
        observed = datetime.fromisoformat(data["observed"])
        for now in [observed - timedelta(seconds=1), datetime.fromisoformat(data["expires"])]:
            with self.assertRaises(ValueError):
                parse(data, now=now)
        for expires in ["2026-01-02T03:04:05", (observed + timedelta(hours=2)).isoformat()]:
            with self.assertRaises(ValueError):
                parse(dict(data, expires=expires))

    def test_bad_offers(self):
        for index, value in [(0, 0), (1, -1), (2, True), (3, "http://example.org"),
                             (3, "https://name@example.org/"), (3, "")]:
            data = fixture()
            data["stores"][0]["offers"]["milk"][index] = value
            with self.assertRaises(ValueError):
                parse(data)

    def test_bridge(self):
        output = subprocess.check_output(
            [sys.executable, "-I", "-B", "-S", str(ROOT / "bridge.py"), "--demo"],
            input=json.dumps({"version": 1, "query": EXAMPLE}).encode(), env={})
        self.assertEqual(json.loads(output), {"version": 1, "text": answer(EXAMPLE)})


class BotTests(unittest.TestCase):
    def update(self, uid=1, kind="private", number=10):
        return {"update_id": number,
                "message": {"chat": {"type": kind, "id": uid}, "from": {"id": uid},
                            "text": EXAMPLE}}

    def test_direct_chat_only_and_replay(self):
        api = Mock(side_effect=[[self.update(kind="group"), self.update(number=11),
                                 self.update(number=11)], True])
        bot = Bot(api, None)
        bot.poll()
        self.assertEqual(bot.offset, 12)
        self.assertEqual(api.call_count, 2)
        self.assertEqual(api.call_args.kwargs["text"], answer(EXAMPLE))

    def test_short_rate_limit_per_chat(self):
        api = Mock()
        bot = Bot(api, None)
        with patch("time.monotonic", side_effect=[0, 0.1, 0.2, 1.1]):
            for uid in (1, 1, 2, 1):
                bot.process(self.update(uid))
        self.assertEqual([c.kwargs["chat_id"] for c in api.call_args_list], [1, 2, 1])

    def test_retry_transient_failure(self):
        api = Mock(side_effect=[[self.update()], ApiFailure(429), [self.update()], True])
        bot = Bot(api, None)
        with self.assertRaises(ApiFailure):
            bot.poll()
        self.assertEqual(bot.offset, 0)
        bot.poll()
        self.assertEqual(bot.offset, 11)
