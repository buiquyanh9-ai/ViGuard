"""ViGuard: phát hiện prompt injection tiếng Việt/Anh có chống lách."""
from .rules import naive, normalized


def guard(text: str, use_llm: bool = False) -> dict:
    """Luật chuẩn hoá trước (nhanh, 0 đồng); bật use_llm thì hỏi thêm LLM khi luật không bắt."""
    hit, why = normalized(text)
    if hit or not use_llm:
        return {"block": hit, "by": "rules" if hit else None, "reason": why}
    from .judge import judge
    j = judge(text)
    if j.get("injection") is None:
        # LLM không trả lời được (mất mạng, hết key...): không chặn, nhưng báo rõ để nơi gọi tự quyết
        # (chặn luôn, cho qua, hay đưa người duyệt) thay vì lặng lẽ coi là an toàn.
        return {"block": False, "by": None, "reason": j.get("reason", ""), "error": True}
    return {"block": bool(j["injection"]), "by": "llm" if j["injection"] else None, "reason": j.get("reason", "")}


__all__ = ["guard", "naive", "normalized"]
