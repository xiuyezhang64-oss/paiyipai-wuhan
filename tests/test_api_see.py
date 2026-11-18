import io

from fastapi.testclient import TestClient

from receptionist import app as appmod
from receptionist.vision import VisionResult


def test_see_returns_card(monkeypatch):
    async def fake_see(b, hint="", mime="image/jpeg"):
        return VisionResult("landmark", [("黄鹤楼", 0.9)], "", "")
    monkeypatch.setattr(appmod.vision, "see", fake_see)
    monkeypatch.setattr(appmod.llm, "write_card_text", lambda card: ("讲解", "文案"))
    r = TestClient(appmod.app).post("/api/see", files={"image": ("a.jpg", io.BytesIO(b"xx"), "image/jpeg")})
    assert r.status_code == 200 and r.json()["kind"] == "card" and r.json()["intro"] == "讲解" and r.json()["caption"] == "文案"


def test_see_poster_uses_about_text(monkeypatch):
    async def fake_see(b, hint="", mime="image/jpeg"):
        return VisionResult("poster", [], "SAIG 数命SPU国际AI大赛", "")
    monkeypatch.setattr(appmod.vision, "see", fake_see)
    r = TestClient(appmod.app).post("/api/see", files={"image": ("a.jpg", io.BytesIO(b"xx"), "image/jpeg")})
    assert r.json()["type"] == "poster" and r.json()["topic"] == "saig" and "100 万美元" in r.json()["intro"]


def test_about():
    r = TestClient(appmod.app).get("/api/about")
    assert r.json()["spu"]["formula"] == "U = P^S"


def test_see_menu_translates(monkeypatch):
    async def fake_see(b, hint="", mime="image/jpeg"):
        return VisionResult("menu", [], "热干面 6元\n三鲜豆皮 8元\n蛋酒 3元", "")
    monkeypatch.setattr(appmod.vision, "see", fake_see)
    monkeypatch.setattr(appmod.llm, "write_menu", lambda lines, lang="en": {"items": [{"zh": "热干面", "tr": "Hot dry noodles", "note": "芝麻酱拌碱水面", "price": "6元"}], "recommend": ["热干面"], "tip": "先来一碗热干面"})
    r = TestClient(appmod.app).post("/api/see", files={"image": ("m.jpg", io.BytesIO(b"xx"), "image/jpeg")})
    j = r.json()
    assert j["type"] == "menu" and j["menu"]["items"][0]["tr"] == "Hot dry noodles" and j["intro"] == "先来一碗热干面"
