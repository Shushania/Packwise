"""Read-only public catalogue clients. No account, address, cookie or order access."""
import html
import http.client
import json
import re
import time
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlencode, urlsplit


AGENT = "Packwise/0.1 (+https://github.com/Shushania/Packwise)"
VV = "ВкусВилл"
BEAUTY = "Белорика"
MCP_HOST = "mcp.vkusvill.ru"
SHOP_HOST = "www.belorika.ru"


@dataclass(frozen=True)
class Result:
    store: str
    title: str
    cents: int
    unit: str
    url: str


def request(host, path, deadline, payload=None, headers=None):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    conn = http.client.HTTPSConnection(host, timeout=min(remaining, 4))
    try:
        head = {"User-Agent": AGENT, "Accept": "application/json"}
        head.update(headers or {})
        body = json.dumps(payload, ensure_ascii=False).encode() if payload else None
        conn.request("POST" if body else "GET", path, body=body, headers=head)
        res = conn.getresponse()
        if res.status == 202 and payload and payload["method"] == "notifications/initialized":
            return {}
        if res.status != 200 or res.headers.get_content_type() != "application/json":
            raise ValueError("Unexpected catalogue response")
        raw = res.read(500001)
        if len(raw) > 500000:
            raise ValueError("Response too long")
        return json.loads(raw, parse_float=Decimal)
    finally:
        conn.close()


FORMS = {
    "яблоки": "яблоко", "яблок": "яблоко", "огурцы": "огурец", "огурцов": "огурец",
    "помидоры": "томат", "помидор": "томат", "томаты": "томат", "картошка": "картофель",
    "бананы": "банан", "апельсины": "апельсин", "мандарины": "мандарин", "груши": "груша",
    "лимоны": "лимон", "яйца": "яйцо", "яиц": "яйцо", "батон": "хлеб", "сыры": "сыр",
    "макароны": "макаронные", "шампуни": "шампунь", "помады": "помада", "кремы": "крем",
}


def tokens(text):
    text = re.sub(r"(?<=\d),(?=\d)", ".", text.casefold().replace("ё", "е"))
    text = re.sub(r"(?<=\d)\s+(?=%)", "", text)
    parts = re.findall(r"[а-яa-z]+|\d+(?:\.\d+)?%?", text)
    return {FORMS.get(p, p) for p in parts} - {
        "для", "с", "от", "и", "в", "на", "из", "по", "мне", "шт", "штук",
    }


def result(store, query, row, cents, unit, url):
    if not isinstance(row["name"], str) or not isinstance(url, str):
        return None
    title = " ".join(html.unescape(row["name"]).split())
    if not title.isprintable() or not 2 <= len(title) <= 165 or re.search(r"[@<>]|https?[:/]", title, re.I):
        return None
    # A store can return substitutes or fuzzy matches, e.g. poultry for mascara.
    required = tokens(query)
    if not required or not required <= tokens(title):
        return None
    if not 0 < cents <= 100_000_000 or cents != int(cents):
        return None
    host, prefix = ("vkusvill.ru", "/goods/") if store == VV else (SHOP_HOST, "/product/")
    target = urlsplit(url)
    if (target.scheme != "https" or target.netloc != host or not target.path.startswith(prefix)
            or target.query or target.fragment or len(url) > 450 or ".." in url
            or not re.fullmatch(r"https://[A-Za-z0-9._/%-]+", url)):
        return None
    return Result(store, title, int(cents), unit, url)


def vkusvill(query, deadline):
    """Only call the search tool in a new anonymous MCP session."""
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}

    def rpc(i, method, params):
        payload = {"jsonrpc": "2.0", "method": method, "params": params}
        if i:
            payload["id"] = i
        response = request(MCP_HOST, "/mcp", deadline, payload, headers)
        if i and (response.get("id") != i or "error" in response):
            raise ValueError("MCP request failed")
        return response.get("result")

    init = rpc(1, "initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                 "clientInfo": {"name": "Packwise", "version": "0.1"}})
    if init["protocolVersion"] != "2025-03-26":
        raise ValueError("Unexpected protocol")
    headers["MCP-Protocol-Version"] = init["protocolVersion"]
    rpc(None, "notifications/initialized", {})
    response = rpc(2, "tools/call", {
        "name": "vkusvill_products_search",
        "arguments": {"q": query, "limit": 10, "vvonly": 0, "mode": "custom",
                      "fields": ["name", "url", "price", "unit"]},
    })
    data = response["structuredContent"]
    if response.get("isError") or data["ok"] is not True:
        raise ValueError("Search unavailable")
    items = data["data"]["items"]
    if not isinstance(items, list):
        raise ValueError("No product list")
    offers = []
    for row in items[:10]:
        try:
            price, unit = row["price"], row["unit"]
            if price["currency"] != "RUB" or unit not in ("шт", "кг", "л") or price.get("discount_info"):
                continue
            amount = price["current"]
            if type(amount) not in (int, Decimal) or not 0 < amount <= 1_000_000:
                continue
            offer = result(VV, query, row, amount * 100, unit, row["url"])
            if offer:
                offers.append(offer)
        except (KeyError, ValueError, TypeError, ArithmeticError, AttributeError):
            continue
    return offers


def belorika(query, deadline):
    params = urlencode({"search": query, "per_page": 12, "stock_status": "instock",
                        "_fields": "name,permalink,prices,is_in_stock,is_purchasable,type"})
    items = request(SHOP_HOST, "/wp-json/wc/store/v1/products?" + params, deadline)
    if not isinstance(items, list):
        raise ValueError("No product list")
    offers = []
    for row in items[:12]:
        try:
            price = row["prices"]
            if (row["is_in_stock"] is not True or row["is_purchasable"] is not True
                    or row["type"] != "simple" or price.get("price_range")
                    or price["currency_code"] != "RUB" or price["currency_minor_unit"] != 2
                    or not re.fullmatch(r"[0-9]{1,9}", price["price"])):
                continue
            offer = result(BEAUTY, query, row, int(price["price"]), "шт", row["permalink"])
            if offer:
                offers.append(offer)
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
    return offers
