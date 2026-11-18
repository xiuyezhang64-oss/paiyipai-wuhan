import asyncio

from fastapi.testclient import TestClient

from receptionist import amap
from receptionist import app as appmod


def test_nearby_without_key_is_graceful(monkeypatch):
    monkeypatch.delenv("AMAP_KEY", raising=False)
    r = TestClient(appmod.app).get("/api/nearby", params={"lng": 114.3, "lat": 30.55})
    assert r.status_code == 200 and r.json()["items"] == [] and "AMAP_KEY" in r.json()["reason"]


def test_nearby_maps_pois_and_caches(monkeypatch):
    monkeypatch.setenv("AMAP_KEY", "k")
    calls = []

    def fake_fetch(lng, lat, keywords, types, radius, limit):
        calls.append((keywords, types))
        return [{"name": "老通城", "type": "餐饮服务;中餐厅;中餐厅", "address": "户部巷 1 号", "distance_m": 120, "rating": "4.5", "cost": "30", "tel": "",
                 "nav": "https://uri.amap.com/navigation?to=1,2,x&mode=walk"}]
    monkeypatch.setattr(amap, "_fetch", fake_fetch)
    amap._cache.clear()
    c = TestClient(appmod.app)
    j = c.get("/api/nearby", params={"lng": 114.3, "lat": 30.55, "kw": "臭豆腐"}).json()
    assert j["items"][0]["name"] == "老通城" and j["source"] == "amap" and calls == [("臭豆腐", "")]
    j2 = c.get("/api/nearby", params={"lng": 114.3, "lat": 30.55, "kw": "臭豆腐"}).json()
    assert j2["source"] == "cache" and len(calls) == 1
    j3 = c.get("/api/nearby", params={"lng": 114.3, "lat": 30.55, "cat": "咖啡奶茶"}).json()
    assert calls[-1] == ("", amap.CATEGORIES["咖啡奶茶"]["types"]) and j3["categories"][0] == "吃的"


def test_nearby_fetch_error_is_reason_not_500(monkeypatch):
    monkeypatch.setenv("AMAP_KEY", "k")

    def boom(*a):
        raise RuntimeError("amap INVALID_USER_KEY (10001)")
    monkeypatch.setattr(amap, "_fetch", boom)
    amap._cache.clear()
    r = asyncio.run(amap.nearby(1.0, 2.0, keywords="zz"))
    assert r["items"] == [] and "RuntimeError" in r["reason"]
