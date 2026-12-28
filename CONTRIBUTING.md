# Developing Packwise

Run `python3 -B -m unittest -v` and `python3 -B -m packwise --demo ask` from the repository root. Tests use fictional data, temporary files and a simulated Telegram transport. No bot key is needed. Never commit exports, receipts, chat updates, addresses or credentials.

## Catalogue

[examples/demo.json](examples/demo.json) is a complete fictional input. Production mode rejects that file. Keep authorized exports outside the repository. Publish one coherent snapshot via atomic file replacement. A request reads at most 2 MB. No production query falls back to demo values.

| Field | Contract |
| --- | --- |
| `demo` | Boolean false for an operator export. True is reserved for the bundled demo |
| `zone` | One shared, non-personal delivery zone in Moscow. Use a short label |
| `observed`, `expires` | ISO 8601 including UTC offset, e.g. `2026-01-02T09:00:00+03:00`. Use the oldest observation and earliest expiry of any price, stock or tariff. Maximum lifetime one hour. All data must be valid at query time |
| `products` | Product ID → array of display name, base unit (`g`, `ml`, `pc`), then optional aliases. Include distinguishing attributes in the name |
| `stores` | Exactly two objects, each with a distinct `name`, terms and `offers` |
| `minimum`, `delivery`, `fee` | Merchandise minimum, flat delivery charge and mandatory per-order fees in integer kopecks. Zero means verified zero. Null means unknown |
| `free_from` | Merchandise subtotal at which delivery alone becomes free, null for no waiver |
| `offers` | Product ID → [quantity per pack in base units, price per pack in kopecks, available whole packs, direct HTTPS product link]. Demo omits the link. Omit an unavailable quote, use zero stock for a confirmed stockout |

An example export generator for tests lives in [fixture()](tests/test_packwise.py). Do not publish artificial prices through a real bot. Check rights, product identity, location, stock, price conditions, link targets and time at ingestion. The parser validates shape and freshness. It cannot authenticate commercial rights or determine whether the operator supplied matching products. Keep conditional offers separate until the eligibility model is ready.

## Adapter boundary

Implement each approved retail feed in a separate importer. Convert to the store contract consumed by `catalog.parse_store`, normalize the product ID and unit, and join both stores only for the same zone and delivery mode. Fail closed on ambiguous size or eligibility. Test unknown fees, expired stock, price changes, unavailable products and region mismatches with synthetic fixtures. A catalogue import has no access to Telegram messages.

`search.py` matches tokens conservatively and combines duplicates. `optimizer.py` enumerates at most 1,024 assignments. `service.py` renders both user interfaces. `telegram.py` handles direct chats. `bridge.py` takes one JSON object on stdin and returns one JSON object on stdout. The caller supplies either `--demo` or `--catalog /absolute/path/prices.json`.

```sh
printf '%s\n' '{"version":1,"query":"eggs 20 pcs"}' | python3 -I -B -S bridge.py --demo
```

The response has integer `version` 1 and plain `text`. Send at most 1,200 characters of shopping text. No member IDs, bot tokens, database references or chat history belong in this interface.

## Two CSV exports

This optional operator tool reuses [price-parser](https://github.com/scrapinghub/price-parser) for labelled RUB prices. Install it in a dedicated virtual environment. The two pure Python wheels are pinned by version and hash. Bot hosts reading the final JSON do not need them.

1. Prepare a JSON manifest with the fields in [Catalogue](#catalogue), omitting the two `offers` keys. The operator must verify both upstream timestamps, a common delivery zone, comparable SKU mapping and terms. Never refresh an expired price by updating the manifest alone.
2. Normalize each authorized feed to one UTF-8 semicolon-delimited file. Use the same product IDs as the manifest. For example, a **synthetic** row looks like this.

```csv
product;size;price;stock;url
eggs;10;99,90 ₽;6;https://shop.example/eggs
```

3. Pass the files in the exact order of the stores in the manifest. Review the destination, which will be replaced on success.

```sh
python3 -m venv .venv-import
.venv-import/bin/python -m pip install --only-binary=:all: --require-hashes -r requirements-import.txt
.venv-import/bin/python -B -m unittest -v tests.test_import
.venv-import/bin/python -m packwise.import_csv /opt/prices/terms.json /opt/prices/a.csv /opt/prices/b.csv /opt/prices/latest.json
python3 -m packwise --catalog /opt/prices/latest.json check
```

The importer requires a single unconditional price with a RUB label. It rejects missing currency, extra text, two prices, malformed quantities, duplicate IDs and stale metadata. Failure leaves the previous file alone. The bot still checks its expiry on every request.
