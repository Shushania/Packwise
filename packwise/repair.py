"""Dated piece prices for exact manufacturer codes and Moscow delivery estimates."""
import re
from dataclasses import dataclass
from datetime import date
from itertools import product

from .catalog import check, number
from .search import list_lines, match_line


@dataclass(frozen=True)
class Tariff:
    minimum: int
    tiers: tuple[tuple[int, int], ...]
    day: date
    url: str

    def shipping(self, subtotal, override=None):
        if subtotal < self.minimum:
            return None
        if override is not None:
            return override
        return next(fee for threshold, fee in reversed(self.tiers) if subtotal >= threshold)


@dataclass(frozen=True)
class Repair:
    codes: tuple[str, ...]
    tariffs: dict[str, Tariff]


def parse_repair(section, products, items, today, max_age, checked_url):
    codes = tuple(section["codes"])
    check(1 <= len(codes) <= 35 and len(set(codes)) == len(codes))
    tariffs = {}
    for store, row in section["delivery"].items():
        minimum = number(row["minimum"])
        tiers = tuple((number(t), number(fee)) for t, fee in row["tiers"])
        check(tiers and tiers[0][0] == minimum)
        check(all(a[0] < b[0] for a, b in zip(tiers, tiers[1:])))
        day = date.fromisoformat(row["date"])
        check(day <= today)
        if (today - day).days <= max_age:
            tariffs[store] = Tariff(minimum, tiers, day, checked_url(row["url"]))
    check(1 <= len(section["delivery"]) <= 2)
    for code in codes:
        check(re.fullmatch(r"[A-Z0-9]{3,24}", code) and code in products)
        check(products[code].unit == "pc" and code in products[code].aliases)
        for quote in items[code]:
            check(quote.size == 1 and quote.store in section["delivery"])
    return Repair(codes, tariffs)


def browse(data):
    rows = ["Ремонт · Москва", "Выберите артикул или пришлите название и количество."]
    for code in data.repair.codes:
        offers = data.items[code]
        if offers:
            day = max(q.day for q in offers)
            rows.append(f"• {data.products[code].name} · {day:%d.%m.%Y}\n/{code.lower()}")
    if len(rows) == 2:
        return "Ремонт · свежих цен пока нет."
    return "\n".join(rows + ["\nМожно списком, например «Двойная розетка 3 шт, выключатель 2 шт»."])


def delivery(data, store, subtotal, fees):
    tariff = data.repair.tariffs.get(store)
    if not tariff:
        return None
    return tariff.shipping(subtotal, fees.get(store))


def best_orders(data, needs, fees):
    """Keep the cheapest assignment for each set of shops, including delivery."""
    options = [[q for q in data.items[n.key] if not fees or q.store in fees] for n in needs]
    best = {}
    for assignment in product(*options):
        orders = {}
        for need, quote in zip(needs, assignment):
            orders.setdefault(quote.store, []).append((need, quote))
        total = 0
        for store, lines in orders.items():
            subtotal = sum(q.cost(n) for n, q in lines)
            fee = delivery(data, store, subtotal, fees)
            if fee is None:
                break
            total += subtotal + fee
        else:
            key = tuple(sorted(orders))
            if key not in best or total < best[key][0]:
                best[key] = (total, orders)
    return sorted(best.values(), key=lambda plan: (plan[0], len(plan[1])))


