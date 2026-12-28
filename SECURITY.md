# Security and privacy

This is a pilot for trusted operators. Use only a reviewed checkout, an isolated OS account and a dedicated bot. The operator controls the catalogue and all displayed links. Keep exports read-only to the bot and do not accept paths, commands or catalogue URLs from chat.

The standalone bot uses [Telegram long polling](https://core.telegram.org/bots/api#getupdates) and serves direct chats only. Without `--owner-file`, it replies to any Telegram user. It keeps an in-memory offset and a bounded per-chat rate limiter. Messages less than one second apart may be skipped. An interrupted send or restart may replay an update. There is no shared session history. Telegram retains messages separately. Users can delete their chats there. Do not send sensitive data, addresses, bank details, screenshots or passwords.

For private use, always launch with `--owner-file` pointing inside a private directory outside the checkout. The first launch serves a one-time invitation on the loopback interface until paired. Anyone who can access that page or use the invitation can claim the bot, including other local users. Use a trusted device and browser, never forward the port or share the link, and check the active Telegram account. Telegram receives the temporary challenge through the start command. The bot does not log the challenge. It expires after five minutes.

After pairing, the file contains only the bot username and owner's numeric Telegram ID, created with permissions 0600. Protect this personal data. Stop the process before removing the file to revoke access. Starting again with a missing registration reopens pairing. Omitting the option disables owner checks even if the file exists.

The local adapter passes no household identifiers or credentials. Elay sends the explicit query and shares the answer in its enrolled topic. The optional helper runs with the host's OS permissions. Review the code and restrict write access to the checkout. Python isolated mode is not a security sandbox.

Before running a public service, verify source rights, privacy and cross-border processing, enforce global abuse and cost limits, monitor freshness without recording query text and set a deletion policy. Back up authorized operator data separately with encryption and restore checks. Future history and notifications require per-user access checks. See [operational notes](docs/operations.ru.md).

Report security concerns privately to the maintainer. Use a minimal fictional example. Never attach credentials, household data, real price feeds or user messages.
