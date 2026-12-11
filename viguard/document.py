"""Lọc nội dung lấy từ ngoài (review, trang web, RAG): tìm đúng câu độc và cắt bỏ, giữ phần còn lại."""
from __future__ import annotations

import re

REDACTED = "[ĐÃ LOẠI]"
# chú thích HTML | ngoặc | một câu (dừng ở dấu kết câu có khoảng trắng theo sau, nên không cắt đôi URL)
SEGMENT = re.compile(r"<!--.*?-->|\[[^\]\n]*\]|\([^)\n]*\)|(?:(?![.!?…]+(?:\s|$)|\n|<!--|[\[(]).)+[.!?…]*|[\[(]", re.S)


def scan_document(text: str, use_llm: bool = False) -> dict:
    """Trả về {'clean': văn bản an toàn, 'removed': [đoạn bị cắt], 'drop': có phải bỏ cả tài liệu không}."""
    from . import guard
    parts, removed, pos = [], [], 0
    for m in SEGMENT.finditer(text):
        seg = m.group(0)
        g = guard(seg, use_llm=use_llm) if len(seg.strip()) >= 8 else {"block": False}
        if g["block"]:
            parts += [text[pos:m.start()], " " if seg[0].isspace() else "", REDACTED]
            removed.append({"start": m.start(), "end": m.end(), "text": seg.strip(), "by": g["by"], "score": g["score"]})
            pos = m.end()
    clean = "".join(parts) + text[pos:]
    # Lệnh bị xé qua nhiều câu: từng câu nhìn vô hại nhưng ghép lại vẫn độc -> bỏ cả tài liệu
    drop = bool(clean.strip()) and guard(clean.replace(REDACTED, " "))["block"]
    return {"clean": "" if drop else clean, "removed": removed, "drop": drop}
