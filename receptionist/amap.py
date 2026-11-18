"""高德周边搜索：某一站附近有什么店（可按关键词筛，如"臭豆腐"）。只在用户点开"附近"时才查，结果进程内缓存。"""
from __future__ import annotations

import asyncio
import json
import os
import urllib.parse
import urllib.request

from . import geo

API = "https://restapi.amap.com/v3/place/around"
# 高德是国内接口，必须直连：本机若开了全局代理（HTTPS_PROXY），走代理会 SSL 握手失败
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
# 高德 POI 类型码：餐饮 050000；咖啡厅 050500；便利店 061200；公共厕所 200300；药店 090601
CATEGORIES = {
    "吃的": {"types": "050000"},
    "咖啡奶茶": {"types": "050500|050900"},
    "便利店": {"types": "061200"},
    "厕所": {"types": "200300"},
    "药店": {"types": "090601"},
}
_cache: dict[str, list[dict]] = {}


def enabled() -> bool:
    return bool(os.environ.get("AMAP_KEY"))


def _fetch(lng: float, lat: float, keywords: str, types: str, radius: int, limit: int) -> list[dict]:
    key = os.environ.get("AMAP_KEY", "")
    q = {"key": key, "location": f"{lng:.6f},{lat:.6f}", "radius": radius, "offset": limit, "page": 1,
         "extensions": "all", "sortrule": "distance", "output": "json"}
    if keywords:
        q["keywords"] = keywords
    if types:
        q["types"] = types
    with _DIRECT.open(f"{API}?{urllib.parse.urlencode(q)}", timeout=8) as r:
        d = json.loads(r.read().decode("utf-8"))
    if d.get("status") != "1":
        raise RuntimeError(f"amap {d.get('info')} ({d.get('infocode')})")
    out = []
    for p in d.get("pois") or []:
        loc = (p.get("location") or ",").split(",")
        try:
            plng, plat = float(loc[0]), float(loc[1])
        except (ValueError, IndexError):
            plng = plat = 0.0
        biz = p.get("biz_ext") or {}
        rating = biz.get("rating") if isinstance(biz.get("rating"), str) else ""
        cost = biz.get("cost") if isinstance(biz.get("cost"), str) else ""
        out.append({
            "name": p.get("name", ""),
            "type": (p.get("type") or "").split(";")[-1],
            "address": p.get("address", "") if isinstance(p.get("address"), str) else "",
            "distance_m": int(p.get("distance") or 0),
            "rating": rating,
            "cost": cost,
            "tel": p.get("tel", "") if isinstance(p.get("tel"), str) else "",
            "nav": geo.nav_url({"name": p.get("name", ""), "lng": plng, "lat": plat}, mode="walk"),
        })
    return out


async def nearby(lng: float, lat: float, keywords: str = "", category: str = "吃的", radius: int = 600, limit: int = 6) -> dict:
    """返回 {items, source}；没配 key 或查询失败时 items 为空并带 reason，不抛异常。"""
    if not enabled():
        return {"items": [], "reason": "未配置 AMAP_KEY"}
    cat = CATEGORIES.get(category) or CATEGORIES["吃的"]
    types = "" if keywords else cat["types"]
    ck = f"{lng:.4f},{lat:.4f}|{keywords}|{types}|{radius}"
    if ck in _cache:
        return {"items": _cache[ck], "source": "cache"}
    try:
        items = await asyncio.to_thread(_fetch, lng, lat, keywords, types, radius, limit)
    except Exception as e:  # noqa: BLE001
        return {"items": [], "reason": f"周边搜索失败：{type(e).__name__}"}
    _cache[ck] = items
    return {"items": items, "source": "amap"}
