"""Conservative name and amount matching for Russian shopping lists."""
import re
from dataclasses import dataclass
from decimal import Decimal

from .ru_numbers import CARDINALS

UNITS = {
    "ml": ("мл", "ml"), "l": ("л", "литр", "литра", "литров", "l"),
    "g": ("г", "гр", "грамм", "грамма", "граммов", "g"),
    "kg": ("кг", "килограмм", "килограмма", "килограммов", "kg"),
    "pc": ("шт", "штук", "штуки", "штука", "pcs", "pc"),
    "pack": ("уп", "упаковки", "пачки", "упаковок", "пачек", "упаковка", "пачка", "packs"),
    "ten": ("десяток", "десятка", "десятков"),
}
TYPES = {word: kind for kind, words in UNITS.items() for word in words}
AMOUNT = re.compile(r"(?<!\w)(\d+(?:[.,]\d+)?)\s*(" + "|".join(TYPES) + r")\b")
COUNTABLE = (r"яиц|яйца|яйцо|подгузников|капсул|таблеток|"
             r"(?:(?:двойн|одинарн|бел)(?:ая|ые|ых|ую)\s+)*(?:розетк[аиу]|розеток)|"
             r"выключател(?:ь|я|ей)|рамк[аиу]|рамок")
WRITTEN = re.compile(
    r"\b(?:(?:" + "|".join(CARDINALS) + r")\s+){1,3}(?=(?:" +
    "|".join(TYPES) + "|" + COUNTABLE + r")\b)"
)
IGNORE = set("где найти мне купить выгоднее стоит цена дешевле сколько сейчас заказать для "
             "нужно нужен нужна нужны в по и пожалуйста покажи сравни цены на взять "
             "каком магазине почем че where how much buy cheapest is cheaper".split())


@dataclass(frozen=True)
class Need:
    key: str
    quantity: int
    packs: bool


def words(text):
    text = re.sub(r"(?<=\d),(?=\d)", ".", text.casefold().replace("ё", "е"))
    text = re.sub(r"(?<=\d)\s+%", "%", text)
    return set(re.findall(r"\d+(?:\.\d+)?%|[\w]+(?:\.\d+)?", text)) - IGNORE


def written_quantity(match):
    """Only expand cardinals immediately before a supported quantity or countable."""
    parts = [CARDINALS[word] for word in match[0].split()]
    # A hundred may be followed by tens or teens, tens by a single digit.
    for left, right in zip(parts, parts[1:]):
        if not (left >= 100 and 0 < right < 100 or 20 <= left < 100 and 0 < right < 10):
            raise ValueError("Уточните число или запишите его цифрами.")
    return f"{sum(parts)} "


def match_line(line, products):
    """Keep distinct candidates for a picker without silently choosing one."""
    line = WRITTEN.sub(written_quantity, line.casefold().replace("ё", "е"))
    line = re.sub(r"(?<!\w)(\d+)\s+(?=(?:" + COUNTABLE + r")\b)", r"\1 шт ", line)
    if not AMOUNT.search(line):
        line = re.sub(r"\b(десяток|килограмм|литр|пачка|упаковка)\b", r"1 \1", line)
    quantities = AMOUNT.findall(line)
    count = re.search(r"(?:^|\s)[xх×*]\s*([0-9]+)\s*$", line)
    if len(quantities) + bool(count) > 1 or re.search(r"[-−]\s*\d", line):
        raise ValueError("Укажите одно положительное количество на строку.")
    amount, kind = 1, "pack"
    if quantities:
        value, spelling = quantities[0]
        kind = TYPES[spelling]
        value = Decimal(value.replace(",", "."))
        if kind in ("l", "kg"):
            value *= 1000
            kind = "ml" if kind == "l" else "g"
        elif kind == "ten":
            value *= 10
            kind = "pc"
        if value != int(value):
            raise ValueError("Нужны целые граммы, миллилитры или штуки.")
        amount = int(value)
        line = AMOUNT.sub(" ", line)
    elif count:
        amount = int(count[1])
        line = line[:count.start()]
    if not 1 <= amount <= 1_000_000:
        raise ValueError("Проверьте количество.")
    tokens = words(line)
    choices = [key for key, item in products.items()
               if tokens and tokens <= words(" ".join((item.name, *item.aliases)))]
    if not choices:
        raise ValueError("Нет совпадения в каталоге.")
    matches = [Need(k, amount, kind == "pack") for k in choices
               if kind in ("pack", products[k].unit)]
    if not matches:
        raise ValueError("Единица не подходит к товару.")
    return matches


def parse_line(line, products):
    matches = match_line(line, products)
    if len(matches) > 1:
        names = " / ".join(products[n.key].name for n in matches[:3])
        raise ValueError(f"Уточните вариант — {names}.")
    return matches[0]


def list_lines(text):
    return [s.strip() for s in re.split(r"[\n;]+|(?<!\d),|,(?!\d)", text) if s.strip()]


def shopping_list(text, products):
    lines = list_lines(text)
    if not 1 <= len(lines) <= 10 or len(text) > 1200:
        raise ValueError("Пришлите от 1 до 10 строк, до 1200 символов.")
    needs, problems = {}, []
    for i, line in enumerate(lines, 1):
        try:
            need = parse_line(line, products)
            previous = needs.get(need.key)
            if previous:
                if previous.packs != need.packs:
                    raise ValueError("Объедините повторы в одной единице.")
                need = Need(need.key, need.quantity + previous.quantity, need.packs)
            needs[need.key] = need
        except ValueError as exc:
            problems.append(f"Строка {i} ({line[:40]}) — {exc}")
    if problems:
        raise ValueError("\n".join(problems) + "\nВесь список пока не посчитан.")
    return list(needs.values())
