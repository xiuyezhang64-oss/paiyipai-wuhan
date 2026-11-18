"""一次性给 knowledge/attractions.json 补经纬度（高德地理编码，Web 服务 Key）。

用法：
  PYTHONIOENCODING=utf-8 AMAP_KEY=xxx uv run python scripts/geocode_attractions.py          # 只补缺的
  PYTHONIOENCODING=utf-8 AMAP_KEY=xxx uv run python scripts/geocode_attractions.py --force  # 全部重算
  PYTHONIOENCODING=utf-8 uv run python scripts/geocode_attractions.py --check               # 不联网，只报告还缺几条

结果写回 attractions.json 的 "lng"/"lat"（GCJ-02，高德坐标系，直接给高德导航/周边搜索用）。
地理编码失败的条目写 "geo_fail": 原因，方便人工补。每次请求间隔 0.25s，203 条约 1 分钟。
"""
import json
import os
import pathlib
import sys
import time
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATH = ROOT / "receptionist" / "knowledge" / "attractions.json"
API = "https://restapi.amap.com/v3/geocode/geo"
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 国内接口直连，绕过本机全局代理


def load_env():
    env = ROOT / "local.env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def geocode(key: str, address: str, city: str = "武汉") -> tuple[float, float] | str:
    q = urllib.parse.urlencode({"key": key, "address": address, "city": city, "output": "json"})
    with _DIRECT.open(f"{API}?{q}", timeout=15) as r:
        d = json.loads(r.read().decode("utf-8"))
    if d.get("status") != "1":
        return f"{d.get('info')}({d.get('infocode')})"
    geos = d.get("geocodes") or []
    if not geos:
        return "no_result"
    lng, lat = geos[0]["location"].split(",")
    return float(lng), float(lat)


def main():
    load_env()
    force = "--force" in sys.argv
    check = "--check" in sys.argv
    items = json.loads(PATH.read_text(encoding="utf-8"))
    missing = [a for a in items if force or not (a.get("lng") and a.get("lat"))]
    print(f"共 {len(items)} 条，待补 {len(missing)} 条")
    if check:
        for a in missing:
            print(" -", a["name"], a.get("geo_fail", ""))
        return
    key = os.environ.get("AMAP_KEY", "")
    if not key:
        sys.exit("缺 AMAP_KEY：放进 local.env 或环境变量")
    ok = fail = 0
    for a in missing:
        # 先用「名称」再退到「地址」：景区名在高德里通常比手册地址更准
        addr = a["name"] if a.get("name") else a.get("address", "")
        res = geocode(key, addr)
        if isinstance(res, str) and a.get("address"):
            time.sleep(0.25)
            res = geocode(key, a["address"])
        if isinstance(res, tuple):
            a["lng"], a["lat"] = res
            a.pop("geo_fail", None)
            ok += 1
        else:
            a["geo_fail"] = res
            fail += 1
            print("  失败", a["name"], res)
            if "DAILY_QUERY_OVER_LIMIT" in res or "INVALID_USER_KEY" in res:
                break
        time.sleep(0.25)
    PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"成功 {ok}，失败 {fail}，已写回 {PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
