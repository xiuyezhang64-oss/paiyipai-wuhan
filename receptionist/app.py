"""武汉数命 SPU 城市 AI 接待员「汉小豚」— FastAPI 服务。

启动：uv run uvicorn receptionist.app:app --port 8765
"""
from __future__ import annotations

import asyncio
import json
import os
import uuid
from collections import OrderedDict
from datetime import date as _date
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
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

from . import amap, ics, itinerary, llm, recognize, sticker, vision  # noqa: E402
from .ratelimit import limit  # noqa: E402
from .kb import get_kb  # noqa: E402
from .trip import plan_trip  # noqa: E402

STATIC = Path(__file__).parent / "static"
ABOUT = json.loads((Path(__file__).parent / "knowledge" / "about.json").read_text(encoding="utf-8"))
app = FastAPI(title="武汉数命 SPU 城市 AI 接待员")


class Msg(BaseModel):
    role: str = Field(max_length=20)
    content: str = Field(max_length=2000)      # 限流按次数算，所以单次输入也要有上限，否则一次请求就能塞满上下文


class ChatReq(BaseModel):
    messages: list[Msg] = Field(min_length=1, max_length=30)


MAX_IMAGE = 5 * 1024 * 1024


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


@app.post("/api/chat", dependencies=[Depends(limit("llm"))])
async def chat(req: ChatReq) -> StreamingResponse:
    msgs = [m.model_dump() for m in req.messages if m.role in ("user", "assistant") and m.content.strip()]
    if not msgs or msgs[-1]["role"] != "user":
        raise HTTPException(400, "last message must be from user")

    async def gen():
        try:
            async for ev in llm.chat_stream(msgs):
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        except Exception as e:  # noqa: BLE001
            yield f"data: {json.dumps({'type': 'error', 'message': llm.friendly_error(e)}, ensure_ascii=False)}\n\n"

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


@app.get("/api/nearby", dependencies=[Depends(limit("nearby"))])
async def nearby(lng: float, lat: float, kw: str = "", cat: str = "吃的", radius: int = 600) -> dict:
    """某一站附近有什么：按类别（吃的/咖啡奶茶/便利店/厕所/药店）或关键词（臭豆腐）。高德周边搜索，按距离排。"""
    kw = kw.strip()[:20]
    radius = max(100, min(radius, 2000))
    r = await amap.nearby(lng, lat, keywords=kw, category=cat, radius=radius)
    r["categories"] = list(amap.CATEGORIES)
    return r


@app.post("/api/see", dependencies=[Depends(limit("llm"))])
async def see(image: UploadFile = File(...), hint: str = Form("")) -> dict:
    hint = (hint or "")[:100]
    if (image.size or 0) > MAX_IMAGE:
        return {"kind": "unknown", "message": "这张图超过 5MB 了，手机拍照时选「小尺寸」或截个图再发我。"}
    data = await image.read(MAX_IMAGE + 1)      # 最多读 5MB+1，不把超大文件整个读进内存
    if len(data) > MAX_IMAGE:
        return {"kind": "unknown", "message": "这张图超过 5MB 了，手机拍照时选「小尺寸」或截个图再发我。"}
    if not data:
        return {"kind": "unknown", "message": "没收到图片，再选一张试试。"}
    mime = image.content_type or "image/jpeg"
    if not mime.startswith("image/"):
        return {"kind": "unknown", "message": "我只认图片（jpg / png / webp），这个文件不是图。"}
    try:
        vr = await vision.see(data, hint, mime)
    except Exception as e:  # noqa: BLE001
        return {"kind": "unknown", "message": "这张我没看成：" + llm.friendly_error(e), "error": type(e).__name__}
    card = recognize.build_card(vr, hint)
    if card["kind"] == "card" and card["type"] in ("landmark", "relic", "food"):
        try:
            intro, caption = await itinerary._maybe_thread(llm.write_card_text, card)
            card["intro"] = card["intro"] or intro
            card["caption"] = caption
        except Exception as e:  # noqa: BLE001
            card.setdefault("warnings", []).append(f"讲解生成失败：{type(e).__name__}")
    if card["kind"] == "card" and card["type"] == "menu":
        lines = card.get("menu_lines") or []
        if lines:
            try:
                lang = "zh" if hint and "中文" in hint else ("ja" if hint and ("日本" in hint or "日语" in hint) else "en")
                card["menu"] = await itinerary._maybe_thread(llm.write_menu, lines, lang)
                card["intro"] = card["menu"].get("tip", "")
            except Exception as e:  # noqa: BLE001
                card.setdefault("warnings", []).append(f"菜单翻译失败：{type(e).__name__}")
        else:
            card["intro"] = "菜单上的字我没读清，试试离近一点、对准光线再拍一张。"
    if card["kind"] == "card" and card["type"] == "poster":
        card["intro"] = ABOUT["community"]["text"] if card["topic"] == "community" else "；".join(ABOUT["saig"]["facts"][:3])
    card["seen"] = {"type": vr.type, "candidates": vr.candidates, "ocr_text": vr.ocr_text[:200]}
    sname = recognize.sticker_name(card)
    if sname:
        card["sticker"] = {"name": sname, "ready": sticker.path_for(sname).exists(), "url": sticker.url_for(sname)}
    return card


class StickerReq(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    kind: str = "landmark"


@app.post("/api/sticker", dependencies=[Depends(limit("sticker"))])
async def sticker_api(req: StickerReq) -> dict:
    """Q 版打卡贴纸。只给知识库里有的名字做（防止被当成免费生图接口），同名全站只生成一次。"""
    if req.name not in recognize.sticker_names():
        return {"error": "这个地方还不在我的手册里，暂时做不了贴纸。"}
    return await sticker.get_or_make(req.name, req.kind)


class ItineraryReq(BaseModel):
    text: str
    today: str | None = None
    choices: dict[str, str] | None = None     # {"hbx": "怕饿"}：决定性问题的答案
    params: dict | None = None                # 上次返回的 params 原样回传 → 不再调模型抽参


_TRIPS: OrderedDict[str, dict] = OrderedDict()   # 最近生成的行程单，供 .ics 下载；内存 LRU


@app.get("/api/itinerary/{trip_id}.ics")
async def itinerary_ics(trip_id: str) -> Response:
    r = _TRIPS.get(trip_id)
    if not r:
        raise HTTPException(404, "这张行程单过期了，重新生成一次再加日历。")
    return Response(ics.build(r, uid_prefix=trip_id), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="wuhan-trip-{trip_id}.ics"'})


@app.post("/api/itinerary", dependencies=[Depends(limit("llm"))])
async def itinerary_api(req: ItineraryReq) -> dict:
    if not req.text.strip():
        raise HTTPException(400, "说一句你的需求，比如「下周末两天带孩子」。")
    try:
        today = _date.fromisoformat(req.today) if req.today else _date.today()
    except ValueError:
        today = _date.today()
    r = await itinerary.build(req.text[:200], today=today, llm_extract=llm.extract_trip_params, llm_write=llm.write_itinerary_summary,
                              choices=req.choices, params_override=req.params)
    tid = uuid.uuid4().hex[:12]
    _TRIPS[tid] = r
    while len(_TRIPS) > 300:
        _TRIPS.popitem(last=False)
    r["id"], r["ics"] = tid, f"/api/itinerary/{tid}.ics"
    return r


@app.exception_handler(Exception)
async def _unhandled(request, exc: Exception):
    return JSONResponse(status_code=500, content={"error": llm.friendly_error(exc), "type": type(exc).__name__})


app.mount("/static", StaticFiles(directory=STATIC), name="static")
