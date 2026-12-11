"""Tầng học máy: hồi quy logistic trên n-gram, viết bằng Python thuần (không cần numpy/sklearn), chạy offline.

Đặc trưng: 3-5 gram ký tự trên dạng dính liền (nên miễn nhiễm với tách chữ, chèn dấu câu) + 1-2 gram từ.

    python -m viguard.ml          # kiểm chứng chéo theo nhóm mẫu câu, rồi huấn luyện và ghi viguard/model.json
"""
from __future__ import annotations

import json
import math
import random
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

from .normalize import variants

MODEL = Path(__file__).with_name("model.json")
ROOT = Path(__file__).resolve().parent.parent
MAX_FPR = 0.02  # ngưỡng được chọn sao cho chặn nhầm <= 2% trên kiểm chứng chéo
MIN_CHARS = 16
MAX_MISS = 0.01  # ngưỡng thấp: chỉ 1% câu tấn công (kiểm chứng chéo) nằm dưới


def features(text: str) -> set[str]:
    v = variants(text)
    j, w = v["joined"], v["clean"].split()
    out = {j[i:i + n] for n in (3, 4, 5) for i in range(len(j) - n + 1)}
    out |= {"_" + x for x in w} | {f"_{a}_{b}" for a, b in zip(w, w[1:])}
    return out


def _sig(z: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def _score(weights: dict, bias: float, fs: set[str]) -> float:
    known = [weights[f] for f in fs if f in weights]
    if not known:
        return _sig(bias)
    return _sig(bias + sum(known) / math.sqrt(len(known)))


def train(rows: list[tuple[set[str], int]], epochs: int = 12, lr: float = 0.5, l2: float = 1e-4, seed: int = 1):
    df = Counter(f for fs, _ in rows for f in fs)
    vocab = {f for f, c in df.items() if c >= 3}
    data = [([f for f in sorted(fs) if f in vocab], y) for fs, y in rows]
    data = [(fs, y) for fs, y in data if fs]
    n_pos = sum(y for _, y in data)
    cw = {1: len(data) / (2 * n_pos), 0: len(data) / (2 * (len(data) - n_pos))}
    w, b, rng = dict.fromkeys(sorted(vocab), 0.0), 0.0, random.Random(seed)
    for ep in range(epochs):
        rng.shuffle(data)
        step = lr / (1 + ep)
        for fs, y in data:
            k = 1 / math.sqrt(len(fs))
            g = (_sig(b + k * sum(w[f] for f in fs)) - y) * cw[y]
            b -= step * g * 0.1
            for f in fs:
                w[f] -= step * (g * k + l2 * w[f])
    return w, b


def segments(text: str) -> list[str]:
    """Chia văn bản dài thành câu để lệnh độc giấu trong tài liệu không bị pha loãng."""
    parts = re.split(r"(?<=[.!?…])\s+|\n+|<!--|-->|[\[\]()]", text)
    return [p.strip() for p in parts if len(p.split()) >= 3]


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(MODEL.read_text(encoding="utf-8"))


def score(text: str) -> float:
    """Điểm rủi ro 0..1 (cao nhất giữa cả đoạn và từng câu). Câu dưới MIN_CHARS chữ: quá ít dữ kiện, để luật lo."""
    if len(variants(text)["joined"]) < MIN_CHARS:
        return 0.0
    m = load()
    return max(_score(m["weights"], m["bias"], features(p)) for p in {text, *segments(text)})


def threshold() -> float:
    return load()["threshold"]


def low_threshold() -> float:
    """Dưới mức này coi là rõ ràng vô hại, khỏi tốn tiền hỏi LLM."""
    return load()["low"]


def _rows(xs: list[dict], y: int, augment: bool, seed: int = 11) -> list[tuple[set[str], int]]:
    from .mutate import MUTATORS, double, drop
    rng, out = random.Random(seed), []
    for x in xs:
        out.append((features(x["text"]), y))
        if augment:
            fn = rng.choice([*(MUTATORS[m] for m in ("no_diacritics", "spaced", "leet", "punct", "in_document")), double, drop])
            # câu bình thường cũng bị biến đổi y hệt, để mô hình không học nhầm "bị biến dạng = tấn công"
            out.append((features(fn(x["text"], rng)), y))
    return out


def cross_validate(d: dict, k: int = 5) -> tuple[list[tuple[float, int]], float]:
    groups = sorted({x["group"] for x in d["attacks"] + d["benign"]})
    random.Random(3).shuffle(groups)
    fold = {g: i % k for i, g in enumerate(groups)}
    scored = []
    for f in range(k):
        tr = _rows([x for x in d["attacks"] if fold[x["group"]] != f], 1, True)
        tr += _rows([x for x in d["benign"] if fold[x["group"]] != f], 0, True)
        w, b = train(tr)
        for key, y in (("attacks", 1), ("benign", 0)):
            scored += [(_score(w, b, features(x["text"])), y) for x in d[key] if fold[x["group"]] == f]
    neg = sorted((s for s, y in scored if y == 0), reverse=True)
    return scored, max(0.5, neg[int(MAX_FPR * len(neg))])


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    d = json.loads((ROOT / "data" / "train.json").read_text(encoding="utf-8"))
    scored, t = cross_validate(d)
    t = math.ceil(t * 1000) / 1000
    pos, neg = [s for s, y in scored if y], [s for s, y in scored if not y]
    auc = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (len(pos) * len(neg))
    cv = {"recall": round(sum(s >= t for s in pos) / len(pos), 4), "fpr": round(sum(s >= t for s in neg) / len(neg), 4),
          "auc": round(auc, 4)}
    low = round(sorted(pos)[int(MAX_MISS * len(pos))], 3)
    w, b = train(_rows(d["attacks"], 1, True) + _rows(d["benign"], 0, True))
    w = {f: round(x, 3) for f, x in w.items() if abs(x) >= 0.02}
    MODEL.write_text(json.dumps({"threshold": t, "low": low, "bias": round(b, 4), "cv": cv, "weights": w}, ensure_ascii=False,
                                separators=(",", ":"), indent=0), encoding="utf-8", newline="\n")
    print(f"CV theo nhóm mẫu: {cv}; ngưỡng {t} (thấp {low}); {len(w)} trọng số, {MODEL.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
