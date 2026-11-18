"""坐标工具：两点距离、最近邻排序、交通估算、高德导航链接。全部确定性，无网络。"""
from __future__ import annotations

import math
import urllib.parse


def has_coord(a: dict) -> bool:
    return bool(a.get("lng") and a.get("lat"))


def distance_km(a: dict, b: dict) -> float | None:
    """Haversine 直线距离（km）。缺坐标返回 None。"""
    if not (has_coord(a) and has_coord(b)):
        return None
    r = 6371.0
    la1, la2 = math.radians(a["lat"]), math.radians(b["lat"])
    dla = la2 - la1
    dlo = math.radians(b["lng"] - a["lng"])
    h = math.sin(dla / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(dlo / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def order_by_distance(stops: list[dict], keep_first: bool = True) -> list[dict]:
    """最近邻排序：第一站固定（通常是得分最高/用户点名的），之后每次去离上一站最近的。"""
    if len(stops) <= 2 or not all(has_coord(s) for s in stops):
        return list(stops)
    rest = list(stops[1:]) if keep_first else list(stops)
    out = [stops[0]] if keep_first else [rest.pop(0)]
    while rest:
        nxt = min(rest, key=lambda s: distance_km(out[-1], s) or 0)
        rest.remove(nxt)
        out.append(nxt)
    return out


def route_km(stops: list[dict]) -> float:
    return round(sum(distance_km(a, b) or 0 for a, b in zip(stops, stops[1:])), 1)


def transit_hours(a: dict, b: dict, fallback: float) -> float:
    """地铁/步行混合估算：起步 12 分钟 + 每公里 3.5 分钟（直线距离，已含绕路）。"""
    km = distance_km(a, b)
    if km is None:
        return fallback
    return round((12 + km * 3.5) / 60, 2)


def transit_label(a: dict, b: dict, fallback: str) -> str:
    km = distance_km(a, b)
    if km is None:
        return fallback
    mins = int(round(transit_hours(a, b, 0) * 60))
    how = "步行" if km <= 1.2 else "地铁/打车"
    return f"{how} {km:.1f} km · 约 {mins} 分钟"


def transit_cost(a: dict, b: dict, fallback: int) -> int:
    km = distance_km(a, b)
    if km is None:
        return fallback
    return 0 if km <= 1.2 else (5 if km <= 12 else 20)


def nav_url(a: dict, mode: str = "bus") -> str:
    """高德 URI：手机上唤起高德 App，没装则开网页版。mode: bus 公交地铁 / car 驾车 / walk 步行。"""
    if not has_coord(a):
        q = urllib.parse.quote(f"武汉 {a.get('name', '')}")
        return f"https://uri.amap.com/search?keyword={q}&city=武汉&callnative=1"
    name = urllib.parse.quote(str(a.get("name", "")))
    return f"https://uri.amap.com/navigation?to={a['lng']},{a['lat']},{name}&mode={mode}&src=paiyipai-wuhan&callnative=1"
