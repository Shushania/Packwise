"""Local setup for a private single-user Telegram bot."""
import hmac
import os
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class Owner:
    """Issue a one-use Telegram deep link locally. Never log the challenge."""

    def __init__(self, path, username):
        if not re.fullmatch(r"[a-zA-Z0-9_]+", username):
            raise ValueError("Invalid bot username")
        self.path = Path(path)
        self.username = username
        self.uid = None
        self.code = None
        self.expires = 0
        self.lock = threading.Lock()
        self.server = None
        if self.path.is_file():
            handle, uid = self.path.read_text().split()
            if handle != username or not uid.isdecimal() or not int(uid):
                raise ValueError("Invalid owner registration")
            self.uid = int(uid)

    def issue(self):
        with self.lock:
            if self.uid:
                return None
            if time.monotonic() >= self.expires:
                self.code = secrets.token_urlsafe(24)
                self.expires = time.monotonic() + 300
            return self.code

    def authorize(self, uid, text):
        with self.lock:
            if self.uid is not None:
                return uid == self.uid, False
            if (not self.code or time.monotonic() >= self.expires or
                    not isinstance(text, str) or not text.isascii() or
                    not hmac.compare_digest(text, "/start " + self.code)):
                return False, False
            with os.fdopen(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
                f.write(f"{self.username} {uid}\n")
            self.uid = uid
            self.code = None
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        return True, True

    def listen(self, port):
        if self.uid:
            return
        owner = self

        class Page(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                host = self.headers.get("Host")
                if (host != f"127.0.0.1:{port}" or self.path != "/" or
                        self.headers.get("Sec-Fetch-Dest", "document") != "document"):
                    self.send_error(404)
                    return
                code = owner.issue()
                if not code:
                    self.send_error(410)
                    return
                page = f"""<!doctype html><html lang="ru"><meta charset="utf-8">
                <meta name="viewport" content="width=device-width,initial-scale=1">
                <title>Packwise · Привязка</title>
                <style>
                body {{font: 18px/1.5 system-ui;background:#f3f6ed;color:#173732;margin:0}}
                main {{max-width:29em;margin:10vh auto;padding:24px}}
                h1 {{font-size:2em;line-height:1.15;letter-spacing:-.04em}}
                a {{display:inline-block;background:#17594c;color:white;border-radius:12px;
                    padding:14px 22px;text-decoration:none;font-weight:600}}
                small {{color:#45685d}} code {{overflow-wrap:anywhere}}
                </style><main><b>Packwise · Москва</b><h1>Подключите свой Telegram</h1>
                <p>Откройте @{owner.username} и нажмите «Запустить». Бот привяжется только
                к вашему аккаунту.</p>
                <p><a rel="noreferrer" href="https://t.me/{owner.username}?start={code}">
                Открыть в Telegram ↗</a></p>
                <details><summary>Если Telegram уже открыт</summary>
                <p>Скопируйте команду в личный чат с @{owner.username}</p>
                <code>/start {code}</code></details>
                <p><small>Ссылка действует 5 минут. Если время вышло, обновите страницу.
                Не пересылайте ссылку или команду другим людям.</small></p></main></html>"""
                body = page.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Security-Policy",
                                 "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Page)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
