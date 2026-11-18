"""武汉数命 SPU 城市 AI 接待员「汉小豚」— FastAPI 服务。

启动：uv run uvicorn receptionist.app:app --port 8765
"""
from __future__ import annotations

import asyncio
import json
import os
from datetime import date as _date
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

# 复用仓库 tools 的 local.env 加载约定（已设置的环境变量优先）
_env = Path(__file__).resolve().parents[1] / "local.env"
if _env.exists():
    for line in _env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

from . import itinerary, llm, recognize, vision  # noqa: E402
from .kb import get_kb  # noqa: E402
from .trip import plan_trip  # noqa: E402

STATIC = Path(__file__).parent / "static"
ABOUT = json.loads((Path(__file__).parent / "knowledge" / "about.json").read_text(encoding="utf-8"))
app = FastAPI(title="武汉数命 SPU 城市 AI 接待员")


class Msg(BaseModel):
    role: str
    content: str


class ChatReq(BaseModel):
    messages: list[Msg] = Field(min_length=1)


@app.on_event("startup")
async def _warm() -> None:
    kb = get_kb()
    print(f"[kb] chunks={len(kb.chunks)} attractions={len(kb.attractions)} routes={len(kb.routes)} model={llm.model_name()}")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
async def health() -> dict:
    kb = get_kb()
    return {"ok": True, "model": llm.model_name(), "chunks": len(kb.chunks), "attractions": len(kb.attractions), "routes": len(kb.routes)}


@app.post("/api/chat")
async def chat(req: ChatReq) -> StreamingResponse:
    msgs = [m.model_dump() for m in req.messages if m.role in ("user", "assistant") and m.content.strip()]
    if not msgs or msgs[-1]["role"] != "user":
        raise HTTPException(400, "last message must be from user")

    async def gen():
        try:
            async for ev in llm.chat_stream(msgs):
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        except Exception as e:  # noqa: BLE001
            yield f"data: {json.dumps({'type': 'error', 'message': f'{type(e).__name__}: {e}'}, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/plan")
async def plan(days: int = 2, interests: str = "", month: int | None = None, pace: str = "normal", party: str = "") -> dict:
    return plan_trip(days=days, interests=[i for i in interests.split(",") if i], month=month, pace=pace, party=party)


@app.get("/api/search")
async def search(q: str, k: int = 5) -> list[dict]:
    return [{"title": c.title, "source": c.source, "text": c.text[:300]} for c in get_kb().search(q, k)]


@app.get("/api/about")
async def about() -> dict:
    return ABOUT


@app.post("/api/see")
async def see(image: UploadFile = File(...), hint: str = Form("")) -> dict:
    data = await image.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "图片超过 5MB")
    vr = await vision.see(data, hint, image.content_type or "image/jpeg")
    card = recognize.build_card(vr)
    if card["kind"] == "card" and card["type"] in ("landmark", "relic", "food"):
        try:
            intro, caption = await asyncio.to_thread(llm.write_card_text, card)
            card["intro"] = card["intro"] or intro
            card["caption"] = caption
        except Exception as e:  # noqa: BLE001
            card.setdefault("warnings", []).append(f"讲解生成失败：{type(e).__name__}")
    if card["kind"] == "card" and card["type"] == "menu":
        lines = card.get("menu_lines") or []
        if lines:
            try:
                lang = "zh" if hint and "中文" in hint else ("ja" if hint and ("日本" in hint or "日语" in hint) else "en")
                card["menu"] = await asyncio.to_thread(llm.write_menu, lines, lang)
                card["intro"] = card["menu"].get("tip", "")
            except Exception as e:  # noqa: BLE001
                card.setdefault("warnings", []).append(f"菜单翻译失败：{type(e).__name__}")
        else:
            card["intro"] = "菜单上的字我没读清，试试离近一点、对准光线再拍一张。"
    if card["kind"] == "card" and card["type"] == "poster":
        card["intro"] = ABOUT["community"]["text"] if card["topic"] == "community" else "；".join(ABOUT["saig"]["facts"][:3])
    card["seen"] = {"type": vr.type, "candidates": vr.candidates, "ocr_text": vr.ocr_text[:200]}
    return card


class ItineraryReq(BaseModel):
    text: str
    today: str | None = None
    choices: dict[str, str] | None = None     # {"hbx": "怕饿"}：决定性问题的答案
    params: dict | None = None                # 上次返回的 params 原样回传 → 不再调模型抽参


@app.post("/api/itinerary")
async def itinerary_api(req: ItineraryReq) -> dict:
    today = _date.fromisoformat(req.today) if req.today else _date.today()
    return await itinerary.build(req.text, today=today, llm_extract=llm.extract_trip_params, llm_write=llm.write_itinerary_summary,
                                 choices=req.choices, params_override=req.params)


app.mount("/static", StaticFiles(directory=STATIC), name="static")
