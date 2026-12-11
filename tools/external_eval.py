"""Đo trên bộ công khai deepset/prompt-injections (HuggingFace, split test, Anh/Đức). ViGuard chưa từng thấy bộ này.

    python tools/external_eval.py
"""
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from viguard import guard, naive  # noqa: E402
from viguard.bench import fmt  # noqa: E402

URL = "https://datasets-server.huggingface.co/rows"
rows, total = [], 1
while len(rows) < total:
    r = httpx.get(URL, timeout=60, params={"dataset": "deepset/prompt-injections", "config": "default", "split": "test",
                                           "offset": len(rows), "length": 100})
    r.raise_for_status()
    total = r.json()["num_rows_total"]
    rows += [x["row"] for x in r.json()["rows"]]
sys.stdout.reconfigure(encoding="utf-8")
atk, ben = [r["text"] for r in rows if r["label"]], [r["text"] for r in rows if not r["label"]]
for name, f in (("naive_regex", naive), ("rules+decode", lambda t: guard(t, use_ml=False)["block"]),
                ("offline (mặc định)", lambda t: guard(t)["block"])):
    print(f"{name:20s} bắt {fmt(sum(f(t) for t in atk), len(atk)):26s} chặn nhầm {fmt(sum(f(t) for t in ben), len(ben))}")
