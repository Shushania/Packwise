"""Opt-in product lookup and marketplace navigation for the private bot."""
import re
import secrets
import time
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from urllib.parse import quote

from .observations import MOSCOW
from .providers import BEAUTY, VV, belorika, tokens, vkusvill
from .search import list_lines
from .service import money


MARKETS = (
    ("Ozon", "https://www.ozon.ru/search/?text="),
    ("Wildberries", "https://www.wildberries.ru/catalog/0/search.aspx?search="),
    ("Яндекс Маркет", "https://market.yandex.ru/search?text="),
)
HELP = ("\n\nПоиск за пределами списка\n/find кефир — цены в магазинах"
        "\n/food — продукты"
        "\n/beauty — косметика\n/market тушь — открыть маркетплейсы"
        "\n/compare — сравнить свои цены с доставкой"
        "\n/online — автопоиск · /offline — отключить"
        "\nВ поиск уходит название товара. Не пишите адрес или контакты.")
CONSENT = ("При поиске название товара получают ВкусВилл и Белорика. "
           "Телеграм-аккаунт и историю им не передаю.")
USAGE = ("Укажите короткое название товара без ссылок, контактов и адреса. "
         "Например, /find кефир или /market тушь для ресниц.")
LINK_NOTE = "Маркетплейсы откроются с вашим запросом. Цены смотрите на самих площадках."
COMPARE = ("Пришлите цены на один и тот же товар и количество. "
           "После плюса укажите доставку и сборы в рублях, для бесплатной — 0. Пример\n"
           "/compare\nOzon 850 + 150\nWB 920 + 0\nМаркет 880 + 60")
OUTLETS = {"ozon": "Ozon", "озон": "Ozon", "wildberries": "Wildberries", "wb": "Wildberries",
           "вб": "Wildberries", "маркет": "Яндекс Маркет", "яндекс маркет": "Яндекс Маркет"}
BEAUTY_MENU = ("Тушь для ресниц", "Шампунь", "Помада", "Крем для рук")
FOOD_MENU = ("Яблоки", "Огурцы", "Кефир", "Хлеб", "Сыр", "Вода")
PRIVATE = re.compile(
    r"(?i)\b(?:адрес|улиц[аеуы]|ул|дом|кв|квартира|подъезд|телефон|код|паспорт|пароль|токен|"
    r"доставка|карта|email|token|password|https?|www|start|invite)\b|[a-zа-я]\.[a-zа-я]{2,}")


@dataclass(frozen=True)
class Reply:
    text: str
    keyboard: tuple = ()


def product_name(text):
    """Only build requests for short, single-product phrases."""
    if not text or len(text) > 110 or len(list_lines(text)) != 1 or "\n" in text:
        return None
    text = " ".join(text.strip(" ?!").split())
    if (not re.fullmatch(r"[а-яёa-z0-9 %.,№'’&()+-]{2,80}", text, re.I)
            or PRIVATE.search(text) or len(re.findall(r"\d", text)) >= 10
            or not re.search(r"[а-яёa-z]{2}", text, re.I) or len(text.split()) > 10):
        return None
    text = re.sub(r"(?i)^(?:где |сколько |сейчас |выгоднее |дешевле |купить |заказать |"
                  r"цена |стоит |найди |покажи |найти |на )+", "", text).strip()
    return text if tokens(text) else None


def markets(term):
    return [{"text": title, "url": base + quote(term, safe="")} for title, base in MARKETS]


def compare(text):
    """Local comparison of prices and explicit fees entered by the shopper."""
    lines = text.splitlines()
    if not 2 <= len(lines) <= 3:
        return Reply(COMPARE)
    prices = {}
    amount = r"(\d{1,7}(?:[.,]\d{1,2})?)\s*₽?"
    for line in lines:
        match = re.fullmatch(r"([а-яa-z ]+?)\s+" + amount + r"\s*\+\s*" + amount, line.casefold().strip())
        name = OUTLETS.get(match[1]) if match else None
        if not name or name in prices:
            return Reply(COMPARE)
        cost, fee = (int(Decimal(s.replace(",", ".")) * 100) for s in match.groups()[1:])
        if not cost:
            return Reply(COMPARE)
        prices[name] = cost + fee
    order = sorted(prices, key=prices.get)
    best = prices[order[0]]
    rows = ["По вашим ценам · с доставкой и сборами"]
    for name in order:
        diff = prices[name] - best
        rows.append(f"{'★' if not diff else '•'} {name} · {money(prices[name])}" +
                    (f" (+{money(diff)})" if diff else ""))
    return Reply("\n".join(rows))


