import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from packwise.import_csv import convert, kopecks
from packwise.service import answer
from tests.test_packwise import fixture


@unittest.skipUnless(find_spec("price_parser"), "Optional importer dependencies")
class ImportTests(unittest.TestCase):
    def test_rubles(self):
        for price, expected in [("1\u202f099,99 ₽", 109999), ("89 руб.", 8900),
                                ("99.90 RUB", 9990), ("₽ 100", 10000)]:
            self.assertEqual(kopecks(price), expected)

    def test_ambiguous_prices_rejected(self):
        for text in ["89 ₽ с картой", "94,99 ₽ 109,99 ₽", "от 99 ₽", "100", "99 $",
                     "0 ₽", "100.001 ₽", "94,99 ₽/шт", "-9 ₽", "10 20 ₽"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                kopecks(text)

    def test_both_feeds_and_atomic_failure(self):
        with TemporaryDirectory() as folder:
            manifest, a, b, out = [Path(folder) / name for name in
                                   ("terms.json", "a.csv", "b.csv", "prices.json")]
            data = fixture()
            for store in data["stores"]:
                del store["offers"]
            manifest.write_text(json.dumps(data))
            header = "product;size;price;stock;url\n"
            a.write_text(header + "eggs;10;99 ₽;3;https://a.example/eggs\n", encoding="utf-8")
            b.write_text(header + "eggs;10;105 руб.;4;https://b.example/eggs\n", encoding="utf-8")
            convert(manifest, [a, b], out)
            self.assertIn("С доставкой · 278 ₽", answer("два десятка яиц", out))
            before = out.read_bytes()
            b.write_text(header + "eggs;10;89 ₽ с картой;4;https://b.example/eggs\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                convert(manifest, [a, b], out)
            self.assertEqual(before, out.read_bytes())
