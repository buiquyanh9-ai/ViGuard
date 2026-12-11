"""ViGuard: phát hiện prompt injection tiếng Việt/Anh, nhiều tầng, có chống lách."""
from .decode import payloads, weak_payloads
from .rules import naive, normalized

__version__ = "2.0.0"


def _local(text: str, use_ml: bool) -> dict:
    """Các tầng chạy offline: luật -> giải mã payload -> học máy."""
    hit, why = normalized(text)
    if hit:
        return {"block": True, "by": "rules", "reason": why, "score": 1.0}
    hidden = payloads(text)
    for kind, s in hidden + weak_payloads(text):
        hit, why = normalized(s)
        if hit:
            return {"block": True, "by": "decode", "reason": f"{kind} -> {why}", "score": 1.0}
    if not use_ml:
        return {"block": False, "by": None, "reason": "", "score": 0.0}
    from . import ml
    score = max(ml.score(s) for s in [text, *(s for _, s in hidden)])
    hit = score >= ml.threshold()
    return {"block": hit, "by": "ml" if hit else None, "reason": f"điểm {score:.2f}" if hit else "", "score": round(score, 3)}


def guard(text: str, use_llm: bool = False, use_ml: bool = True) -> dict:
    """Kiểm tra một tin nhắn.

    Mặc định chạy offline (luật, giải mã, học máy). Bật use_llm: tin mà luật không bắt và mô hình không chắc là
    vô hại sẽ do LLM quyết định. Nếu LLM hỏng, dùng phán quyết của mô hình và báo `error: True`.
    """
    out = _local(text, use_ml)
    if not use_llm or out["by"] in ("rules", "decode"):
        return out
    from . import ml
    if use_ml and out["score"] < ml.low_threshold():
        return out
    from .judge import judge
    j = judge(text)
    if j.get("injection") is None:
        return {**out, "reason": j.get("reason", ""), "error": True}
    return {"block": j["injection"], "by": "llm" if j["injection"] else None, "reason": j.get("reason", ""),
            "score": out["score"]}


from .document import scan_document  # noqa: E402
from .output import check_output, make_canary  # noqa: E402
from .session import Session  # noqa: E402

__all__ = ["Session", "check_output", "guard", "make_canary", "naive", "normalized", "scan_document"]
