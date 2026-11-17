"""武汉天气：Open‑Meteo 16 天预报（免 key），超出或失败用《武汉概览》月气候兜底。"""
from __future__ import annotations

import asyncio
import json
import urllib.request
from datetime import date, timedelta

LAT, LON = 30.5928, 114.3055
# 月均最高/最低气温与雨日，参考《武汉概览》气候段落与 2020 年各月数据整理（近似）
CLIMATE = {1: {"max": 8, "min": 1, "rain": 10}, 2: {"max": 11, "min": 3, "rain": 10}, 3: {"max": 16, "min": 8, "rain": 12},
           4: {"max": 22, "min": 13, "rain": 11}, 5: {"max": 27, "min": 18, "rain": 11}, 6: {"max": 30, "min": 22, "rain": 13},
           7: {"max": 33, "min": 26, "rain": 12}, 8: {"max": 33, "min": 25, "rain": 10}, 9: {"max": 28, "min": 20, "rain": 9},
           10: {"max": 23, "min": 14, "rain": 8}, 11: {"max": 17, "min": 8, "rain": 8}, 12: {"max": 11, "min": 3, "rain": 6}}
CODES = {0: "晴", 1: "晴间多云", 2: "多云", 3: "阴", 45: "雾", 48: "雾", 51: "毛毛雨", 53: "毛毛雨", 55: "毛毛雨", 61: "小雨", 63: "中雨",
         65: "大雨", 71: "小雪", 73: "中雪", 75: "大雪", 80: "阵雨", 81: "阵雨", 82: "强阵雨", 95: "雷雨", 96: "雷雨", 99: "雷雨"}


def label(code: int) -> str:
    return CODES.get(int(code), "多云")


async def _open_meteo(start: date, days: int) -> list[dict]:
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={LAT}&longitude={LON}&daily=weather_code,temperature_2m_max,"
           f"temperature_2m_min,precipitation_probability_max&timezone=Asia%2FShanghai&start_date={start}&end_date={start + timedelta(days=days - 1)}")

    def _get():
        with urllib.request.urlopen(url, timeout=8) as r:
            return json.load(r)

    d = (await asyncio.to_thread(_get))["daily"]
    return [{"date": d["time"][i], "max": round(d["temperature_2m_max"][i]), "min": round(d["temperature_2m_min"][i]),
             "code": label(d["weather_code"][i]), "rain_prob": d["precipitation_probability_max"][i] or 0, "source": "forecast"}
            for i in range(len(d["time"]))]


async def forecast(start: date, days: int) -> list[dict]:
    today = date.today()
    if 0 <= (start - today).days <= 15 - days:
        try:
            return await _open_meteo(start, days)
        except Exception:  # noqa: BLE001
            pass
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        c = CLIMATE[d.month]
        out.append({"date": d.isoformat(), "max": c["max"], "min": c["min"], "code": "多云",
                    "rain_prob": round(c["rain"] / 30 * 100), "source": "climate"})
    return out