def compare_model(data, need, fees, money, *, compact=False):
    rows = [f"\n{data.products[need.key].name} · {need.quantity} шт."]
    if compact:
        suffix = f"_{need.quantity}" if need.quantity != 1 else ""
        rows.append(f"/{need.key.lower()}{suffix}")
    else:
        rows.append(need.key)
    offers = [q for q in data.items[need.key] if not fees or q.store in fees]
    if not offers:
        return rows + ["Нет свежей цены в выбранных магазинах."]
    options = []
    for quote in offers:
        subtotal = quote.cost(need)
        fee = delivery(data, quote.store, subtotal, fees)
        tariff = data.repair.tariffs.get(quote.store)
        if fee is None:
            note = f"минимум {money(tariff.minimum)}" if tariff else "тариф устарел"
            total = None
        else:
            total = subtotal + fee
            note = f"доставка {money(fee)} → {money(total)}"
        if compact:
            summary = f"≈ {money(total)} с доставкой" if total is not None else note
            line = f"{quote.store} · {money(quote.price)}/шт. · {summary} · {quote.day:%d.%m}"
        else:
            line = f"{quote.store} · {money(quote.price)}/шт. · {quote.day:%d.%m.%Y}\n{note}"
        options.append((total, line, quote.url))
    valid = [total for total, _, _ in options if total is not None]
    for total, line, url in sorted(options, key=lambda x: (x[0] is None, x[0] or 0)):
        mark = "★" if valid and total == min(valid) else "•"
        rows.append(f"{mark} {line}")
        if not compact:
            rows.append(url)
    return rows


def repair_answer(data, needs, fees, money):
    head = "Ремонт · Москва · доставка в пределах МКАД"
    rows = [head, "Оценка по карточкам магазинов. Наличие и итог уточните при заказе."]
    if fees:
        rows.append("Только выбранные магазины с вашей стоимостью доставки и сборов.")
    if len(needs) == 1:
        rows.extend(compare_model(data, needs[0], fees, money))
    else:
        plans = best_orders(data, needs, fees)
        if not plans:
            rows.append("Нет полной корзины с подтверждённым тарифом. Проверьте цены и минимумы.")
        else:
            total, orders = plans[0]
            rows.append(f"С доставкой ≈ {money(total)}")
            for store, lines in orders.items():
                subtotal = sum(q.cost(n) for n, q in lines)
                fee = delivery(data, store, subtotal, fees)
                rows.append(f"\n{store} · {money(subtotal)} + доставка {money(fee)}")
                for n, q in lines:
                    rows.append(f"• {data.products[n.key].name} · {n.key} · {q.day:%d.%m.%Y}"
                                f"\n{n.quantity} × {money(q.price)} = {money(q.cost(n))}")
            alternative = next((p for p in plans if len(p[1]) != len(orders)), None)
            if alternative:
                tag = "Один магазин" if len(orders) == 2 else "Два магазина"
                rows.append(f"{tag} ≈ {money(alternative[0])}. Разница {money(alternative[0]-total)}.")
            links = [f"{n.key} · {q.url}" for lines in orders.values() for n, q in lines]
            if len("\n".join(rows + links).encode("utf-16-le")) < 5800:
                rows.extend(links)
            else:
                rows.append("Для ссылок пришлите артикулы по отдельности.")
    return finish(data, rows, fees, money)


def finish(data, rows, fees, money):
    for store, tariff in data.repair.tariffs.items():
        if fees and store not in fees:
            continue
        minimum = f" · минимум {money(tariff.minimum)}" if tariff.minimum else ""
        rows.append(f"\n{store} · условия {tariff.day:%d.%m.%Y}{minimum}\n{tariff.url}")
    return "\n".join(rows)


def picker(data, query, fees, money):
    """An ambiguous single request shows options, never a combined order."""
    if len(list_lines(query)) != 1:
        return None
    try:
        options = match_line(query, data.products)
    except ValueError:
        return None
    if len(options) < 2 or not all(n.key in data.repair.codes for n in options):
        return None
    rows = ["Ремонт · Москва · доставка в пределах МКАД",
            "Какой вариант нужен? Нажмите на артикул для ссылок и расчёта."]
    if fees:
        rows.append("Ваши тарифы действуют только в этом сообщении.")
    for need in options[:3]:
        rows.extend(compare_model(data, need, fees, money, compact=True))
    if len(options) > 3:
        rows.append("Другие варианты — /repair.")
    rows.append("\nЦены и наличие уточните при заказе. Все товары для ремонта — /repair.")
    return "\n".join(rows)
