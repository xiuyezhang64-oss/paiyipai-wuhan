import asyncio
import io
from datetime import date

from fastapi.testclient import TestClient

from receptionist import app as appmod
from receptionist import ics, itinerary, sticker
from receptionist.ratelimit import Limiter


def _fake_wx(monkeypatch):
    async def fake_forecast(start, days):
        return [{"date": "2026-11-28", "max": 15, "min": 7, "code": "多云", "rain_prob": 10, "source": "forecast"}] * days
    monkeypatch.setattr(itinerary.weather, "forecast", fake_forecast)


def test_limiter_per_minute_day_and_global():
    lim = Limiter()
    assert all(lim.check("llm", "1.1.1.1", 3, 0, 0, now=100.0 + i) is None for i in range(3))
    assert "一分钟" in lim.check("llm", "1.1.1.1", 3, 0, 0, now=104.0)
    assert lim.check("llm", "2.2.2.2", 3, 0, 0, now=104.0) is None          # 别的 IP 不受影响
    assert lim.check("llm", "1.1.1.1", 3, 0, 0, now=170.0) is None          # 过了一分钟恢复
    lim2 = Limiter()
    assert lim2.check("llm", "a", 0, 1, 0, now=1000.0) is None and "明天" in lim2.check("llm", "a", 0, 1, 0, now=1001.0)
    lim3 = Limiter()
    assert lim3.check("llm", "a", 0, 0, 1, now=1000.0) is None and "名额" in lim3.check("llm", "b", 0, 0, 1, now=1001.0)


def test_rate_limit_returns_429_with_human_message(monkeypatch):
    monkeypatch.setenv("RATE_LLM_PER_MIN", "2")
    c = TestClient(appmod.app)
    for _ in range(2):
        assert c.post("/api/itinerary", json={"text": "  "}).status_code == 400
    r = c.post("/api/itinerary", json={"text": "  "})
    assert r.status_code == 429 and "一分钟" in r.json()["detail"]


def test_booking_todo_and_ics(monkeypatch):
    _fake_wx(monkeypatch)
    r = asyncio.run(itinerary.build("两天", date(2026, 11, 18), params_override={"must": ["湖北省博物馆"], "days": 2, "start": "2026-11-28"}))
    stops = [s for d in r["days"] for s in d["stops"]]
    museum = next(s for s in stops if s["name"] == "湖北省博物馆")
    assert museum["booking"]["query"] == "湖北省博物馆 预约" and "预约" in museum["booking"]["how"]
    assert any(t["name"] == "湖北省博物馆" for t in r["todo"])
    assert not any(s.get("booking") for s in stops if "无需预约" in (s.get("ticket") or ""))
    text = ics.build(r, "t1")
    assert text.startswith("BEGIN:VCALENDAR") and text.strip().endswith("END:VCALENDAR")
    assert text.count("BEGIN:VEVENT") == text.count("END:VEVENT") >= len(stops) + 1
    unfolded = text.replace("\r\n ", "")
    assert "记得预约：湖北省博物馆" in unfolded and "uri.amap.com/navigation" in unfolded
    assert all(len(line.encode("utf-8")) <= 75 for line in text.split("\r\n"))
    first = r["days"][0]["stops"][0]
    hh, mm = first["start"].split(":")
    assert f"DTSTART:20261128T{int(hh) - 8:02d}{mm}00Z" in text       # 北京时间转 UTC


def test_itinerary_api_serves_ics(monkeypatch):
    _fake_wx(monkeypatch)
    c = TestClient(appmod.app)
    j = c.post("/api/itinerary", json={"text": "明天一天", "params": {"days": 1}}).json()
    assert j["ics"].endswith(".ics") and j["id"]
    r = c.get(j["ics"])
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar") and "BEGIN:VEVENT" in r.text
    assert c.get("/api/itinerary/nope.ics").status_code == 404


def test_sticker_cached_once_and_unknown_name_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(sticker, "DIR", tmp_path)
    monkeypatch.setenv("IMAGE_API_KEY", "k")
    calls = []

    def fake_generate(prompt, reference=None, model=None, timeout=180):
        calls.append(prompt)
        return b"PNGDATA"
    monkeypatch.setattr(sticker.imagegen, "generate", fake_generate)
    monkeypatch.setattr(sticker, "url_for", lambda name: f"/static/gen/stickers/{sticker.key_for(name)}.png")
    c = TestClient(appmod.app)
    a = c.post("/api/sticker", json={"name": "黄鹤楼公园", "kind": "landmark"}).json()
    b = c.post("/api/sticker", json={"name": "黄鹤楼公园", "kind": "landmark"}).json()
    assert a["cached"] is False and b["cached"] is True and a["url"] == b["url"] and len(calls) == 1
    assert "黄鹤楼公园" in calls[0] and "No text" in calls[0]
    bad = c.post("/api/sticker", json={"name": "随便写个东西", "kind": "landmark"}).json()
    assert "error" in bad and len(calls) == 1


def test_sticker_daily_cap(monkeypatch, tmp_path):
    monkeypatch.setattr(sticker, "DIR", tmp_path)
    monkeypatch.setenv("IMAGE_API_KEY", "k")
    monkeypatch.setenv("STICKER_DAILY_CAP", "1")
    sticker._made_today.clear()
    monkeypatch.setattr(sticker.imagegen, "generate", lambda *a, **k: b"x")
    r1 = asyncio.run(sticker.get_or_make("黄鹤楼公园"))
    r2 = asyncio.run(sticker.get_or_make("湖北省博物馆"))
    assert "url" in r1 and "名额" in r2["error"]
    sticker._made_today.clear()


def test_see_card_exposes_sticker(monkeypatch):
    from receptionist.vision import VisionResult

    async def fake_see(b, hint="", mime="image/jpeg"):
        return VisionResult("landmark", [("黄鹤楼", 0.95)], "", "")
    monkeypatch.setattr(appmod.vision, "see", fake_see)

    async def fake_text(card):
        return "讲解", "文案"
    monkeypatch.setattr(appmod.llm, "write_card_text", fake_text)
    j = TestClient(appmod.app).post("/api/see", files={"image": ("a.jpg", io.BytesIO(b"xx"), "image/jpeg")}).json()
    assert j["sticker"]["url"].endswith(".png") and isinstance(j["sticker"]["ready"], bool)
