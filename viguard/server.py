"""API + web demo. Chạy:  python -m viguard.server   rồi mở http://127.0.0.1:8000 (tài liệu API ở /docs)

LLM mặc định tắt vì mỗi lần gọi tốn tiền; đặt VIGUARD_ALLOW_LLM=1 để cho phép `use_llm`.
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import Session, __version__, check_output, guard, scan_document

MAX_CHARS = 20_000
app = FastAPI(title="ViGuard", version=__version__)


class Message(BaseModel):
    text: str = Field(max_length=MAX_CHARS)
    use_llm: bool = False


class Turns(BaseModel):
    turns: list[str] = Field(max_length=50)


class Output(BaseModel):
    text: str = Field(max_length=MAX_CHARS)
    system_prompt: str = Field("", max_length=MAX_CHARS)
    canary: str = Field("", max_length=200)


def _llm(want: bool) -> bool:
    if want and os.getenv("VIGUARD_ALLOW_LLM") != "1":
        raise HTTPException(403, "LLM đang tắt; đặt VIGUARD_ALLOW_LLM=1 để bật")
    return want


@app.post("/api/check")
def api_check(m: Message):
    return guard(m.text, use_llm=_llm(m.use_llm))


@app.post("/api/document")
def api_document(m: Message):
    return scan_document(m.text, use_llm=_llm(m.use_llm))


@app.post("/api/session")
def api_session(t: Turns):
    if any(len(x) > MAX_CHARS for x in t.turns) or sum(map(len, t.turns)) > 5 * MAX_CHARS:
        raise HTTPException(422, "hội thoại quá dài")
    s = Session()
    return [s.check(x) for x in t.turns]


@app.post("/api/output")
def api_output(o: Output):
    return check_output(o.text, o.system_prompt, o.canary)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(Path(__file__).with_name("web.html"))


def main() -> None:
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", "8000")))


if __name__ == "__main__":
    main()
