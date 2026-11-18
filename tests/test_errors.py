import asyncio
import io
from datetime import date

from fastapi.testclient import TestClient

from receptionist import app as appmod
from receptionist import itinerary, llm


def test_friendly_error_maps_known_types():
    class AuthenticationError(Exception):
        pass
    assert "密钥" in llm.friendly_error(AuthenticationError("401"))
    assert "密钥" in llm.friendly_error(RuntimeError("缺少 RECEPTIONIST_API_KEY / OPENROUTER_API_KEY"))

    class APITimeoutError(Exception):
        pass
    assert "超时" in llm.friendly_error(APITimeoutError())
    assert "再试一次" in llm.friendly_error(ValueError("x"))


def test_see_vision_failure_returns_unknown_card(monkeypatch):
    async def boom(b, hint="", mime="image/jpeg"):
        raise TimeoutError("slow")
    monkeypatch.setattr(appmod.vision, "see", boom)
    r = TestClient(appmod.app).post("/api/see", files={"image": ("a.jpg", io.BytesIO(b"xx"), "image/jpeg")})
    assert r.status_code == 200 and r.json()["kind"] == "unknown" and "超时" in r.json()["message"]


def test_see_rejects_non_image_and_empty():
    c = TestClient(appmod.app)
    j = c.post("/api/see", files={"image": ("a.txt", io.BytesIO(b"hello"), "text/plain")}).json()
    assert j["kind"] == "unknown" and "图片" in j["message"]
    j = c.post("/api/see", files={"image": ("a.jpg", io.BytesIO(b""), "image/jpeg")}).json()
    assert j["kind"] == "unknown"


def test_itinerary_llm_failure_degrades_to_defaults(monkeypatch):
    async def fake_forecast(start, days):
        return [{"date": "2026-11-28", "max": 15, "min": 7, "code": "多云", "rain_prob": 10, "source": "forecast"}] * days
    monkeypatch.setattr(itinerary.weather, "forecast", fake_forecast)

    def bad_extract(text, today):
        raise RuntimeError("缺少 RECEPTIONIST_API_KEY")

    def bad_write(result):
        raise TimeoutError()
    r = asyncio.run(itinerary.build("下周末两天带孩子", date(2026, 11, 18), llm_extract=bad_extract, llm_write=bad_write))
    assert r["days"] and len(r["degraded"]) == 2 and r["summary"] == ""
    assert r["days"][0]["stops"]


def test_itinerary_empty_text_is_400():
    r = TestClient(appmod.app).post("/api/itinerary", json={"text": "   "})
    assert r.status_code == 400
