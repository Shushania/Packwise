"""Dedicated bot, direct chats only. No chat data is written to disk."""
import http.client
import json
import re
import time
from collections import OrderedDict
from pathlib import Path

from .service import answer


def read_token():
    try:
        with (Path.home() / "secrets.env").open(encoding="utf-8") as file:
            for line in file:
                key, _, value = line.partition("=")
                if key.strip() == "PACKWISE_BOT_TOKEN":
                    value = value.strip().strip("\"'")
                    if re.fullmatch(r"[0-9]+:[\w-]+", value, re.ASCII):
                        return value
    except (OSError, UnicodeError):
        pass
    raise SystemExit("Set PACKWISE_BOT_TOKEN in ~/secrets.env for a separate bot.")


class ApiFailure(Exception):
    def __init__(self, status, delay=5):
        self.status = status
        self.delay = delay


def transport(token):
    def request(method, **params):
        conn = http.client.HTTPSConnection("api.telegram.org", timeout=40)
        try:
            conn.request("POST", f"/bot{token}/{method}", json.dumps(params),
                         {"Content-Type": "application/json"})
            response = conn.getresponse()
            data = json.loads(response.read())
            if response.status != 200 or not data.get("ok"):
                raise ApiFailure(response.status, data.get("parameters", {}).get("retry_after", 5))
            return data["result"]
        except (OSError, http.client.HTTPException, ValueError, KeyError):
            raise ApiFailure(0) from None
        finally:
            conn.close()
    return request


class Bot:
    def __init__(self, api, path, owner=None):
        self.api = api
        self.path = path
        self.owner = owner
        self.recent = OrderedDict()
        self.offset = 0

    def process(self, update):
        msg = update.get("message", {})
        chat = msg.get("chat", {})
        sender = msg.get("from", {})
        if (chat.get("type") != "private" or sender.get("is_bot") or
                not chat.get("id") or chat["id"] != sender.get("id")):
            return
        uid = chat["id"]
        query = msg.get("text")
        paired = False
        if self.owner:
            allowed, paired = self.owner.authorize(uid, query)
            if not allowed:
                return
            if paired or (query and query.startswith("/start ")):
                query = "/start"
        now = time.monotonic()
        while self.recent and next(iter(self.recent.values())) <= now - 1:
            self.recent.popitem(last=False)
        if uid in self.recent:
            return
        text = answer(query, self.path) if query else "Пока принимаю текст. /help"
        if paired:
            text = "✓ Аккаунт привязан. Бот отвечает только вам.\n\n" + text
        try:
            self.api("sendMessage", chat_id=uid, text=text,
                     link_preview_options={"is_disabled": True})
        except ApiFailure as exc:
            if exc.status not in (400, 403):
                raise
        if not paired:
            self.recent[uid] = now
        if len(self.recent) > 1024:
            self.recent.popitem(last=False)

    def poll(self):
        for update in self.api("getUpdates", offset=self.offset, timeout=25,
                               allowed_updates=["message"]):
            if update["update_id"] >= self.offset:
                self.process(update)
                self.offset = update["update_id"] + 1


def run(path, owner_file=None, port=18764):
    api = transport(read_token())
    owner = None
    if owner_file:
        from .pairing import Owner

        owner = Owner(owner_file, api("getMe")["username"])
        owner.listen(port)
    bot = Bot(api, path, owner)
    while True:
        try:
            bot.poll()
        except ApiFailure as exc:
            if exc.status in (401, 404, 409):
                raise SystemExit("Check the dedicated bot, its webhook and other pollers.") from None
            time.sleep(max(exc.delay, 1))
