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

## City prices

Use the same `--catalog` option for an approved city snapshot. The root must include `"mode": "observations"`, `"city": "Москва"`, `"demo": false`, a short `source` attribution, the same `products` map as above, and a `quotes` array. The following **synthetic** row illustrates a single observation.

```json
{"product":"milk","store":"Example","price":10000,"size":930,"date":"2026-03-01","url":"https://shop.example/milk"}
```

- Use the source's Moscow calendar date, HTTPS evidence link, store, pack size in base units, and price in integer kopecks per pack. Never substitute the file creation date. For loose produce, `"weighed": true` permits proportional pricing in grams. Use `variant` for the brand or distinguishing pack details when comparing a generic product.
- Up to 24 chains and one current observation per store and product. Reject future dates. Drop each quote individually when its age exceeds seven calendar days. With no remaining prices the bot asks for a refresh. Preserve older source evidence separately if permitted.
- The estimate covers one chain or a pair. With fixed user-supplied charges, choose the cheapest store per line within each pair, add each used store's charge once, then compare with single stores. With no charges supplied, report goods alone. This mode does not infer inventory, minimums or a checkout price. Use the delivery catalogue for verified stock and variable tariffs.

See [the offline fixtures](tests/test_city.py) and [input examples](README.md#city-prices-without-an-address). Refresh the operator file atomically. Keep private datasets out of the repository.

## Electrical fittings

The optional `repair` object in a city file groups exact manufacturer codes and one or two retailers with delivery terms inside the Moscow Ring Road. Use the manufacturer code as both product ID and explicit alias. Use 3–24 uppercase ASCII letters or digits, `pc` and a quote size of one. Include series, finish and package contents in the name. Keep a mechanism, frame and assembled unit separate. Add inflected aliases for Russian queries, e.g. `розетки` and `розеток`. Use a separate product for each distinct model.

The following illustrative fragment matches the fields used in the [synthetic test fixture](tests/test_repair.py).

```json
{
  "codes": ["TEST01", "TEST02"],
  "delivery": {
    "Example": {
      "date": "2026-03-01",
      "url": "https://shop.example/shipping",
      "minimum": 30000,
      "tiers": [[30000, 6000], [80000, 2000]]
    }
  }
}
```

Tier entries are pairs of inclusive subtotal threshold and fixed delivery charge in kopecks. Start at the minimum and use strictly increasing thresholds. Confirm the tariff page independently of product pages. Prices and tariffs expire separately after seven days. Without a current tariff the model can show a shelf price but cannot win a delivered comparison. Shopper overrides select the named stores and replace the fee while preserving their minimums. The bot enumerates at most 1,024 assignments for ten lines. It never substitutes another model to meet a minimum.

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
