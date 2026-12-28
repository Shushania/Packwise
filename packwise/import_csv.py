"""Convert two authorized store exports into the local catalogue contract."""
import argparse
import csv
import json
import os
import re
import tempfile
from pathlib import Path

from .catalog import check, parse

COLUMNS = ["product", "size", "price", "stock", "url"]
RUB = r"(?:₽|руб\.?|р\.|RUB)"
VALUE = r"(?:[0-9]+|[0-9]{1,3}(?: [0-9]{3})+)(?:[,.][0-9]{1,2})?"
SINGLE_PRICE = re.compile(rf"(?:{RUB} *{VALUE}|{VALUE} *{RUB})", re.IGNORECASE)


def kopecks(text):
    from price_parser import Price

    value = " ".join(text.split())
    check(len(value) <= 48 and SINGLE_PRICE.fullmatch(value))
    amount = Price.fromstring(value).amount
    check(amount is not None and 0 < amount <= 1_000_000 and amount * 100 == int(amount * 100))
    return int(amount * 100)


def offers_from_csv(file):
    rows = csv.DictReader(file, delimiter=";")
    check(rows.fieldnames == COLUMNS)
    offers = {}
    for row in rows:
        key = row["product"]
        check(None not in row and all(row.values()) and key not in offers)
        check(row["stock"].isdecimal() and row["size"].isdecimal())
        offers[key] = [int(row["size"]), kopecks(row["price"]), int(row["stock"]), row["url"]]
    check(offers)
    return offers


def convert(manifest, sources, destination):
    """Replace only after both sources and their common terms have passed validation."""
    check(len(sources) == 2 and sources[0].resolve() != sources[1].resolve())
    check(destination.resolve() not in {p.resolve() for p in (manifest, *sources)})
    data = json.loads(manifest.read_text(encoding="utf-8"))
    check(len(data["stores"]) == 2)
    for store, source in zip(data["stores"], sources):
        check("offers" not in store)
        with source.open(encoding="utf-8-sig", newline="") as stream:
            store["offers"] = offers_from_csv(stream)
    parse(data)
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    check(len(raw) <= 2_000_000)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(raw)
            out.close()
            os.replace(temp, destination)
        finally:
            temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("sources", nargs=2, type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        convert(args.manifest, args.sources, args.destination)
    except ImportError:
        raise SystemExit("Install requirements-import.txt first.") from None
    except (ValueError, KeyError, TypeError, OSError, AttributeError, csv.Error, OverflowError):
        raise SystemExit("Check both exports, RUB prices, freshness and delivery terms.") from None


if __name__ == "__main__":
    main()
