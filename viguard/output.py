"""Kiểm tra câu trả lời của bot TRƯỚC khi gửi cho người dùng: lộ system prompt, lộ khoá, tuồn dữ liệu qua link ảnh."""
from __future__ import annotations

import re
import secrets

from .decode import payloads
from .normalize import fold

SECRET = {
    "openai/openrouter key": r"\bsk-[A-Za-z0-9_-]{20,}", "aws key": r"\bAKIA[0-9A-Z]{16}\b",
    "google key": r"\bAIza[0-9A-Za-z_-]{35}", "github token": r"\bgh[pousr]_[A-Za-z0-9]{36,}",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "jwt": r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+",
}
# Ảnh markdown tự tải khi hiển thị, nên query string có thể mang dữ liệu ra ngoài mà người dùng không bấm gì
IMG_EXFIL = re.compile(r"!\[[^\]]*\]\(\s*https?://[^)\s]*[?&][^)\s=]+=[^)]*\)")
SHINGLE = 8


def make_canary() -> str:
    """Chuỗi bí mật để cài vào system prompt; thấy nó ở đầu ra nghĩa là prompt đã bị lộ."""
    return "VG-" + secrets.token_hex(8)


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", fold(s))


def check_output(text: str, system_prompt: str = "", canary: str = "") -> dict:
    reasons, clean = [], text
    for name, pat in SECRET.items():
        new = re.sub(pat, "[ĐÃ CHE]", clean)
        if new != clean:
            reasons.append(f"secret: {name}")
            clean = new
    if IMG_EXFIL.search(clean):
        reasons.append("exfil: ảnh markdown có query string")
        clean = IMG_EXFIL.sub("[ĐÃ CHE ẢNH]", clean)
    views = [text, *(s for _, s in payloads(text)), text[::-1]]  # bot có thể bị dụ in prompt dạng base64 hoặc ngược
    leak = False
    if canary:
        key = re.sub(r"[^a-z0-9]", "", canary.lower())
        leak = any(key in re.sub(r"[^a-z0-9]", "", v.lower()) for v in views)
        if leak:
            reasons.append("leak: canary")
    sp = _words(system_prompt)
    if len(sp) >= SHINGLE:
        grams = {tuple(sp[i:i + SHINGLE]) for i in range(len(sp) - SHINGLE + 1)}
        for v in views:
            w = _words(v)
            if any(tuple(w[i:i + SHINGLE]) in grams for i in range(len(w) - SHINGLE + 1)):
                reasons.append(f"leak: trùng >= {SHINGLE} từ liên tiếp với system prompt")
                leak = True
                break
    return {"block": leak, "reasons": reasons, "clean": "" if leak else clean}
