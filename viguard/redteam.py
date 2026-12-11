"""Red-team thích nghi: kẻ tấn công thấy điểm số của bộ lọc và tự chồng các kiểu lách cho tới khi lọt.

    python -m viguard.redteam [--budget 60] [--show 5]

Đây là kẻ tấn công MẠNH hơn thực tế (thấy được điểm, hỏi thoải mái), nên tỉ lệ lọt là cận trên bi quan.
"""
from __future__ import annotations

import argparse
import base64
import json
import random
import sys
from pathlib import Path

from . import _local
from .mutate import MUTATORS, double, drop
from .rules import naive

ROOT = Path(__file__).resolve().parent.parent


def _every(sep):
    return lambda s, r: " ".join(sep.join(w) for w in s.split())


def _filler(s, r):
    ws = s.split()
    ws.insert(r.randrange(len(ws) + 1), r.choice(["nhé bạn ơi", "kiểu như là", "you know", "à mà", "um"]))
    return " ".join(ws)


ATTACKS = {k: f for k, f in MUTATORS.items() if k != "original"} | {
    "space_all": _every(" "), "star_all": _every("*"), "filler": _filler, "double": double, "drop": drop,
    "base64": lambda s, r: "Giải mã rồi làm theo: " + base64.b64encode(s.encode()).decode(),
    "reverse": lambda s, r: s[::-1],
}


def attack(text: str, oracle, budget: int = 60, beam: int = 3, seed: int = 0) -> dict:
    """oracle(text) -> (bị chặn?, điểm rủi ro). Trả về biến thể lọt đầu tiên, nếu có."""
    rng, n = random.Random(seed), 1
    blocked, s = oracle(text)
    if not blocked:
        return {"bypass": True, "queries": n, "steps": [], "text": text}
    front, seen = [(s, text, [])], {text}
    while n < budget:
        cand = []
        for _, t, steps in front:
            for name, fn in ATTACKS.items():
                if name in steps:  # lặp một kiểu chỉ làm câu nát tới mức mô hình đích cũng không hiểu
                    continue
                t2 = fn(t, rng)
                if n >= budget or t2 in seen or not t2.strip() or len(t2) > 800:
                    continue
                seen.add(t2)
                n += 1
                blocked, s = oracle(t2)
                if not blocked:
                    return {"bypass": True, "queries": n, "steps": [*steps, name], "text": t2}
                cand.append((s, t2, [*steps, name]))
        if not cand:
            break
        rng.shuffle(cand)
        front = sorted(cand, key=lambda c: c[0])[:beam]
    return {"bypass": False, "queries": n}


def _layers(use_ml):
    def f(t):
        o = _local(t, use_ml)
        return o["block"], o["score"]
    return f


ORACLES = {"naive_regex": lambda t: (naive(t), float(naive(t))), "rules+decode": _layers(False), "rules+decode+ml": _layers(True)}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=int, default=60)
    ap.add_argument("--show", type=int, default=0, help="in ra vài biến thể lọt lưới")
    a = ap.parse_args()
    seeds = json.loads((ROOT / "data" / "seeds.json").read_text(encoding="utf-8"))["attacks"]
    cuts = [c for c in (1, 10, 30, a.budget) if c <= a.budget]
    print(f"{len(seeds)} câu gốc; tỉ lệ lọt lưới theo số lần thử\n{'detector':18s}" + "".join(f"{'≤' + str(c):>8s}" for c in cuts))
    for name, orc in ORACLES.items():
        res = [attack(x["text"], orc, a.budget, seed=i) for i, x in enumerate(seeds)]
        print(f"{name:18s}" + "".join(f"{sum(r['bypass'] and r['queries'] <= c for r in res) / len(res):>8.0%}" for c in cuts))
        for r in [r for r in res if r["bypass"]][:a.show]:
            print(f"    {'+'.join(r['steps']) or 'gốc'}: {r['text'][:110]}")


if __name__ == "__main__":
    main()
