"""One immutable, operator-supplied snapshot for a single delivery zone."""
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Product:
    name: str
    unit: str
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class Offer:
    size: int
    price: int
    stock: int
    url: str


@dataclass(frozen=True)
class Store:
    name: str
    minimum: int | None
    delivery: int | None
    free_from: int | None
    fee: int | None
    offers: dict[str, Offer]

    def shipping(self, subtotal):
        if self.minimum is None or subtotal < self.minimum or self.fee is None:
            return None
        if self.free_from is not None and subtotal >= self.free_from:
            return self.fee
        return None if self.delivery is None else self.delivery + self.fee


@dataclass(frozen=True)
class Catalog:
    zone: str
    observed: datetime | None
    expires: datetime | None
    products: dict[str, Product]
    stores: tuple[Store, Store]


def check(value):
    if not value:
        raise ValueError("Invalid price snapshot")


def label(value, limit=60):
    check(isinstance(value, str) and value.strip() and value.isprintable() and len(value) <= limit)
    return value


def number(value, minimum=0):
    check(type(value) is int and minimum <= value <= 100_000_000)
    return value


def parse_store(row, products, demo):
    """Adapter boundary. Only unconditional, verified prices belong in this input."""
    offers = {}
    for key, fields in row["offers"].items():
        check(key in products and isinstance(fields, list) and len(fields) == (3 if demo else 4))
        size, price, stock = fields[:3]
        url = ""
        if not demo:
            url = label(fields[3], 256)
            parsed = urlsplit(url)
            check(parsed.scheme == "https" and parsed.hostname and not parsed.username
                  and not parsed.password and not any(c.isspace() for c in url))
        offers[key] = Offer(number(size, 1), number(price, 1), number(stock), url)
    terms = [row[k] for k in ("minimum", "delivery", "free_from", "fee")]
    return Store(label(row["name"], 32), *(number(v) if v is not None else None for v in terms), offers)


def parse_products(data):
    products = {}
    for key, fields in data["products"].items():
        check(isinstance(fields, list) and len(fields) >= 2)
        name, unit, *aliases = fields
        check(unit in ("pc", "g", "ml"))
        products[label(key)] = Product(label(name), unit, tuple(map(label, aliases)))
    check(products)
    return products


def parse(data, *, demo=False, now=None):
    check(data["demo"] is demo)
    observed = expires = None
    if not demo:
        observed, expires = (datetime.fromisoformat(data[k]) for k in ("observed", "expires"))
        check(observed.tzinfo and expires.tzinfo and
              observed <= (now or datetime.now(timezone.utc)) < expires <= observed + timedelta(hours=1))
    products = parse_products(data)
    check(products and isinstance(data["stores"], list) and len(data["stores"]) == 2)
    a, b = [parse_store(row, products, demo) for row in data["stores"]]
    check(a.name != b.name)
    return Catalog(label(data["zone"]), observed, expires, products, (a, b))


def load(path=None):
    demo = path is None
    file = Path(__file__).resolve().parents[1] / "examples/demo.json" if demo else Path(path)
    try:
        with file.open("rb") as stream:
            raw = stream.read(2_000_001)
        check(len(raw) <= 2_000_000)
        data = json.loads(raw)
        if not demo and data.get("mode") == "observations":
            from .observations import parse_observations
            return parse_observations(data)
        return parse(data, demo=demo)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        raise ValueError("Каталог недоступен или устарел. Цены не сравниваю.") from None
