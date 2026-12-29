import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from packwise.online import COMPARE, Directory, Online, compare, markets, product_name
from packwise.pairing import Owner
from packwise.providers import BEAUTY, VV, Result, belorika, vkusvill
from packwise.telegram import Bot


class ProviderTests(unittest.TestCase):
    def test_public_mcp_only_and_precise_matches(self):
        row = dict(name="Яблоко&nbsp;Белый налив", url="https://vkusvill.ru/goods/apple-1/",
                   price={"currency": "RUB", "current": 99}, unit="кг")
        items = [row, dict(row, name="Тушка перепела"),
                 dict(row, price=dict(row["price"], discount_info="по карте")),
                 dict(row, url="https://vkusvill.ru@other.example/goods/1/"),
                 dict(row, price=dict(row["price"], currency="EUR")), {}]
        data = {"ok": True, "data": {"items": items}}
        responses = [{"id": 1, "result": {"protocolVersion": "2025-03-26"}}, {},
                     {"id": 2, "result": {"structuredContent": data}}]
        with patch("packwise.providers.request", side_effect=responses) as fetch:
            choices = vkusvill("яблоки", time.monotonic() + 10)
        self.assertEqual(len(choices), 1)
        self.assertEqual(choices[0].cents, 9900)
        self.assertEqual(choices[0].unit, "кг")
        self.assertEqual(choices[0].title, "Яблоко Белый налив")
        body = fetch.call_args.args[3]
        self.assertEqual(body["params"]["name"], "vkusvill_products_search")
        self.assertEqual(body["params"]["arguments"]["q"], "яблоки")
        self.assertNotIn("Authorization", fetch.call_args.args[4])
        with patch("packwise.providers.request", side_effect=responses):
            self.assertFalse(vkusvill("тушь", time.monotonic() + 10))

    def test_woo_no_unpurchasable_or_ambiguous_prices(self):
        row = dict(name="Тушь для ресниц", permalink="https://www.belorika.ru/product/item/",
                   prices=dict(price="39950", currency_code="RUB", currency_minor_unit=2),
                   type="simple", is_purchasable=True, is_in_stock=True)
        items = [row, dict(row, is_in_stock=False), dict(row, is_purchasable=False),
                 dict(row, prices=dict(row["prices"], price="0")), dict(row, type="variable"),
                 dict(row, permalink="https://other.example/product/item/"), None]
        with patch("packwise.providers.request", return_value=items) as fetch:
            choices = belorika("тушь", time.monotonic() + 10)
        self.assertEqual([x.cents for x in choices], [39950])
        self.assertEqual(parse_qs(urlsplit(fetch.call_args.args[1]).query)["search"], ["тушь"])

    def test_markets_have_fixed_hosts_and_encoded_query(self):
        links = markets("Крем A&B 2,5%")
        self.assertEqual([urlsplit(b["url"]).hostname for b in links],
                         ["www.ozon.ru", "www.wildberries.ru", "market.yandex.ru"])
        for b in links:
            self.assertEqual(list(parse_qs(urlsplit(b["url"]).query).values()), [["Крем A&B 2,5%"]])

    def test_short_product_only(self):
        self.assertEqual(product_name("Где дешевле купить Тушь для ресниц?"), "Тушь для ресниц")
        for value in ("/start abc", "test@example.org", "Имя +7 900 000 00 00",
                      "мыло, яблоки", "ул Лесная 2", "https://shop.example/1",
                      "пароль 123", "шампунь\nДоставка Магазин 100"):
            self.assertIsNone(product_name(value))

    def test_price_compare_requires_delivery(self):
        reply = compare("Озон 99,50 + 10\nWB 105 + 0\nМаркет 110 + 0").text
        self.assertIn("★ Wildberries · 105 ₽", reply)
        self.assertIn("109,50 ₽ (+4,50 ₽)", reply)
        for bad in ("Ozon 90\nWB 100", "Ozon 100 + 0\nОзон 200 + 0", "ВБ 10 + 0"):
            self.assertEqual(compare(bad).text, COMPARE)


class TelegramSearchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.owner = Owner(Path(folder.name) / "owner", "ExampleBot")
        self.owner.authorize(1, "/start " + self.owner.issue())
        self.vv = Mock(return_value=[Result(VV, "Огурцы", 9900, "кг", "https://vkusvill.ru/goods/x/")])
        self.shop = Mock(return_value=[])
        self.directory = Directory({VV: self.vv, BEAUTY: self.shop})
        self.addCleanup(self.directory.close)
        self.service = Online(self.directory)
        self.api = Mock()
        self.bot = Bot(self.api, Path(folder.name) / "missing.json", self.owner, self.service)

    def send(self, uid, text=None, button=None, kind="private"):
        self.api.reset_mock()
        msg = {"chat": {"id": uid, "type": kind}, "text": text, "from": {"id": uid}}
        update = {"message": msg}
        if button:
            update = {"callback_query": {"id": "test", "data": button, "from": {"id": uid},
                                         "message": msg}}
        self.bot.process(update)
        return self.api.call_args.kwargs if self.api.called else {}

    @staticmethod
    def button(reply):
        return reply["reply_markup"]["inline_keyboard"][0][0]["callback_data"]

    def test_click_once_and_cache_with_expiry(self):
        reply = self.send(1, "огурцы")
        self.vv.assert_not_called()
        ref = self.button(reply)
        self.assertNotIn("огурцы", ref)
        self.assertFalse(self.send(2, button=ref))
        self.assertFalse(self.send(1, button=ref, kind="group"))
        self.assertIn("99 ₽/кг", self.send(1, button=ref)["text"])
        self.assertEqual(self.vv.call_args.args[0], "огурцы")
        self.send(1, "/find огурцы")
        self.vv.assert_called_once()
        self.service.prune(time.monotonic() + 301)
        self.assertFalse(self.directory.cache)
        self.assertIn("устарела", self.send(1, button=ref)["text"])

    def test_guest_click_is_scoped_and_revocable(self):
        invitation = self.send(1, "/invite")["text"].split("?start=")[1].split()[0]
        self.send(2, "/start " + invitation)
        ref = self.button(self.send(2, "огурцы"))
        self.assertIn("устарела", self.send(1, button=ref)["text"])
        self.send(1, "/revoke 1")
        self.assertFalse(self.send(2, button=ref))
        self.assertFalse(self.send(2, "/find огурцы"))
        self.vv.assert_not_called()

    def test_automatic_requires_consent_and_can_be_stopped(self):
        self.send(1, "огурцы")
        ref = self.button(self.send(1, "/online"))
        self.vv.assert_not_called()
        self.send(1, button=ref)
        self.send(1, "огурцы")
        self.vv.assert_called_once()
        self.send(1, "/start ignored")
        self.send(1, "помада\nмыло")
        self.send(1, "адрес дома")
        self.send(1, "/offline")
        self.send(1, "лимон")
        self.vv.assert_called_once()

    def test_marketplace_navigation_and_local_comparison_never_call_shops(self):
        reply = self.send(1, "/market тушь")
        self.assertEqual(len(reply["reply_markup"]["inline_keyboard"][0]), 3)
        self.assertIn("★ Ozon", self.send(1, "/compare\nWB 200 + 0\nOzon 100 + 50")["text"])
        self.vv.assert_not_called()
        self.shop.assert_not_called()

    def test_select_one_item_without_sending_the_list(self):
        response = self.send(1, "огурцы, помада")
        self.vv.assert_not_called()
        self.assertIn("проверки", response["text"])
        self.send(1, button=self.button(response))
        self.assertEqual(self.vv.call_args.args[0], "огурцы")
        self.assertEqual(self.shop.call_args.args[0], "огурцы")

    def test_partial_failure_and_beauty(self):
        self.shop.side_effect = TimeoutError
        text = self.send(1, "/find огурцы")["text"]
        self.assertIn("99 ₽/кг", text)
        self.assertIn("Не ответили", text)
        self.send(1, button=self.button(self.send(1, "/beauty")))
        self.assertEqual(self.shop.call_args.args[0], "Тушь для ресниц")
        self.vv.assert_called_once()
