import argparse

from .catalog import load
from .service import EXAMPLE, answer
from .telegram import run


def main():
    parser = argparse.ArgumentParser(description="Packwise")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Fictional data only")
    source.add_argument("--catalog", help="Local authorized JSON export")
    parser.add_argument("command", choices=["ask", "bot", "check"])
    parser.add_argument("query", nargs="?")
    args = parser.parse_args()
    if args.command == "ask":
        print(answer(args.query or EXAMPLE, args.catalog))
        return
    try:
        catalog = load(args.catalog)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    if args.command == "check":
        print(f"OK · {len(catalog.stores)} stores · {len(catalog.products)} products")
    else:
        run(args.catalog)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
