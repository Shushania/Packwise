"""Private invitations. Only activated grants and a sequence number survive restarts."""
import json
import os
import re
import secrets
import tempfile
import time
from pathlib import Path


LIMIT = 20
TTL = 24 * 60 * 60
LABEL = re.compile(r"[а-яёА-ЯЁa-zA-Z0-9 ._-]{0,24}")
OWNER_HELP = ("\n\nТолько для владельца\n/invite — создать ссылку для одного человека"
              "\n/invite Аня — добавить личную пометку"
              "\n/friends — проверить и отозвать доступ")
GUEST_HELP = "\n\nДоступ по приглашению. /leave — отключиться и удалить свой доступ."


class Guests:
    """All updates are processed serially by the bot's single poller."""

    def __init__(self, owner):
        self.owner = owner
        self.path = owner.path.with_name(owner.path.name + ".guests.json")
        self.next_id = 1
        self.members = {}
        self.pending = {}
        if self.path.exists():
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if not owner.uid or saved["owner"] != owner.uid or saved["bot"] != owner.username:
                raise ValueError("Guest list belongs to a different registration")
            self.next_id = saved["next"]
            if type(self.next_id) is not int or self.next_id < 1:
                raise ValueError("Invalid guest sequence")
            for number, uid, label in saved["members"]:
                if (type(number) is not int or not 0 < number < self.next_id
                        or number in self.members or type(uid) is not int or uid <= 0
                        or uid == owner.uid or self.find(uid) or not LABEL.fullmatch(label)
                        or len(self.members) >= LIMIT):
                    raise ValueError("Invalid guest list")
                self.members[number] = (uid, label)

    def save(self, members, next_id):
        data = {"owner": self.owner.uid, "bot": self.owner.username, "next": next_id,
                "members": [[k, *pair] for k, pair in members.items()]}
        file = tempfile.NamedTemporaryFile(mode="w", dir=self.path.parent,
                                           encoding="utf-8", delete=False)
        temp = Path(file.name)
        try:
            with file:
                json.dump(data, file, ensure_ascii=False)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)
        self.members, self.next_id = members, next_id

    def find(self, uid):
        return next((num for num, (member, _) in self.members.items() if member == uid), None)

    def expire(self):
        now = time.time()
        self.pending = {n: entry for n, entry in self.pending.items() if entry[2] > now}

    def invite(self, label):
        if not LABEL.fullmatch(label):
            return "После /invite можно написать короткую пометку до 24 букв или цифр."
        if len(self.members) + len(self.pending) >= LIMIT:
            return f"Уже есть {LIMIT} гостей или ссылок. Список и отзыв доступа — /friends."
        number = self.next_id
        code = secrets.token_urlsafe(24)
        self.save(self.members, number + 1)
        self.pending[number] = (code, label, time.time() + TTL)
        return (f"Приглашение №{number} в Packwise · Москва\n"
                f"https://t.me/{self.owner.username}?start=guest_{code}\n\n"
                "Открой ссылку и нажми «Запустить». Ссылка для одного человека, "
                "действует 24 часа или до перезапуска бота. Не публикуй её.\n"
                "Для доступа бот сохранит твой Telegram ID. Отключиться можно через /leave.")

    def redeem(self, uid, query):
        if not query.startswith("/start guest_") or not query.isascii():
            return False
        supplied = query.removeprefix("/start guest_")
        for number, (code, label, _) in self.pending.items():
            if secrets.compare_digest(supplied, code):
                self.save({**self.members, number: (uid, label)}, self.next_id)
                del self.pending[number]
                return True
        return False

    def revoke(self, number):
        if number in self.pending:
            del self.pending[number]
            return f"Ссылка №{number} отменена."
        if number in self.members:
            self.save({n: pair for n, pair in self.members.items() if n != number}, self.next_id)
            return f"Доступ №{number} отозван."
        return "Такого приглашения нет. Проверьте /friends."

    def listing(self):
        rows = ["Гости Packwise"]
        for number in sorted(self.members.keys() | self.pending.keys()):
            if number in self.members:
                _, label = self.members[number]
                state = "есть доступ"
            else:
                _, label, _ = self.pending[number]
                state = "ждёт запуска"
            title = f"№{number}" + (f" · {label}" if label else "")
            rows.append(f"{title} · {state} · /revoke_{number}")
        if len(rows) == 1:
            return "Активных гостей и ссылок нет. Создать ссылку — /invite."
        return "\n".join(rows + ["\nКоманда справа сразу закроет доступ или отменит ссылку."])

    def route(self, uid, text):
        """Return (allowed, direct reply). None delegates to the price service."""
        self.expire()
        query = (text or "").strip()
        is_owner = uid == self.owner.uid
        number = self.find(uid)
        if not is_owner and not number:
            if not self.owner.uid or not self.redeem(uid, query):
                return False, None
            return True, "✓ Приглашение принято. Пришлите товар или список. /items — каталог. /help — примеры." + GUEST_HELP
        command, _, arg = query.partition(" ")
        if command == "/leave":
            if is_owner:
                return True, "Вы владелец. Управление доступом — /friends."
            self.revoke(number)
            return True, "Доступ отключён. Ваша запись удалена из списка гостей."
        if command in ("/invite", "/friends", "/revoke") or command.startswith("/revoke_"):
            if not is_owner:
                return True, "Приглашениями управляет владелец. Помощь — /help."
            if command == "/invite":
                return True, self.invite(arg.strip())
            if command == "/friends":
                return True, self.listing()
            match = re.fullmatch(r"/revoke(?:_| +)([0-9]{1,12})", query)
            if match:
                return True, self.revoke(int(match[1]))
            return True, "Укажите номер, например /revoke 1. Список — /friends."
        return True, None