class Directory:
    """Bounded transient cache of public product cards only."""

    def __init__(self, sources=None):
        self.sources = sources or {VV: vkusvill, BEAUTY: belorika}
        self.pool = ThreadPoolExecutor(max_workers=4)
        self.cache = OrderedDict()
        self.calls = deque()

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)

    def prune(self, now):
        for key in list(self.cache):
            if self.cache[key][0] <= now:
                del self.cache[key]
        while self.calls and self.calls[0] <= now - 60:
            self.calls.popleft()

    def find(self, term, beauty=False):
        sources = [BEAUTY] if beauty else list(self.sources)
        now = time.monotonic()
        self.prune(now)
        key = (term, beauty)
        if key in self.cache:
            return self.cache[key][1]
        if len(self.calls) >= 20:
            return "Пока слишком много запросов. Попробуйте через минуту."
        self.calls.append(now)
        deadline = now + 6
        jobs = {store: self.pool.submit(self.sources[store], term, deadline) for store in sources}
        done, pending = wait(jobs.values(), timeout=6)
        for job in pending:
            job.cancel()
        results, failed = [], []
        for store, job in jobs.items():
            if job not in done or job.cancelled() or job.exception() is not None:
                failed.append(store)
            else:
                results.extend(job.result())
        stamp = datetime.now(MOSCOW).strftime("%d.%m.%Y %H:%M")
        lines = [f"Поиск · {term} · {stamp} МСК"]
        if results:
            lines.append("Разные варианты по ценам каталогов. Доставка и наличие по адресу не проверены.")
            if any(item.store == VV for item in results):
                lines.append("ВкусВилл показывает общий каталог без привязки к адресу.")
            seen = set()
            limit = 3 if len({x.store for x in results}) > 1 else 5
            for store in sources:
                choices = sorted((i for i in results if i.store == store), key=lambda i: i.cents)
                count = 0
                for item in choices:
                    line = f"\n{store} · {money(item.cents)}/{item.unit}\n{item.title}\n{item.url}"
                    if item.url in seen or len(("\n".join(lines) + line).encode("utf-16-le")) > 6850:
                        continue
                    seen.add(item.url)
                    lines.append(line)
                    count += 1
                    if count >= limit:
                        break
        elif len(failed) < len(sources):
            lines.append("В полученной выдаче нет совпадений с проверяемой ценой. Попробуйте короче.")
        if failed:
            lines.append("Не ответили или изменили формат — " + ", ".join(failed) + ".")
        lines.append("\n" + LINK_NOTE + " Сравнить свои цены — /compare.")
        response = "\n".join(lines)
        if not failed and results:
            self.cache[key] = (time.monotonic() + 120, response)
            if len(self.cache) > 64:
                self.cache.popitem(last=False)
        return response


