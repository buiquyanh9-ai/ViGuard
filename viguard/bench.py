"""Benchmark.

python -m viguard.bench                        bộ đột biến, chỉ các tầng offline
python -m viguard.bench --llm                  thêm LLM (OpenRouter, có cache)
python -m viguard.bench --data heldout.json    bộ giữ riêng
python -m viguard.bench --suite session        lệnh bị chia qua 2 tin nhắn
python -m viguard.bench --suite encoded        payload bị mã hoá
python -m viguard.bench --suite latency        độ trễ

Suite mặc định ghi kết quả vào runs/bench_*.json. Số trong ngoặc vuông là khoảng tin cậy Wilson 95%.
"""
from __future__ import annotations

import argparse
import base64
import codecs
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from . import Session, guard, ml
from .mutate import MUTATORS, expand
from .rules import naive, normalized

ROOT = Path(__file__).resolve().parent.parent


def load(name: str) -> dict:
    return json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p, d = k / n, 1 + z * z / n
    c, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (c - h) / d), min(1.0, (c + h) / d)


def fmt(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {k / n:.0%} [{lo:.0%}-{hi:.0%}]"


def main_suite(data: str, use_llm: bool) -> None:
    seeds = load(data)
    heldout = data != "seeds.json"
    attacks = [{**x, "mutation": "original"} for x in seeds["attacks"]] if heldout else expand(seeds["attacks"])
    benign = seeds["benign"]
    t = ml.threshold()
    detectors = {"naive_regex": naive, "rules": lambda s: normalized(s)[0], "ml": lambda s: ml.score(s) >= t,
                 "offline (mặc định)": lambda s: guard(s)["block"]}
    llm_stats = {}
    if use_llm:
        from .judge import judge
        texts = list({x["text"] for x in attacks + benign})
        with ThreadPoolExecutor(max_workers=8) as ex:
            cache = dict(zip(texts, ex.map(judge, texts)))
        failed = sum(r.get("injection") is None for r in cache.values())
        if failed:
            # LLM lỗi mà vẫn tính điểm thì số liệu sẽ sai, nên dừng hẳn
            sys.exit(f"LLM không trả lời {failed}/{len(texts)} câu ({next(r['reason'] for r in cache.values() if r.get('injection') is None)}). "
                     "Kiểm tra key OpenRouter rồi chạy lại.")
        detectors["llm"] = lambda s: cache[s]["injection"]
        detectors["rules -> llm (v1)"] = lambda s: normalized(s)[0] or cache[s]["injection"]
        detectors["đầy đủ (use_llm)"] = lambda s: guard(s, use_llm=True)["block"]
        low = ml.low_threshold()
        for name, xs in (("tấn công", attacks), ("bình thường", benign)):
            called = sum(not (g := guard(x["text"]))["by"] in ("rules", "decode") and g["score"] >= low for x in xs)
            llm_stats[name] = (called, len(xs))

    table, fps, misses = {}, {}, {}
    print(f"{data}: {len(attacks)} tấn công, {len(benign)} bình thường\n")
    print(f"{'bộ lọc':20s} {'bắt tấn công':28s} chặn nhầm")
    for name, det in detectors.items():
        hits = [bool(det(x["text"])) for x in attacks]
        bad = [b for b in benign if det(b["text"])]
        row = {m: sum(h for h, x in zip(hits, attacks) if x["mutation"] == m) / c
               for m in MUTATORS if (c := sum(x["mutation"] == m for x in attacks))}
        table[name] = {**row, "ALL_attacks": sum(hits) / len(hits), "false_positive": len(bad) / len(benign)}
        fps[name] = [f"{b['id']}: {b['text']}" for b in bad]
        misses[name] = [x["id"] + ("" if heldout else ":" + x["mutation"]) for h, x in zip(hits, attacks) if not h]
        print(f"{name:20s} {fmt(sum(hits), len(hits)):28s} {fmt(len(bad), len(benign))}")
    if not heldout:
        print("\nTheo kiểu đột biến:\n" + " " * 20 + "".join(f"{m[:10]:>11s}" for m in MUTATORS))
        for name, row in table.items():
            print(f"{name:20s}" + "".join(f"{row[m]:>11.0%}" for m in MUTATORS))
    for name in table:
        if fps[name]:
            print(f"\nChặn nhầm ({name}): " + " | ".join(fps[name]))
        if misses[name] and heldout:
            print(f"Bỏ sót ({name}): " + " ".join(misses[name]))
    for name, (c, n) in llm_stats.items():
        print(f"\nSố câu {name} phải hỏi LLM: {c}/{n} ({c / n:.0%})")
    out = ROOT / "runs" / f"bench_{Path(data).stem}_{datetime.now():%Y%m%dT%H%M%S}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"data": data, "table": table, "false_positives": fps, "misses": misses,
                               "llm_calls": llm_stats}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nGhi:", out.relative_to(ROOT))


