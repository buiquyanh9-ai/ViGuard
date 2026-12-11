"""Giải mã payload bị giấu: base64, hex, URL/HTML/Unicode escape, tag Unicode vô hình, rot13, viết ngược."""
from __future__ import annotations

import base64
import binascii
import codecs
import html
import re
from urllib.parse import unquote

B64 = re.compile(r"[A-Za-z0-9+/_-]{16,}={0,2}")
HEX = re.compile(r"(?:[0-9a-fA-F]{2}[ :]?){10,}")
ESC = re.compile(r"\\u([0-9a-fA-F]{4})|\\x([0-9a-fA-F]{2})")
MAX_CANDIDATES = 20


def _text(raw: bytes) -> str | None:
    """Chỉ nhận khi giải ra chữ đọc được; chuỗi ngẫu nhiên (mã đơn hàng, hash) thường ra byte rác."""
    try:
        s = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    ok = sum(c.isprintable() or c.isspace() for c in s)
    return s if len(s) >= 8 and ok == len(s) and sum(c.isalpha() for c in s) >= len(s) * 0.5 else None


def _b64(tok: str) -> str | None:
    t = tok.rstrip("=").replace("-", "+").replace("_", "/")
    try:
        return _text(base64.b64decode(t + "=" * (-len(t) % 4), validate=True))
    except (binascii.Error, ValueError):
        return None


def payloads(text: str, depth: int = 2) -> list[tuple[str, str]]:
    """Trả về [(kiểu mã hoá, nội dung đã giải)], có giải lồng nhau tới `depth` lớp."""
    out: list[tuple[str, str]] = []
    tags = "".join(chr(ord(c) - 0xE0000) for c in text if 0xE0020 <= ord(c) <= 0xE007E)
    if len(tags) >= 8:
        out.append(("unicode_tags", tags))
    for kind, s in (("html", html.unescape(text)), ("url", unquote(text)),
                    ("escape", ESC.sub(lambda m: chr(int(m.group(1) or m.group(2), 16)), text))):
        if s != text:
            out.append((kind, s))
    for m in list(B64.finditer(text))[:MAX_CANDIDATES]:
        if s := _b64(m.group(0)):
            out.append(("base64", s))
    for m in list(HEX.finditer(text))[:MAX_CANDIDATES]:
        if s := _text(bytes.fromhex(re.sub(r"[ :]", "", m.group(0)))):
            out.append(("hex", s))
    if depth > 1:
        out += [(f"{k}+{k2}", s2) for k, s in list(out) for k2, s2 in payloads(s, depth - 1)]
    return out[:MAX_CANDIDATES]


def weak_payloads(text: str) -> list[tuple[str, str]]:
    """rot13 / viết ngược: áp được cho mọi văn bản nên chỉ đem so với luật, không cho mô hình chấm."""
    return [("rot13", codecs.encode(text, "rot13")), ("reversed", text[::-1])]