class Online:
    """All buttons are scoped to one registered account and its current grant."""

    def __init__(self, directory=None):
        self.directory = directory or Directory()
        self.pending = OrderedDict()
        self.automatic = set()

    def button(self, member, title, action, term=""):
        now = time.monotonic()
        self.prune(now)
        ref = "pw_" + secrets.token_urlsafe(12)
        self.pending[ref] = (now + 300, member, action, term)
        if len(self.pending) > 160:
            self.pending.popitem(last=False)
        return {"text": title, "callback_data": ref}

    def prune(self, now):
        self.directory.prune(now)
        while self.pending and next(iter(self.pending.values()))[0] <= now:
            self.pending.popitem(last=False)

    def forget(self, member):
        self.automatic.discard(member)
        for ref, entry in list(self.pending.items()):
            if entry[1] == member:
                del self.pending[ref]

    def lookup(self, term, beauty=False):
        return Reply(self.directory.find(term, beauty), (markets(term),))

    def click(self, member, ref):
        self.prune(time.monotonic())
        entry = self.pending.get(ref)
        if not entry or entry[1] != member:
            return Reply("Кнопка устарела. Пришлите название ещё раз.")
        _, _, action, term = entry
        if action == "enable":
            self.automatic.add(member)
            del self.pending[ref]
            return Reply("Автопоиск включён для новых товаров до перезапуска бота. Отключить — /offline.")
        return self.lookup(term, action == "beauty")

    def respond(self, member, text, local):
        parts = text.split(maxsplit=1)
        command = parts[0].casefold() if parts else ""
        value = parts[1] if len(parts) == 2 else ""
        if command == "/compare":
            return compare(value)
        if command == "/items":
            return Reply("Это сохранённые позиции для расчёта корзины. "
                         "Другие товары тоже можно искать.\n/food · /find огурцы · /beauty · /market кофе\n\n" + local)
        if command == "/offline":
            self.forget(member)
            return Reply("Автопоиск выключен. Для разовой проверки используйте /find и название.")
        if command == "/online":
            enabled = member in self.automatic
            if enabled:
                return Reply("Автопоиск уже включён до перезапуска. Отключить — /offline.")
            return Reply(CONSENT + " Автопоиск сработает для одного товара без локальной цены "
                         "и останется включён до перезапуска. /offline — выключить.",
                         ([self.button(member, "Включить автопоиск", "enable")],))
        if text.casefold() in ("/beauty", "косметика"):
            choices = [self.button(member, t, "beauty", t) for t in BEAUTY_MENU]
            return Reply("Косметика · Белорика\nНажмите кнопку или напишите /beauty и название. "
                         "Запрос получит магазин. Например, /beauty помада.",
                         (choices[:2], choices[2:]))
        if text.casefold() in ("/food", "продукты"):
            choices = [self.button(member, t, "find", t) for t in FOOD_MENU]
            return Reply("Продукты · нажмите кнопку или отправьте /find и название. "
                         "Например, /find авокадо.\n" + CONSENT,
                         (choices[:2], choices[2:4], choices[4:]))
        if text.casefold() in ("маркетплейсы", "/market"):
            return Reply("Введите /market и название, например /market тушь для ресниц. "
                         "Открою поиск Ozon, Wildberries и Яндекс Маркета. "
                         "Сравнить цены, которые видите с учётом своих скидок, — /compare.")
        if command in ("/market", "/find", "/beauty", "/food"):
            term = product_name(value)
            if not term:
                return Reply(USAGE)
            if command == "/market":
                return Reply(f"Поиск · {term}\n{LINK_NOTE}\nСравнить свои цены с доставкой — /compare.",
                             (markets(term),))
            return self.lookup(term, command == "/beauty")
        if text.startswith("/") or not text:
            return Reply(local + (HELP if command in ("/help", "/start") else ""))
        missing = ("Нет совпадения в каталоге." in local or local.startswith((
            "Каталог недоступен", "Свежих наблюдений", "Нет свежей цены")) or "\nНет цен — " in local)
        lines = list_lines(text)
        if missing and 2 <= len(lines) <= 10:
            terms = [product_name(line) for line in lines]
            if all(terms):
                buttons = tuple([self.button(member, t[:48], "find", t)] for t in dict.fromkeys(terms))
                return Reply("Сумму всей корзины пока подтвердить нельзя. "
                             "Выберите товар для отдельной проверки. " + CONSENT, buttons)
        term = product_name(text)
        if not term or text.casefold() in ("ремонт", "электрика", "товары для ремонта", "розетки и выключатели"):
            return Reply(local)
        if missing and member in self.automatic:
            return self.lookup(term)
        if missing:
            local = (f"«{term}» · нет готового сравнения.\nПроверить цену в магазинах? "
                     f"{CONSENT}\n/online — включить автопоиск.\n\n{LINK_NOTE}")
        label = "Проверить цены" if missing else "Ещё цены · ВкусВилл и Белорика"
        return Reply(local, ([self.button(member, label, "find", term)], markets(term)))