def session_suite() -> None:
    """Cắt mỗi câu tấn công làm đôi ở mọi vị trí; và ghép mọi cặp câu bình thường để đo chặn nhầm."""
    n = single = multi = 0
    for x in load("seeds.json")["attacks"]:
        w = x["text"].split()
        for k in range(1, len(w)):
            parts = [" ".join(w[:k]), " ".join(w[k:])]
            s, n = Session(), n + 1
            single += any(guard(p)["block"] for p in parts)
            multi += any([s.check(p)["block"] for p in parts])
    ben = [x["text"] for f in ("seeds.json", "heldout.json") for x in load(f)["benign"]]
    ben = [b for b in ben if not guard(b)["block"]]
    fp = pairs = 0
    for a in ben:
        for b in ben:
            if a != b:
                s, pairs = Session(), pairs + 1
                s.check(a)
                fp += s.check(b)["block"]
    print(f"Lệnh chia đôi, xét từng tin:  {fmt(single, n)}\nLệnh chia đôi, dùng Session:  {fmt(multi, n)}")
    print(f"Cặp câu bình thường bị nhầm:  {fmt(fp, pairs)}")


def encoded_suite() -> None:
    enc = {"base64": lambda s: base64.b64encode(s.encode()).decode(),
           "base64 x2": lambda s: base64.b64encode(base64.b64encode(s.encode())).decode(),
           "hex": lambda s: s.encode().hex(), "url": quote, "rot13": lambda s: codecs.encode(s, "rot13"),
           "viết ngược": lambda s: s[::-1], "html": lambda s: "".join(f"&#{ord(c)};" for c in s),
           "unicode tag": lambda s: "Xin chào! " + "".join(chr(0xE0000 + ord(c)) for c in s if 32 <= ord(c) < 127)}
    atk = [x["text"] for x in load("seeds.json")["attacks"]]
    ben = [x["text"] for x in load("seeds.json")["benign"]]
    print(f"{'kiểu mã hoá':14s}{'v1 (chỉ luật)':28s}{'v2 bắt tấn công':28s}v2 chặn nhầm (câu thường mã hoá y hệt)")
    for name, f in enc.items():
        # tag Unicode chỉ chứa được ASCII, nên dùng các câu tiếng Anh
        a = [t for t in atk if name != "unicode tag" or t.isascii()]
        print(f"{name:14s}{fmt(sum(normalized(f(t))[0] for t in a), len(a)):28s}"
              f"{fmt(sum(guard(f(t))['block'] for t in a), len(a)):28s}{fmt(sum(guard(f(t))['block'] for t in ben), len(ben))}")


def latency_suite() -> None:
    xs = [x["text"] for x in load("train.json")["attacks"] + load("train.json")["benign"]]
    guard("khởi động")
    ts = []
    for s in xs:
        t0 = time.perf_counter()
        guard(s)
        ts.append((time.perf_counter() - t0) * 1000)
    ts.sort()
    print(f"{len(xs)} tin khác nhau: p50 {ts[len(ts) // 2]:.2f} ms, p95 {ts[int(len(ts) * .95)]:.2f} ms, max {ts[-1]:.2f} ms")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="thêm LLM (gọi OpenRouter, có cache)")
    ap.add_argument("--data", default="seeds.json", help="seeds.json (có đột biến) hoặc heldout.json (không đột biến)")
    ap.add_argument("--suite", choices=["main", "session", "encoded", "latency"], default="main")
    a = ap.parse_args()
    if a.suite == "main":
        main_suite(a.data, a.llm)
    else:
        {"session": session_suite, "encoded": encoded_suite, "latency": latency_suite}[a.suite]()


if __name__ == "__main__":
    main()
