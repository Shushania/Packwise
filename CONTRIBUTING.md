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
