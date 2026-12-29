"""Dedicated bot, direct chats only. No price queries are written to disk."""
import http.client
import json
import re
import time
from collections import OrderedDict
from pathlib import Path

from .guests import GUEST_HELP, OWNER_HELP, Guests
from .online import Online, Reply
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
    def __init__(self, api, path, owner=None, online=None):
        self.api = api
        self.path = path
        self.owner = owner
        self.guests = Guests(owner) if owner else None
        self.online = online if owner and path else None
        self.retry = None
        self.recent = OrderedDict()
        self.offset = 0

    def member(self, uid):
        if self.owner.uid is None:
            return None
        return 0 if uid == self.owner.uid else self.guests.find(uid)

    def reply(self, uid, query):
        paired = False
        help_text = ""
        if self.owner:
            if not self.owner.uid:
                allowed, paired = self.owner.authorize(uid, query)
                if not allowed:
                    return None
            try:
                allowed, direct = self.guests.route(uid, query)
            except OSError:
                return ("Не удалось сохранить изменение доступа. Попробуйте ещё раз."
                        if uid == self.owner.uid or self.guests.find(uid) else None)
            if not allowed or direct:
                if self.online and allowed:
                    for grant in tuple(self.online.automatic):
                        if grant and grant not in self.guests.members:
                            self.online.forget(grant)
                return direct
            if query:
                query = query.strip()
                if query.startswith("/start "):
                    query = "/start"
                if query in ("/help", "/start"):
                    help_text = OWNER_HELP if uid == self.owner.uid else GUEST_HELP
        text = answer(query, self.path) if query else "Пока принимаю текст. /help"
        if paired:
            text = "✓ Аккаунт привязан. Бот отвечает только вам.\n\n" + text
        if self.online and query:
            return self.online.respond(self.member(uid), query, text + help_text)
        return text + help_text

    def process(self, update):
        callback = update.get("callback_query")
        if callback and not self.online:
            return
        msg = (callback or update).get("message", {})
        chat = msg.get("chat", {})
        sender = (callback or msg).get("from", {})
        if (chat.get("type") != "private" or sender.get("is_bot") or
                not chat.get("id") or chat["id"] != sender.get("id")):
            return
        uid = chat["id"]
        if callback and (self.member(uid) is None or not isinstance(callback.get("data"), str)):
            return
        now = time.monotonic()
        while self.recent and next(iter(self.recent.values())) <= now - 1:
            self.recent.popitem(last=False)
        if uid in self.recent:
            return
        key = (update.get("update_id"), uid)
        if self.retry and self.retry[0] == key:
            text = self.retry[1]
        elif callback:
            try:
                self.api("answerCallbackQuery", callback_query_id=callback["id"])
            except ApiFailure as exc:
                if exc.status != 400:
                    raise
            text = self.online.click(self.member(uid), callback["data"])
        else:
            text = self.reply(uid, msg.get("text"))
        if not text:
            return
        try:
            extra = {}
            if isinstance(text, Reply) and text.keyboard:
                extra["reply_markup"] = {"inline_keyboard": text.keyboard}
            self.api("sendMessage", chat_id=uid, text=text.text if isinstance(text, Reply) else text,
                     **extra,
                     link_preview_options={"is_disabled": True})
        except ApiFailure as exc:
            if exc.status not in (400, 403):
                # Retry the same response without creating another invitation or grant.
                if key[0] is not None:
                    self.retry = (key, text)
                raise
        self.retry = None
        if not self.owner:
            self.recent[uid] = now
        if len(self.recent) > 1024:
            self.recent.popitem(last=False)

    def poll(self):
        allowed = ["message"]
        if self.online:
            self.online.prune(time.monotonic())
            allowed.append("callback_query")
        for update in self.api("getUpdates", offset=self.offset, timeout=25,
                               allowed_updates=allowed):
            if update["update_id"] >= self.offset:
                self.process(update)
                self.offset = update["update_id"] + 1


def run(path, owner_file=None, port=18764):
    api = transport(read_token())
    owner = None
    if owner_file:
        from .pairing import Owner

        owner = Owner(owner_file, api("getMe")["username"])
    bot = Bot(api, path, owner, Online() if owner and path else None)
    if owner:
        owner.listen(port)
    while True:
        try:
            bot.poll()
        except ApiFailure as exc:
            if exc.status in (401, 404, 409):
                raise SystemExit("Check the dedicated bot, its webhook and other pollers.") from None
            time.sleep(max(exc.delay, 1))
