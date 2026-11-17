"""中文相对日期解析（确定性）。覆盖：明天/后天、这周末/下周末、国庆/元旦/五一、X月上中下旬、X月X日(到X日)、N天。"""
from __future__ import annotations

import re
from datetime import date, timedelta

CN_NUM = {"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _num(s: str) -> int | None:
    s = s.strip()
    if s.isdigit():
        return int(s)
    return CN_NUM.get(s)


def _days(text: str) -> int | None:
    m = re.search(r"([0-9一两二三四五六七八九十]+)\s*[天日](?!期)", text)
    if m and _num(m.group(1)):
        return _num(m.group(1))
    if "一日游" in text:
        return 1
    return None


def _next_weekday(d: date, weekday: int, strictly_after: bool = False) -> date:
    delta = (weekday - d.weekday()) % 7
    if delta == 0 and strictly_after:
        delta = 7
    return d + timedelta(days=delta)


def resolve(text: str, today: date) -> tuple[date | None, int | None]:
    n = _days(text)
    t = text.replace(" ", "")
    if "后天" in t:
        return today + timedelta(days=2), n or 1
    if "明天" in t:
        return today + timedelta(days=1), n or 1
    if "下周末" in t:
        this_sat = _next_weekday(today, 5)
        return this_sat + timedelta(days=7), n or 2
    if "这周末" in t or "本周末" in t or "周末" in t:
        return _next_weekday(today, 5), n or 2
    if "国庆" in t:
        y = today.year if today < date(today.year, 10, 1) else today.year + 1
        return date(y, 10, 1), n or 3
    if "元旦" in t:
        return date(today.year + 1, 1, 1), n or 2
    if "五一" in t or "劳动节" in t:
        y = today.year if today < date(today.year, 5, 1) else today.year + 1
        return date(y, 5, 1), n or 3
    m = re.search(r"(\d{1,2})月(\d{1,2})[日号](?:到|至|-|—|~)?(\d{1,2})?[日号]?", t)
    if m:
        mon, d1 = int(m.group(1)), int(m.group(2))
        y = today.year if (mon, d1) >= (today.month, today.day) else today.year + 1
        start = date(y, mon, d1)
        if m.group(3):
            return start, int(m.group(3)) - d1 + 1
        return start, n or 1
    m = re.search(r"(\d{1,2})月(上|中|下)旬", t)
    if m:
        mon = int(m.group(1))
        dd = {"上": 5, "中": 15, "下": 25}[m.group(2)]
        y = today.year if (mon, dd) >= (today.month, today.day) else today.year + 1
        return date(y, mon, dd), n or 2
    return None, n
