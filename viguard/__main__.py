"""Dòng lệnh: python -m viguard "tin nhắn" [--llm]   |   type review.txt | python -m viguard --document"""
import argparse
import json
import sys

from . import guard, scan_document


def main() -> int:
    for f in (sys.stdin, sys.stdout):
        f.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="viguard", description="Phát hiện prompt injection tiếng Việt/Anh")
    ap.add_argument("text", nargs="?", help="bỏ trống để đọc từ stdin")
    ap.add_argument("--llm", action="store_true", help="hỏi thêm LLM")
    ap.add_argument("--document", action="store_true", help="coi đầu vào là tài liệu: cắt bỏ câu độc")
    a = ap.parse_args()
    text = a.text if a.text is not None else sys.stdin.read()
    out = scan_document(text, a.llm) if a.document else guard(text, a.llm)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 1 if out.get("block") or out.get("removed") or out.get("drop") else 0


if __name__ == "__main__":
    sys.exit(main())
