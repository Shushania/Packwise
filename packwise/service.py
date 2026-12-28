"""Plain text responses shared by Telegram, Elay and the command line."""
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction

from .catalog import load
from .observations import Observations, city_answer
from .optimizer import optimize, select
from .search import shopping_list

EXAMPLE = "Молоко 2,5% 2 л\nЯйца 20 шт.\nТворог 1 кг\nКуриное филе 2 кг"
HELP = ("Пришлите один товар или до 10 строк. Например\n" + EXAMPLE +
        "\nКоличество — в г, кг, мл, л, шт. или x2 для двух упаковок. "
        "Можно словами — два десятка яиц, килограмм творога. "
        "Без количества сравню по одной упаковке. /items — каталог.\n"
        "Адрес и личные данные не нужны. Ничего не заказываю.")
UNIT = {"pc": "шт.", "ml": "мл", "g": "г"}
BASE = {"pc": (1, "шт."), "ml": (1000, "л"), "g": (1000, "кг")}


def money(cents):
    value = (Decimal(cents) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return str(value).removesuffix(".00").replace(".", ",") + " ₽"


def terms(store, subtotal=None):
    if store.minimum is None:
        return "минимум неизвестен"
    if subtotal is not None and subtotal < store.minimum:
        return f"минимум {money(store.minimum)}, не хватает {money(store.minimum - subtotal)}"
    amount = store.shipping(subtotal) if subtotal is not None else None
    if subtotal is not None and amount is not None:
        return f"доставка и сборы {money(amount)}, всего {money(subtotal + amount)}"
    if store.delivery is None or store.fee is None:
        return "доставка или сборы неизвестны"
    return f"минимум {money(store.minimum)}, доставка и сборы от {money(store.fee if store.free_from is not None else store.delivery + store.fee)}"


def compare(need, catalog):
    item = catalog.products[need.key]
    scale, label = BASE[item.unit]
    rows = [item.name]
    rates = []
    for store in catalog.stores:
        offer = store.offers.get(need.key)
        line = select(need, store)
        if not offer:
            rows.append(f"{store.name} · нет предложения")
            continue
        if not line:
            rows.append(f"{store.name} · недостаточно в наличии ({offer.stock} уп.)")
            continue
        rate = Fraction(offer.price * scale, offer.size)
        rates.append((rate, store.name))
        price = money(Decimal(rate.numerator) / rate.denominator)
        amount = f"{offer.size} {UNIT[item.unit]}"
        rows.append(f"{store.name} · {amount} за {money(offer.price)} · {price}/{label}"
                    f"\nВ наличии · {line.packs} уп. на {money(line.total)}, {terms(store, line.total)}")
        if offer.url:
            rows.append(offer.url)
    if len(rates) == 2:
        low, high = sorted(rates)
        if low[0] == high[0]:
            rows.append("Цена за единицу совпадает.")
        else:
            diff = (high[0] - low[0]) * 100 / high[0]
            rounded = (Decimal(diff.numerator) / diff.denominator).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP)
            percent = str(rounded).replace(".", ",") if rounded else "менее чем 0,01"
            rows.append(f"За единицу дешевле в «{low[1]}» на {percent}% до доставки.")
    return rows


def render(catalog, text):
    if isinstance(catalog, Observations):
        return city_answer(catalog, text, money)
    if catalog.observed is None:
        header = "ДЕМО · вымышленные цены и магазины"
    else:
        header = f"Проверено {catalog.observed:%d.%m.%Y %H:%M %z} · обычные цены"
    rows = [header, catalog.zone]
    if text in ("/start", "/help", ""):
        return "\n".join(rows + [HELP])
    if text == "/items":
        names = [p.name for p in catalog.products.values()]
        return "\n".join(rows + names[:40] + (["…"] if len(names) > 40 else []))
    needs = shopping_list(text, catalog.products)
    plans, missing = optimize(needs, catalog.stores)
    if len(needs) == 1:
        rows.extend(compare(needs[0], catalog))
    if missing:
        rows.append("Недостаточно в наличии — " + ", ".join(catalog.products[k].name for k in missing))
        rows.append("Полный список собрать нельзя.")
        return "\n".join(rows)
    if len(needs) > 1:
        for store in catalog.stores:
            absent = [catalog.products[n.key].name for n in needs if not select(n, store)]
            if absent:
                rows.append(f"{store.name} · не хватает " + ", ".join(absent))
    if not plans:
        rows.append("Нет подтверждённого варианта доставки для всего списка.")
        if len(needs) > 1:
            rows.extend(f"{s.name} · {terms(s)}" for s in catalog.stores)
        return "\n".join(rows)
    winner = plans[0]
    single = next((p for p in plans if len(p.orders) == 1), None)
    if any(None in (s.minimum, s.delivery, s.fee) for s in catalog.stores):
        rows.append("Часть тарифов неизвестна. Сравнение ограничено полными расчётами.")
    rows.append(f"\nС доставкой · {money(winner.total)}")
    links = []
    for order in winner.orders:
        store = catalog.stores[order.index]
        rows.append(f"{store.name} · товары {money(order.subtotal)} + доставка и сборы {money(order.shipping)}")
        for line in order.lines:
            item = catalog.products[line.need.key]
            unit = UNIT[item.unit]
            desc = f"{line.packs} × {line.offer.size} {unit}"
            excess = line.packs * line.offer.size - line.need.quantity
            if excess and not line.need.packs:
                desc += f", запас {excess} {unit}"
            rows.append(f"• {item.name} · {desc} · {money(line.total)}")
            if line.offer.url and len(needs) > 1:
                links.append(f"[{len(links)+1}] {line.offer.url}")
    if len(winner.orders) == 2:
        if single:
            name = catalog.stores[single.orders[0].index].name
            rows.append(f"В одном магазине «{name}» · {money(single.total)}. "
                        f"Разделив, сэкономите {money(single.total - winner.total)}.")
        else:
            rows.append("Нет подтверждённой полной корзины в одной сети.")
    elif len(needs) > 1:
        split = next((p for p in plans if len(p.orders) == 2), None)
        if split:
            rows.append(f"В двух магазинах · {money(split.total)}. Делить заказ невыгодно.")
    body = "\n".join(rows)
    if links:
        sources = "\n".join(links)
        body += "\n" + (sources if len((body + sources).encode("utf-16-le")) < 7800 else
                        "Для прямых ссылок отправьте товары по одному.")
    return body


def answer(query, path=None):
    try:
        if len(query) > 1200:
            raise ValueError("Сократите запрос до 1200 символов.")
        text = render(load(path), query.strip())
    except ValueError as exc:
        text = str(exc)
    if len(text.encode("utf-16-le")) > 8192:
        return "Ответ слишком длинный. Разделите список на два запроса."
    return text
