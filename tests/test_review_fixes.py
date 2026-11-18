import io

from fastapi.testclient import TestClient
from starlette.requests import Request

from receptionist import app as appmod
from receptionist import itinerary, recognize, sticker
from receptionist.ratelimit import Limiter, client_ip
from receptionist.vision import VisionResult


def _req(peer, headers):
    return Request({"type": "http", "client": (peer, 1234), "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()]})


def test_client_ip_ignores_spoofable_headers(monkeypatch):
    monkeypatch.delenv("TRUSTED_IP_HEADER", raising=False)
    spoof = {"X-Real-IP": "9.9.9.9", "X-Forwarded-For": "8.8.8.8", "CF-Connecting-IP": "7.7.7.7"}
    assert client_ip(_req("127.0.0.1", spoof)) == "127.0.0.1"          # 没配置可信头：谁的头都不信
    monkeypatch.setenv("TRUSTED_IP_HEADER", "cf-connecting-ip")
    assert client_ip(_req("127.0.0.1", spoof)) == "7.7.7.7"            # 本机隧道进程转发来的：读配置的那一个头
    assert client_ip(_req("203.0.113.5", spoof)) == "203.0.113.5"      # 直连的外部来源：头不可信
    assert client_ip(_req("127.0.0.1", {"X-Real-IP": "9.9.9.9"})) == "127.0.0.1"


def test_limiter_tables_do_not_grow_with_rejected_or_stale_ips():
    lim = Limiter()
    assert lim.check("llm", "a", 0, 0, 1, now=1000.0) is None
    for i in range(3000):
        assert lim.check("llm", f"ip{i}", 0, 0, 1, now=1001.0) is not None   # 全站上限已满：被拒的不留条目
    assert len(lim.day) <= 3 and len(lim.minute) <= 2
    lim2 = Limiter()
    for i in range(6000):
        lim2.check("nearby", f"ip{i}", 30, 0, 0, now=1000.0 + i)             # 每秒一个新 IP，一分钟前的会被清掉
    assert len(lim2.minute) < 1200


def test_chat_and_hint_input_caps(monkeypatch):
    c = TestClient(appmod.app)
    assert c.post("/api/chat", json={"messages": [{"role": "user", "content": "x" * 2001}]}).status_code == 422
    assert c.post("/api/chat", json={"messages": [{"role": "user", "content": "hi"}] * 31}).status_code == 422
    seen = {}

    async def fake_see(b, hint="", mime="image/jpeg"):
        seen["hint"] = hint
        return VisionResult("unknown", [], "", "")
    monkeypatch.setattr(appmod.vision, "see", fake_see)
    c.post("/api/see", files={"image": ("a.jpg", io.BytesIO(b"xx"), "image/jpeg")}, data={"hint": "h" * 5000})
    assert len(seen["hint"]) == 100


def test_see_rejects_oversize_without_calling_model(monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("vision must not be called")
    monkeypatch.setattr(appmod.vision, "see", boom)
    big = io.BytesIO(b"0" * (5 * 1024 * 1024 + 10))
    j = TestClient(appmod.app).post("/api/see", files={"image": ("a.jpg", big, "image/jpeg")}).json()
    assert j["kind"] == "unknown" and "5MB" in j["message"]


def test_ask_then_pick_second_option_confirms():
    vr = VisionResult("landmark", [("江汉路步行街", 0.7), ("黎黄陂路步行街", 0.5)], "", "")
    assert recognize.build_card(vr)["kind"] == "ask"
    c = recognize.build_card(vr, "这是黎黄陂路步行街")
    assert c["kind"] == "card" and c["name"] == "黎黄陂路步行街"


def test_sticker_name_is_canonical_and_only_for_known():
    relic = recognize.build_card(VisionResult("relic", [("曾侯乙编钟（战国）", 0.9)], "", ""))
    assert recognize.sticker_name(relic) == "曾侯乙编钟" and "曾侯乙编钟" in recognize.sticker_names()
    food = recognize.build_card(VisionResult("food", [("一碗不认识的面", 0.9)], "", ""))
    assert recognize.sticker_name(food) is None
    lm = recognize.build_card(VisionResult("landmark", [("黄鹤楼", 0.95)], "", ""))
    assert recognize.sticker_name(lm) == "黄鹤楼公园"
    assert recognize.sticker_name({"kind": "unknown"}) is None


def test_sticker_failed_attempts_count_toward_daily_cap(monkeypatch, tmp_path):
    import asyncio
    monkeypatch.setattr(sticker, "DIR", tmp_path)
    monkeypatch.setenv("IMAGE_API_KEY", "k")
    monkeypatch.setenv("STICKER_DAILY_CAP", "2")
    sticker._made_today.clear()
    calls = []

    def failing(*a, **k):
        calls.append(1)
        raise RuntimeError("响应里没有图片")
    monkeypatch.setattr(sticker.imagegen, "generate", failing)
    rs = [asyncio.run(sticker.get_or_make("黄鹤楼公园")) for _ in range(4)]
    assert len(calls) == 2 and "名额" in rs[-1]["error"]
    sticker._made_today.clear()


def test_needs_booking_only_for_advance_individual_booking():
    assert itinerary.needs_booking("免费，需提前预约")
    assert itinerary.needs_booking("免费，需预约")
    for t in ("免费，无需预约", "免费（需现场扫码预约入园）", "免费（团队参观需提前预约）", "步行进入武汉大学（樱花季期间预约入校政策详见官方）", "70元/人", ""):
        assert not itinerary.needs_booking(t)
