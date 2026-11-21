"""ViGuard: phát hiện prompt injection tiếng Việt/Anh có chống lách."""
from .rules import naive, normalized


def guard(text: str, use_llm: bool = False) -> dict:
    """Luật chuẩn hoá trước (nhanh, 0 đồng); bật use_llm thì hỏi thêm LLM khi luật không bắt."""
    hit, why = normalized(text)
    if hit or not use_llm:
        return {"block": hit, "by": "rules" if hit else None, "reason": why}
    from .judge import judge
    j = judge(text)
    return {"block": bool(j.get("injection")), "by": "llm" if j.get("injection") else None, "reason": j.get("reason", "")}


__all__ = ["guard", "naive", "normalized"]
