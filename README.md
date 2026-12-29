<img src="docs/packwise.png" alt="Packwise owl with shopping bag handles" width="104" height="104" align="right">

# Packwise

**Which shop is cheaper after delivery?** Send a product name, grocery list or electrical fitting code to a standalone Telegram bot. Packwise compares offers, rounds up to whole packs and checks whether a second delivery pays off. It can also answer an explicit `/price` request from [Elay Home](https://github.com/Shushania/elay-home).

![A milk and curd order costs 772 RUB from one store and 807 RUB when split](docs/example.svg)

**Prototype for Moscow.** The included stores and prices are fictional. Private Telegram installations can [look up products on demand](#online-search) in two public catalogues. For basket planning, operators supply a time-limited [delivery catalogue](CONTRIBUTING.md#catalogue) or [dated city prices](CONTRIBUTING.md#city-prices) with source links. There is no hosted public bot. Replies are in Russian. The sample catalogue also understands English aliases.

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

1. Send `/newbot` to [BotFather](https://t.me/BotFather). Choose a display name and an unused username ending in `bot`. Use a dedicated bot with no webhook or competing polling process. Never reuse Elay's token. The [square owl avatar](docs/packwise.png) is available for your bot profile.
2. On the host, add a line named `PACKWISE_BOT_TOKEN` followed by an equals sign and the value to `~/secrets.env` in a private editor. Restrict that file to its owner. Keep it outside all checkouts.
3. Keep the owner registration and prices outside both repositories. For a personal bot on your own computer, run the following in a terminal.

```sh
mkdir -p -m 700 "$HOME/.packwise"
python3 -m packwise --catalog "$HOME/.packwise/prices.json" check
python3 -m packwise --catalog "$HOME/.packwise/prices.json" --owner-file "$HOME/.packwise/owner" bot
```

4. On that computer, open [the local pairing page](http://127.0.0.1:18764/), select **Открыть в Telegram**, then **Start** in your private chat. The link expires after five minutes. Reload the page for a new link. Once paired, the page closes and only the owner gets replies until they invite a guest. Keep using the same `--owner-file` when restarting. Stop with Ctrl+C.
5. Send an item or paste a list. Use `/items` for names and `/help` for syntax. To practice without a price file, skip the check and replace `--catalog "$HOME/.packwise/prices.json"` with `--demo` in the launch command.

**Omitting `--owner-file` allows anyone to use the bot in a direct chat.** Groups are ignored in both modes. Review [security boundaries](SECURITY.md) before sharing.

## Online search

Available in the standalone Telegram bot with both `--owner-file` and `--catalog`. No retailer login is needed. The demo, command line and Elay adapter remain offline.

| Private message | Result |
| --- | --- |
| `/food` or `/find яблоки` | Browse examples or search the public catalogues of [VkusVill](https://mcp.vkusvill.ru/mcp) and [Belorika](https://www.belorika.ru/). |
| `/beauty` or `/beauty тушь для ресниц` | Cosmetics shortcuts or a single query to Belorika. |
| `/market розетки` | Open the same search on Ozon, Wildberries or Yandex Market. The bot doesn't collect prices from these platforms. |
| `/compare` | Compare two or three prices you see in your own accounts. Include delivery and service charges explicitly. |
| `/online` | Confirm automatic lookup of unknown single products for your account until the next bot restart. Disable with `/offline`. |

With automatic lookup off, type a product and press the price button to look it up. For lists that cannot be priced locally, select a single item when prompted. The bot never uploads the whole list. Results include search time, units and direct links. Each query examines a limited page of products. Variants, sizes and shades may differ. Stock, prices at a specific address and shipping require checkout confirmation. Online search results stay separate from the basket optimizer.

For example, send these illustrative prices as **one message**. The first number is the price for the same quantity and the second is total delivery and fees. Use zero only for confirmed free delivery.

```text
/compare
Ozon 850 + 150
WB 920 + 0
Маркет 880 + 60
```

In the example, Wildberries costs 920 RUB delivered. This comparison runs locally. See [privacy and retention](SECURITY.md) and [provider notes](docs/research.ru.md).

## Invite a friend

Only the paired owner can share access. First check whether your data source permits showing prices to guests.

1. In your private chat, send `/invite` or `/invite Аня`. The optional label is visible only in your guest list. Forward the bot's reply privately to one person. **The first new account to use the link gets access.**
2. The recipient opens the link and presses **Start**. They can search the same catalogue and plan their own orders in a separate chat. They cannot read your messages, manage access or use Elay through this invitation.
3. Use `/friends` to see pending and active invitations. Send `/revoke 1` for invitation 1 or tap its corresponding command to cancel a link or remove access immediately. A guest can send `/leave` to remove their own record.

An unused link expires after 24 hours or when the process restarts. Accepted invitations survive restarts. The pilot supports up to 20 guests and unused links combined. The bot never sends invitations to contacts on its own.

## City prices without an address

A city file can cover multiple chains. Each result includes observation dates, source attribution and unit prices. For a basket, Packwise finds the cheapest combination of at most two chains and shows when an extra delivery would erase the savings. Stock, discounts, minimum orders and delivery availability remain unconfirmed.

To include delivery, add one line per store with your total delivery and service charges in roubles. This example uses illustrative fees.

```text
Молоко 2 л, два десятка яиц, сметана
Доставка Лента 150
Доставка Магнит 100
```

Only the named stores compete in that message. Each used store incurs its fee once. Without these lines the result covers goods alone. Quotes older than seven days are excluded. The operator must refresh the file.

## Home improvement

Operators can attach an [electrical fittings section](CONTRIBUTING.md#electrical-fittings) to a Moscow city file. Type `/repair` to see the available models or try `розетки`. If multiple models match, the bot shows them separately. Tap a code in Telegram for shop links or send the exact code with a quantity. For a list, try `Двойная розетка 3 шт, выключатель 2 шт` when those products are available.

The estimate uses the published minimum order and delivery tiers for addresses inside the Moscow Ring Road. Stock and final checkout terms still need confirmation. Send grocery and repair lists separately. This section requires operator data and is absent from the bundled grocery demo.

## Connect Elay Home

Optional and off by default. From a parent directory containing both checkouts, run the following.

```sh
cd elay-home
ELAY_PACKWISE_DIR="$(cd ../packwise-prices && pwd)" ELAY_PACKWISE_CATALOG=demo sh start.sh try
```

Type `/price Яйца 20 шт., Творог 1 кг`. Only the text after the command reaches the local adapter. The standalone Telegram process can be stopped. [Elay configuration and removal](https://github.com/Shushania/elay-home/blob/main/docs/packwise.md).

## Scope

- The delivery catalogue covers one zone and two stores. The operator supplies comparable products, stock and costs. Both modes use integer kopecks and one offer per product per store. No scraping, LLM calls, personal coupons or automatic checkout.
- Up to ten lines. Use g, kg, ml, l or pcs for required amounts, or x2 for two packs. Without an amount we compare one pack in each store. Different pack sizes can change the total. Check the unit price too.
- Each line goes to a single store. The delivery mode enumerates feasible assignments and applies each store's minimum and shipping threshold. Unknown tariffs exclude affected delivery totals. Both modes prefer fewer orders on a tie and report missing items and ambiguous names. We never add filler items.
- [Roadmap](docs/spec.ru.md) covers verified feeds, a Mini App, screenshots, price history and opt-in alerts. Those features are outside this prototype.

## Code we reuse

The [Russian number tables](THIRD_PARTY.md) from [number-parser](https://github.com/scrapinghub/number-parser) let both bots understand quantities written in words. The optional [two-file importer](CONTRIBUTING.md#two-csv-exports) uses [price-parser](https://github.com/scrapinghub/price-parser) to read rouble amounts. The demo and bot can run without installing those packages.
