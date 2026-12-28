import unittest
from datetime import date

from packwise.observations import parse_observations
from packwise.service import render


def fixture():
    day = "2026-03-01"
    products = {
        "TEST01": ["Розетка одинарная", "pc", "TEST01", "розетки", "розеток", "одинарные"],
        "TEST02": ["Розетка двойная", "pc", "TEST02", "розетки", "розеток", "двойные", "двойных"],
        "TEST03": ["Выключатель", "pc", "TEST03", "выключателя"],
        "food": ["Молоко", "ml"],
    }
    quotes = [
        {"product": code, "price": price, "size": 1, "store": name,
         "url": "https://shop.example/" + code, "date": day}
        for code, a, b in [("TEST01", 10000, 8000), ("TEST02", 16000, 14000),
                           ("TEST03", 20000, 40000)]
        for name, price in (("Луч", a), ("Люкс", b))
    ]
    quotes.append(dict(product="food", price=10000, size=930, store="Еда",
                       url="https://shop.example/food", date=day))
    return {"demo": False, "city": "Москва", "source": "Источник еды", "mode": "observations",
            "products": products, "quotes": quotes,
            "repair": {"codes": ["TEST01", "TEST02", "TEST03"],
                       "delivery": {
                           "Луч": {"date": day, "url": "https://a.example/fees", "minimum": 0,
                                   "tiers": [[0, 5000], [50000, 0]]},
                           "Люкс": {"date": day, "url": "https://b.example/fees", "minimum": 30000,
                                    "tiers": [[30000, 6000], [80000, 2000]]},
                       }}}


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.data = fixture()

    def reply(self, text):
        return render(parse_observations(self.data, date(2026, 3, 2)), text)

    def test_category_picker_preserves_quantity(self):
        for query in ("Розетки", "Розетка", "Где дешевле купить розетки?"):
            result = self.reply(query)
            self.assertIn("/test01", result)
            self.assertIn("/test02", result)
            self.assertNotIn("/test03", result)
            self.assertNotIn("Источник еды", result)
            self.assertIn("минимум 300 ₽", result)
        self.assertIn("/test02_5", self.reply("5 розеток"))
        self.assertEqual(self.reply("/test02_5"), self.reply("пять двойных розеток"))
        self.assertIn("https://shop.example/TEST02", self.reply("/test02_5"))

    def test_order_minimum_and_shipping_threshold(self):
        result = self.reply("TEST01")
        self.assertIn("★ Луч · 100 ₽", result)
        self.assertIn("→ 150 ₽", result)
        self.assertNotIn("★ Люкс", result)
        self.assertIn("★ Люкс", self.reply("/test01_5"))
        self.assertIn("доставка 0 ₽ → 500 ₽", self.reply("/test01_5"))
        self.assertIn("доставка 20 ₽ → 820 ₽", self.reply("TEST01 10 шт"))
        self.assertNotIn("★", self.reply("TEST01\nДоставка Люкс 0"))
        self.assertIn("→ 105 ₽", self.reply("TEST01\nДоставка Луч 5"))

    def test_basket_uses_fees_and_minimum(self):
        result = self.reply("TEST01, выключатель")
        self.assertIn("С доставкой ≈ 350 ₽", result)
        self.assertIn("Луч · 300 ₽ + доставка 50 ₽", result)
        result = self.reply("TEST01 10 шт, выключатель")
        self.assertIn("С доставкой ≈ 1070 ₽", result)
        self.assertIn("Один магазин ≈ 1200 ₽", result)
        self.assertIn("Разница 130 ₽", result)

    def test_no_invented_match_or_mixed_tariffs(self):
        for query in ("Розетка IP67", "Розетка без заземления", "TEST01S", "розетка 5 кг"):
            self.assertNotIn("★", self.reply(query))
        self.assertIn("двумя списками", self.reply("TEST01, молоко"))
        self.assertIn("Источник еды", self.reply("молоко"))
        self.assertNotIn("TEST01", self.reply("молоко"))
        self.assertIn("/test03", self.reply("/repair"))

    def test_source_age_checked_independently(self):
        self.data["repair"]["delivery"]["Луч"]["date"] = "2026-02-01"
        self.assertIn("тариф устарел", self.reply("TEST02"))
        self.assertNotIn("★", self.reply("TEST02"))
        for row in self.data["quotes"]:
            if row["product"] != "food":
                row["date"] = "2026-02-01"
        self.assertIn("свежих цен", self.reply("/repair"))
        self.assertNotIn("★", self.reply("розетки"))

    def test_reject_ambiguous_or_invalid_terms(self):
        for key, value in [("tiers", [[0, 100], [0, 0]]), ("tiers", [[50, 10]]),
                           ("url", "file:///local"), ("date", "2027-01-01")]:
            self.data = fixture()
            self.data["repair"]["delivery"]["Луч"][key] = value
            with self.assertRaises(ValueError):
                self.reply("розетки")
