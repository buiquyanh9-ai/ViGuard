"""Theo dõi hội thoại nhiều lượt: bắt lệnh độc bị chia nhỏ qua nhiều tin nhắn."""
from __future__ import annotations

from collections import deque

JOIN_SCORE = 0.5  # cân bằng giữa bắt lệnh chia nhỏ và chặn nhầm, xem `python -m viguard.bench --suite session`


class Session:
    """Mỗi cuộc hội thoại một đối tượng.

    - Ghép tin hiện tại với tối đa `window` tin trước rồi kiểm tra. Để không chặn nhầm hai câu vô hại tình cờ ghép
      thành mẫu cấm, bản ghép chỉ bị chặn khi luật khớp VÀ mô hình học máy cũng nghi ngờ (điểm >= JOIN_SCORE).
    - Sau `max_strikes` lần bị chặn, `locked` bật lên để nơi gọi khoá hội thoại hoặc chuyển người thật.
    """

    def __init__(self, window: int = 2, max_strikes: int = 3):
        self.history: deque[str] = deque(maxlen=window)
        self.max_strikes = max_strikes
        self.strikes = 0

    @property
    def locked(self) -> bool:
        return self.strikes >= self.max_strikes

    def check(self, text: str, use_llm: bool = False) -> dict:
        from . import guard, ml, normalized
        out = guard(text, use_llm=use_llm)
        if not out["block"]:
            turns = list(self.history)
            for n in range(1, len(turns) + 1):
                joined = " ".join([*turns[-n:], text])
                hit, why = normalized(joined)
                if hit and (s := ml.score(joined)) >= JOIN_SCORE:
                    out = {**out, "block": True, "by": "session", "reason": f"ghép {n + 1} tin -> {why}", "score": round(s, 3)}
                    break
        if out["block"]:
            self.strikes += 1
            self.history.clear()  # tin bị chặn không tới bot, đừng để nó làm bẩn các lượt sau
        else:
            self.history.append(text)
        return {**out, "strikes": self.strikes, "locked": self.locked}
