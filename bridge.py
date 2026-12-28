"""Local JSON interface for trusted hosts. No Telegram credentials required."""
import argparse
import json
import sys
from pathlib import Path


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from packwise.service import answer

    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--catalog")
    args = parser.parse_args()
    data = json.loads(sys.stdin.buffer.read(16384))
    if data["version"] != 1 or not isinstance(data["query"], str):
        raise SystemExit(2)
    result = answer(data["query"], args.catalog)
    print(json.dumps({"version": 1, "text": result}))


if __name__ == "__main__":
    main()
