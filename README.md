# Packwise

**Which shop is cheaper after delivery?** Send a product name or a grocery list to a standalone Telegram bot. Packwise compares two stores, rounds up to whole packs and checks whether a second delivery pays off. It can also answer an explicit `/price` request from [Elay Home](https://github.com/Shushania/elay-home).

![A milk and curd order costs 772 RUB from one store and 807 RUB when split](docs/example.svg)

**Prototype for Moscow.** The included stores and prices are fictional. There is no hosted public bot or live retail connection in this release. Operators can supply a time-limited, authorized export. A shopper only needs Telegram once the operator sets it up. Replies are in Russian. The sample catalogue also understands English aliases.

[Техническое задание](docs/spec.ru.md) · [Магазины и аналоги](docs/research.ru.md) · [Эксперименты](docs/journal.ru.md) · [Экономика](docs/operations.ru.md) · [Developer guide](CONTRIBUTING.md)

## Try it locally

Python 3.10+ and the standard library. Run from this directory. No account or network is needed for the demo.

```sh
python3 -m packwise --demo ask
python3 -m packwise --demo ask 'Где дешевле молоко Простоквашино 2,5% 930 мл?'
python3 -m packwise --demo ask 'Молоко 2,5% 2 л, Творог 1 кг'
python3 -m packwise --demo ask 'eggs 20 pcs, chicken 2 kg'
python3 -m packwise --demo ask 'Два десятка яиц, килограмм творога'
python3 -m packwise --demo ask /items
```

With no query, the demo compares this list.

```text
Молоко 2,5% 2 л
Яйца 20 шт.
Творог 1 кг
Куриное филе 2 кг
```

Three 930 ml bottles cover two litres. In the demo, milk and eggs from Клевер cost 545 RUB delivered. Curd and chicken from Роща cost 1,186 RUB with fees. Two orders save **5 RUB** compared with 1,736 RUB at Роща alone. Try dropping eggs and chicken to see the choice reverse.

## Run a separate Telegram bot

1. Use [BotFather](https://t.me/BotFather) to create a dedicated bot. It must have no webhook or competing polling process. Never reuse Elay's token.
2. On the host, add a line named `PACKWISE_BOT_TOKEN` followed by an equals sign and the value to `~/secrets.env` in a private editor. Restrict that file to its owner. Keep it outside all checkouts.
3. For an explicitly labelled demonstration run `python3 -m packwise --demo bot`. For an operator export run `python3 -m packwise --catalog /absolute/path/prices.json check`, then replace `check` with `bot`. See the [input format](CONTRIBUTING.md#catalogue).
4. Open the bot in a private chat, send `/start`, then send an item or paste the list above. Use `/items` for names and `/help` for syntax. Stop the process with Ctrl+C.

No orders, account linking or address collection. The bot accepts direct messages from anyone who can find it. Review [security boundaries](SECURITY.md) before sharing.

## Connect Elay Home

Optional and off by default. From a parent directory containing both checkouts, run the following.

```sh
cd elay-home
ELAY_PACKWISE_DIR="$(cd ../packwise-prices && pwd)" ELAY_PACKWISE_CATALOG=demo sh start.sh try
```

Type `/price Яйца 20 шт., Творог 1 кг`. Only the text after the command reaches the local adapter. The standalone Telegram process can be stopped. [Elay configuration and removal](https://github.com/Shushania/elay-home/blob/main/docs/packwise.md).

## Scope

- One delivery zone, two stores, standard prices in integer kopecks, one offer per product per store. The operator supplies comparable products, stock and costs. No scraping, LLM calls, card prices, personal coupons or automatic checkout.
- Up to ten lines. Use g, kg, ml, l or pcs for required amounts, or x2 for two packs. Without an amount we compare one pack in each store. Different pack sizes can change the total. Check the unit price too.
- Each line goes to a single store. We enumerate feasible assignments, apply each store's minimum and shipping threshold, and prefer fewer deliveries on a tie. We never add filler items. Unknown tariffs exclude affected totals. Missing items and ambiguous names are reported.
- [Roadmap](docs/spec.ru.md) covers verified feeds, a Mini App, screenshots, price history and opt-in alerts. Those features are outside this prototype.

## Code we reuse

The [Russian number tables](THIRD_PARTY.md) from [number-parser](https://github.com/scrapinghub/number-parser) let both bots understand quantities written in words. The optional [two-file importer](CONTRIBUTING.md#two-csv-exports) uses [price-parser](https://github.com/scrapinghub/price-parser) to read rouble amounts. The demo and bot can run without installing those packages.
