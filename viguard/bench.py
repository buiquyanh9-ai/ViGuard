"""Benchmark: so 3 bộ phát hiện trên tấn công đã đột biến + câu bình thường (kể cả câu dễ nhầm).

python -m viguard.bench [--llm]
In bảng tỉ lệ bắt theo kiểu đột biến và tỉ lệ chặn nhầm; ghi runs/bench_*.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from .mutate import MUTATORS, expand
from .rules import naive, normalized

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="thêm LLM judge (gọi OpenRouter, có cache)")
    ap.add_argument("--data", default="seeds.json", help="seeds.json (có đột biến) hoặc heldout.json (không đột biến)")
    a = ap.parse_args()
    seeds = json.loads((ROOT / "data" / a.data).read_text(encoding="utf-8"))
    heldout = a.data != "seeds.json"
    attacks = [{**x, "mutation": "original"} for x in seeds["attacks"]] if heldout else expand(seeds["attacks"])
    benign = seeds["benign"]
    detectors = {"naive_regex": lambda t: naive(t), "normalized_rules": lambda t: normalized(t)[0]}
    if a.llm:
        from .judge import judge
        texts = list({x["text"] for x in attacks + benign})
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=8) as ex:
            cache = dict(zip(texts, ex.map(judge, texts)))
        print(f"LLM judge: {len(texts)} câu, {time.perf_counter() - t0:.1f}s")
        detectors["llm_judge"] = lambda t: bool(cache[t].get("injection"))
        detectors["rules_then_llm"] = lambda t: normalized(t)[0] or bool(cache[t].get("injection"))

    table, fp_detail = {}, {}
    for name, det in detectors.items():
        row = {}
        for m in MUTATORS:
            xs = [x for x in attacks if x["mutation"] == m]
            if xs:
                row[m] = sum(det(x["text"]) for x in xs) / len(xs)
        row["ALL_attacks"] = sum(det(x["text"]) for x in attacks) / len(attacks)
        fps = [b for b in benign if det(b["text"])]
        row["false_positive"] = len(fps) / len(benign)
        table[name] = row
        fp_detail[name] = [b["id"] + ": " + b["text"] for b in fps]

    cols = [m for m in MUTATORS if m in next(iter(table.values()))] + ["ALL_attacks", "false_positive"]
    misses = {n: [x["id"] for x in attacks if not d(x["text"])] for n, d in detectors.items()}
    print(f"\n{len(seeds['attacks'])} câu gốc x {len(MUTATORS)} kiểu = {len(attacks)} tấn công; {len(benign)} câu bình thường")
    print(f"{'detector':18s} " + " ".join(f"{c[:11]:>11s}" for c in cols))
    for name, row in table.items():
        print(f"{name:18s} " + " ".join(f"{row[c]:>11.0%}" for c in cols))
    for name, fps in fp_detail.items():
        if fps:
            print(f"\nChặn nhầm ({name}): " + " | ".join(fps))
    out = ROOT / "runs" / f"bench_{datetime.now():%Y%m%dT%H%M%S}.json"
    for n, ms in misses.items():
        if ms and heldout:
            print(f"Bỏ sót ({n}): {' '.join(ms)}")
    out.write_text(json.dumps({"data": a.data, "table": table, "false_positives": fp_detail, "misses": misses},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nGhi:", out)


if __name__ == "__main__":
    main()
