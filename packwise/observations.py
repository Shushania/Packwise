"""Dated city quotes. Never infer stock, address coverage or a checkout tariff."""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from itertools import combinations
from urllib.parse import urlsplit

from .catalog import Product, check, label, number, parse_products
from .repair import Repair, browse, parse_repair, picker, repair_answer
from .search import shopping_list

MOSCOW = timezone(timedelta(hours=3))
UNITS = {"ml": ("мл", 1000, "л"), "g": ("г", 1000, "кг"), "pc": ("шт.", 1, "шт.")}
MAX_AGE = 7


@dataclass(frozen=True)
class Quote:
    store: str
    size: int
    price: int
    day: date
    url: str
    variant: str
    weighed: bool

    def cost(self, need):
        if self.weighed and not need.packs:
            return (self.price * need.quantity + self.size // 2) // self.size
        count = need.quantity if need.packs else (need.quantity + self.size - 1) // self.size
        return count * self.price


@dataclass(frozen=True)
class Observations:
    products: dict[str, Product]
    stores: tuple[str, ...]
    items: dict[str, list[Quote]]
    attribution: str
    repair: Repair | None = None


def checked_url(value):
    url = label(value, 256)
    parsed = urlsplit(url)
    check(parsed.scheme == "https" and parsed.hostname and not parsed.username
          and not parsed.password and not any(c.isspace() for c in url))
    return url


def parse_observations(data, today=None):
    check(data["demo"] is False and data["city"] == "Москва")
    products = parse_products(data)
    stores, items = set(), {key: [] for key in products}
    today = today or datetime.now(MOSCOW).date()
    for row in data["quotes"]:
        key = row["product"]
        check(key in products)
        store = label(row["store"], 32)
        url = checked_url(row["url"])
        day = date.fromisoformat(row["date"])
        check(day <= today)
        if (today - day).days > MAX_AGE:
            continue
        weighed = row.get("weighed", False)
        check(type(weighed) is bool and (not weighed or products[key].unit == "g"))
        check(all(q.store != store for q in items[key]))
        variant = label(row["variant"], 48) if row.get("variant") else ""
        items[key].append(Quote(store, number(row["size"], 1), number(row["price"], 1),
                                day, url, variant, weighed))
        stores.add(store)
    check(len(stores) <= 24)
    repair = None
    if "repair" in data:
        repair = parse_repair(data["repair"], products, items, today, MAX_AGE, checked_url)
    return Observations(products, tuple(sorted(stores)), items, label(data["source"], 120), repair)


def split_fees(text, stores):
    """Optional flat, all-in per-order fees specified by the shopper for this message."""
    lines, fees = [], {}
    for line in text.splitlines():
        if line.casefold().strip().startswith("доставка "):
            match = re.fullmatch(r"доставка\s+(.+?)\s+(\d{1,5}(?:[.,]\d{1,2})?)\s*₽?",
                                 line.strip(), re.I)
            store = next((s for s in stores if match and
                          s.casefold().replace("ё", "е") == match[1].casefold().replace("ё", "е")), None)
            if not store or store in fees:
                raise ValueError("Укажите по одной строке на магазин, например «Доставка Лента 150».")
            fees[store] = int(Decimal(match[2].replace(",", ".")) * 100)
        else:
            lines.append(line)
    return "\n".join(lines), fees


def choices_for(needs, data, fees):
    """For fixed fees each chosen pair has an exact per-item minimum."""
    names = sorted(fees) if fees else data.stores
    plans = []
    for group in [(s,) for s in names] + list(combinations(names, 2)):
        lines = []
        for need in needs:
            choices = [q for q in data.items[need.key] if q.store in group]
            if not choices:
                break
            quote = min(choices, key=lambda q: q.cost(need))
            lines.append((need, quote))
        else:
            if len({q.store for _, q in lines}) == len(group):
                total = sum(q.cost(n) for n, q in lines) + sum(fees.get(s, 0) for s in group)
                plans.append((total, group, lines))
    return sorted(plans, key=lambda p: (p[0], len(p[1]), p[1]))


def line_text(need, quote, product, money):
    unit, scale, base = UNITS[product.unit]
    if quote.weighed:
        amount = need.quantity * quote.size if need.packs else need.quantity
        size = f"≈{amount} {unit}"
    else:
        packs = need.quantity if need.packs else (need.quantity + quote.size - 1) // quote.size
        size = f"{packs} × {quote.size} {unit}"
    rate = money(Decimal(quote.price * scale) / quote.size)
    variant = f" · {quote.variant}" if quote.variant else ""
    return (f"{size} · {money(quote.cost(need))} ({rate}/{base})"
            f"{variant} · {quote.day:%d.%m.%Y}")


def city_answer(data, text, money):
    head = "Москва · цены по городу"
    if text in ("", "/start", "/help"):
        repair_help = ("\n/repair — товары для ремонта. Попробуйте «розетки». "
                       "Тарифы в пределах МКАД считаю автоматически." if data.repair else "")
        return (head + "\nПришлите товар или список до 10 строк. Например\n"
                "Молоко 2,5% 2 л\nДва десятка яиц\nТворог 1 кг\n\n"
                f"/items — товары с датами цен.{repair_help}\n"
                "Если знаете доставку и сборы, добавьте строки с их суммой в рублях\n"
                "Доставка Лента 150\nДоставка Магнит 100\n"
                "Тогда сравню только указанные сети. Адрес не нужен.")
    if not data.stores:
        return "Свежих наблюдений за последние 7 дней нет. Нужна новая выгрузка."
    if data.repair and text.casefold() in ("/repair", "ремонт", "электрика", "товары для ремонта",
                                          "розетки и выключатели", "выключатели и розетки"):
        return browse(data)
    if text == "/items":
        names = [f"• {v.name} · {max(q.day for q in data.items[k]):%d.%m.%Y}"
                 for k, v in data.products.items() if data.items[k]
                 and not (data.repair and k in data.repair.codes)]
        rows = [head, *names[:35], data.attribution] if names else []
        if data.repair:
            rows.extend(["", "/repair · " + browse(data)])
        return "\n".join(rows).strip()
    query, fees = split_fees(text, data.stores)
    if data.repair:
        selection = re.fullmatch(r"/([a-z0-9]{3,24})_(\d{1,7})", query, re.I)
        if selection and selection[1].upper() in data.repair.codes:
            query = f"{selection[1]} {selection[2]} шт"
    try:
        needs = shopping_list(query, data.products)
    except ValueError as exc:
        if data.repair:
            choices = picker(data, query, fees, money)
            if choices:
                return choices
            return f"{exc}\nПродукты — /items · Электрика и артикулы — /repair"
        return f"{exc}\nДоступные товары — /items"
    if data.repair:
        repair_lines = [n for n in needs if n.key in data.repair.codes]
        if repair_lines and len(repair_lines) != len(needs):
            return "Пришлите продукты и товары для ремонта двумя списками. У них разные условия доставки."
        if repair_lines:
            return repair_answer(data, needs, fees, money)
    rows = [head, "Даты у каждой цены. Наличие, скидки и минимальный заказ уточните в магазине."]
    if fees:
        rows.append("Учитываю указанные вами доставку и сборы только в выбранных сетях.")
    else:
        rows.append("Доставка и сборы неизвестны. Сравнение только по товарам.")
    plans = choices_for(needs, data, fees)
    if not plans:
        gaps = [data.products[n.key].name for n in needs if not any(
            not fees or q.store in fees for q in data.items[n.key])]
        return "\n".join(rows + ["Нет полной корзины в одной или двух сетях.",
                                 "Нет цен — " + ", ".join(gaps) if gaps else "Попробуйте сократить список.",
                                 data.attribution])
    total, group, lines = plans[0]
    links = []
    if len(needs) == 1:
        item = data.products[needs[0].key]
        rows.append("\n" + item.name)
        for cost, (store,), pair in plans[:8]:
            need, quote = pair[0]
            line = line_text(need, quote, item, money)
            extra = f" + {money(fees[store])} = {money(cost)}" if fees else ""
            rows.append(f"{'•' if cost != total else '★'} {store} · {line}{extra}")
            links.append(quote.url)
        if len(plans) == 1:
            rows.append("Есть цена только одной сети.")
    else:
        tag = "С вашими тарифами" if fees else "За товары"
        rows.append(f"\n{tag} ≈ {money(total)}")
        for store in group:
            assigned = [(n, q) for n, q in lines if q.store == store]
            subtotal = sum(q.cost(n) for n, q in assigned)
            extra = f" + {money(fees[store])} за доставку и сборы" if fees else ""
            rows.append(f"{store} · {money(subtotal)}{extra}")
            for need, quote in assigned:
                item = data.products[need.key]
                rows.append(f"• {item.name} · {line_text(need, quote, item, money)}")
                links.append(quote.url)
        single = next((p for p in plans if len(p[1]) == 1), None)
        if len(group) == 2 and single:
            delta = money(single[0] - total)
            rows.append(f"Один магазин · {single[1][0]} ≈ {money(single[0])}. Разница {delta}.")
            if not fees:
                rows.append(f"Разделение выгодно, если разница в доставке и сборах меньше {delta}.")
        elif len(group) == 2:
            rows.append("Не нашлось одной сети с ценами на весь список.")
    rows.append("\n" + data.attribution)
    body = "\n".join(rows)
    sources = "\n".join(dict.fromkeys(links))
    if len((body + sources).encode("utf-16-le")) < 7950:
        return body + "\n" + sources
    return body + "\nПришлите одну позицию для ссылок."
