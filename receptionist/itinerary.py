"""行程单：模糊需求 → 唯一方案 + 时间账 + 费用账 + 天气 + 每站一句因为 + 分歧一问。排程确定性，LLM 只抽参数和写总述。"""
from __future__ import annotations

import asyncio
import inspect
import re
from datetime import date, timedelta

from . import dates, geo, trip, weather
from .kb import get_kb

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
CN_WD = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
DAY_START = {"relaxed": 9.5, "normal": 9.0, "packed": 8.5}
TRANSIT_SAME_DISTRICT, TRANSIT_CROSS = 0.33, 0.75   # 小时
MEAL = 1.25
BUFFER = 0.5
OVERRUN_TOLERANCE = 0.3   # 小时：账只超一点点不砍站
BACKFILL_MAX_KM = 6.0     # 砍站后补的站离最后一站不超过这个距离
TRANSIT_COST_PER_HOP = {"same": 6, "cross": 20}     # 元/人：地铁 vs 打车粗估
MEAL_RANGE = {"relaxed": (60, 150), "normal": (80, 200), "packed": (80, 200)}  # 元/人/天
INDOOR = ("文博", "演艺", "科技研学", "商圈")
HOLIDAYS = {(1, 1), (5, 1), (10, 1), (10, 2), (10, 3)}


def closed_on(a: dict, d: date) -> bool:
    h = a.get("hours", "")
    for m in re.finditer(r"周([一二三四五六日天])闭馆", h):
        if CN_WD[m.group(1)] == d.weekday():
            return not ("法定节假日除外" in h and (d.month, d.day) in HOLIDAYS)
    return False


def named_in_text(text: str) -> list[str]:
    """从用户原话里找出点名的景点（全名或常用别名，如"省博""黄鹤楼"），按出现顺序返回手册里的规范名。"""
    from .recognize import ALIASES
    t = re.sub(r"\s+", "", text or "")
    hits: list[tuple[int, str]] = []
    for a in get_kb().attractions:
        i = t.find(a["name"])
        if i >= 0:
            hits.append((i, a["name"]))
    for alias, name in ALIASES.items():
        i = t.find(alias)
        if i >= 0 and len(alias) >= 2:
            hits.append((i, name))
    out: list[str] = []
    for _, name in sorted(hits):
        if name not in out:
            out.append(name)
    return out[:6]


def needs_booking(ticket: str) -> bool:
    """散客需要"提前"预约才标。现场扫码、仅团队、仅樱花季、"详见官方"这类不算，免得提醒人去办一件不用办的事。"""
    t = ticket or ""
    if "预约" not in t or "无需预约" in t:
        return False
    return not any(w in t for w in ("现场", "团队", "樱花季", "详见官方"))


def _fmt(h: float) -> str:
    return f"{int(h):02d}:{int(round((h - int(h)) * 60)):02d}"


def schedule_day(stops: list[dict], d: date, pace: str, meal_first: bool = False) -> list[dict]:
    t = DAY_START.get(pace, 9.0)
    out, had_meal = [], False
    for i, s in enumerate(stops):
        dur = float(s.get("duration_hours") or 2)
        item = dict(s)
        if i == 0 and meal_first:  # 用户选了"先过早"：第一站之前先吃
            item["meal_before"] = _fmt(t)
            t += MEAL * 0.6
            had_meal = True
        elif i > 0 and not had_meal and (t >= 11.75 or t < 12.5 <= t + dur):  # 到饭点或会跨过饭点：先吃饭
            item["meal_before"] = _fmt(t)
            t += MEAL
            had_meal = True
        item["start"], item["end"] = _fmt(t), _fmt(t + dur)
        t += dur
        if i < len(stops) - 1:
            cross = s.get("district") != stops[i + 1].get("district")
            hop_fb = TRANSIT_CROSS if cross else TRANSIT_SAME_DISTRICT
            hop = geo.transit_hours(s, stops[i + 1], hop_fb)
            item["transit_next"] = geo.transit_label(s, stops[i + 1], ("跨区" if cross else "同片区") + f"约 {int(hop_fb * 60)} 分钟")
            t += hop
        item["nav"] = geo.nav_url(s)
        tk = s.get("ticket", "") or ""
        if needs_booking(tk):  # 只转述手册原文，不编预约网址
            item["booking"] = {"how": tk, "query": f"{s.get('name', '')} 预约"}
        out.append(item)
    return out


def time_account(stops: list[dict], pace: str) -> dict:
    visit = sum(float(s.get("duration_hours") or 2) for s in stops)
    transit = sum(geo.transit_hours(a, b, TRANSIT_CROSS if a.get("district") != b.get("district") else TRANSIT_SAME_DISTRICT)
                  for a, b in zip(stops, stops[1:]))
    total = round(visit + transit + MEAL + BUFFER, 1)
    return {"visit": round(visit, 1), "transit": round(transit, 1), "meal": MEAL, "buffer": BUFFER, "total": total, "route_km": geo.route_km(stops),
            "budget": round(trip.HOURS_PER_DAY.get(pace, 7.5) + MEAL + BUFFER, 1)}


def _ticket_price(t: str) -> int:
    m = re.search(r"(\d+)\s*元", t or "")
    return int(m.group(1)) if m else 0


def cost_account(stops: list[dict], people: int = 1, pace: str = "normal") -> dict:
    people = max(1, int(people or 1))
    tickets = sum(_ticket_price(s.get("ticket", "")) for s in stops) * people
    transit = (sum(geo.transit_cost(a, b, TRANSIT_COST_PER_HOP["cross" if a.get("district") != b.get("district") else "same"])
                   for a, b in zip(stops, stops[1:])) + 10) * people
    lo, hi = MEAL_RANGE.get(pace, (80, 200))
    return {"tickets": tickets, "transit": transit, "meal_range": f"{lo * people}–{hi * people}",
            "total_range": f"{tickets + transit + lo * people}–{tickets + transit + hi * people}", "people": people,
            "note": "门票按手册标价、成人票计；交通按地铁/打车粗估；餐饮给区间不给具体数。"}


def reason_for(s: dict, idx: int, d: date, wx: dict | None, is_last: bool = False) -> str:
    bits = []
    if idx == 0:
        bits.append("上午人少、精力好，先去最值得排队的")
    if s.get("category") in INDOOR:
        bits.append("室内，不受天气影响")
        if wx and wx.get("rain_prob", 0) >= 50:
            bits.append("今天雨概率高，室内优先")
    if "预约" in s.get("ticket", ""):
        bits.append("要提前预约")
    if is_last and (s.get("category") == "长江游览" or "夜游" in s.get("tags", [])):
        bits.append("放最后一站，傍晚看江景最好")
    if d.weekday() >= 5 and s.get("level") == "5A":
        bits.append("周末 5A 景区建议开门就到")
    if wx and wx.get("max", 0) >= 34 and s.get("category") not in INDOOR:
        bits.append("高温天，户外排在早晚")
    return "；".join(bits) or "离上一站最近，顺路"


DECISIONS = {
    "hbx": {"question": "你更怕人多，还是更怕饿着逛？", "options": [
        {"label": "怕人多", "effect": "先黄鹤楼再户部巷（上午人少、光线好）"},
        {"label": "怕饿", "effect": "先户部巷过早再登楼（户部巷早上最热闹）"}]},
    "donghu": {"question": "东湖想骑车还是坐船？", "options": [
        {"label": "骑车", "effect": "从听涛景区梨园入口租车走绿道"},
        {"label": "坐船", "effect": "磨山码头游船看湖景，少走路"}]},
}


def decision_key(stop_names: list[str], food_names: list[str]) -> str | None:
    if "黄鹤楼公园" in stop_names and "户部巷美食街" in food_names:
        return "hbx"
    if any("东湖" in n for n in stop_names):
        return "donghu"
    return None


def decision_for(day: dict, choices: dict[str, str] | None = None) -> dict | None:
    key = decision_key([s["name"] for s in day["stops"]], [f["name"] for f in day.get("food", [])])
    if not key:
        return None
    d = {"key": key, **DECISIONS[key]}
    d["chosen"] = (choices or {}).get(key)
    return d


def apply_choice(key: str, label: str, stops: list[dict]) -> tuple[list[dict], bool]:
    """确定性地落实用户的选择。返回（可能重排的 stops, 是否先吃饭）。"""
    if key == "hbx":
        return stops, label == "怕饿"
    if key == "donghu":
        effect = next((o["effect"] for o in DECISIONS[key]["options"] if o["label"] == label), "")
        for s in stops:
            if "东湖" in s["name"] and effect:
                s["how"] = effect
        return stops, False
    return stops, False


def _pick_trim(raw: list[dict], pace: str, protect: set[str]) -> dict:
    """选要砍的站：第一站不砍；优先砍不在必游/用户点名里的；同级里砍去掉后最省时间的（远的、长的）。"""
    base = time_account(raw, pace)["total"]
    best, best_key = raw[-1], None
    for s in raw[1:]:
        rest = [x for x in raw if x is not s]
        saved = base - time_account(geo.order_by_distance(rest), pace)["total"]
        key = (any(m and (m in s["name"] or s["name"] in m) for m in protect), s.get("level") == "5A", -saved)
        if best_key is None or key < best_key:
            best, best_key = s, key
    return best


def _backfill(raw: list[dict], pace: str, kb, banned: set[str], tags: set[str], month: int, interests: list[str]) -> list[str]:
    """砍站后把空出来的时间用短途近站填上：同片区、离最后一站近、时长塞得下。返回补上的站名。"""
    if not raw or not geo.has_coord(raw[-1]):
        return []
    bank = trip.BANK.get(raw[-1].get("district") or "", "武昌")
    added = []
    for _ in range(2):
        budget = time_account(raw, pace)["budget"]
        cands = []
        for a in kb.attractions:
            if a["name"] in banned or a.get("category") == "美食街区" or not geo.has_coord(a):
                continue
            if trip.BANK.get(a.get("district") or "", "武昌") != bank or a.get("district") in trip.SUBURBS:
                continue
            km = geo.distance_km(raw[-1], a) or 99
            if km > BACKFILL_MAX_KM or time_account(raw + [a], pace)["total"] > budget + OVERRUN_TOLERANCE:
                continue
            cands.append((-(trip.score(a, tags, month, True, 1, interests)), km, a))
        if not cands:
            break
        cands.sort(key=lambda c: (c[0], c[1]))
        pick = cands[0][2]
        raw.append({k: pick.get(k, "") for k in ("name", "category", "district", "address", "ticket", "hours", "duration_hours", "metro", "summary", "level", "tags", "lng", "lat")})
        banned.add(pick["name"])
        added.append(pick["name"])
    return added


def _reorder_for_weather(stops: list[dict], wx: dict | None) -> list[dict]:
    if not wx:
        return stops
    hot = wx.get("max", 0) >= 34
    rainy = wx.get("rain_prob", 0) >= 60
    if not (hot or rainy):
        return stops
    indoor = [s for s in stops if s.get("category") in INDOOR]
    outdoor = [s for s in stops if s not in indoor]
    return (outdoor[:1] + indoor + outdoor[1:]) if hot else (indoor + outdoor)


async def _maybe_thread(fn, *a):
    if inspect.iscoroutinefunction(fn):
        return await fn(*a)
    return await asyncio.to_thread(fn, *a)


DEFAULT_PARAMS = {"days": 2, "party": "", "interests": [], "must": [], "pace": "normal", "people": 1}


async def build(text: str, today: date | None = None, llm_extract=None, llm_write=None, start_override: date | None = None,
                choices: dict[str, str] | None = None, params_override: dict | None = None) -> dict:
    today = today or date.today()
    start, n = dates.resolve(text, today)
    params = dict(DEFAULT_PARAMS)
    if params_override:  # 前端回传上次抽好的参数：不再调模型，保证重排时方案稳定
        params.update({k: v for k, v in params_override.items() if k in params and v not in (None, "")})
        if params_override.get("start"):
            start = date.fromisoformat(params_override["start"])
    degraded = []
    if not params_override and llm_extract:
        try:
            extracted = await _maybe_thread(llm_extract, text, today) or {}
            params.update({k: v for k, v in extracted.items() if k in params and v not in (None, "", [])})
        except Exception as e:  # noqa: BLE001
            degraded.append(f"没能用模型读懂你的话（{type(e).__name__}），先按「{params['days']} 天、常规节奏」排，你可以改一句再试。")
    if n and not params_override:
        params["days"] = n
    if not params_override:   # 用户原话里点了名的景点一定进行程：不依赖模型抽取（同一句话两次抽取结果可能不同）
        named = named_in_text(text)
        params["must"] = list(dict.fromkeys(list(params.get("must") or []) + named))
    start = start_override or start or today + timedelta(days=1)
    choices = choices or {}
    days = max(1, min(int(params["days"]), 7))
    wx = await weather.forecast(start, days)

    kb = get_kb()
    plan_days = []
    used: set[str] = set()
    for i in range(days):
        d = start + timedelta(days=i)
        wx_i = wx[i] if i < len(wx) else None
        closed = {a["name"] for a in kb.attractions if closed_on(a, d)}
        must = [m for m in params["must"] if m not in used]
        p = trip.plan_trip(days=1, interests=params["interests"], month=d.month, pace=params["pace"], party=params["party"],
                           first_time=True, must_include=must, exclude=closed | used)
        day = p["plan"][0]
        raw = _reorder_for_weather(geo.order_by_distance(day["stops"]), wx_i)
        trimmed = []
        protect = set(params["must"]) | set(trip.MUST_SEE)
        while len(raw) > 1 and time_account(raw, params["pace"])["total"] > time_account(raw, params["pace"])["budget"] + OVERRUN_TOLERANCE:
            victim = _pick_trim(raw, params["pace"], protect)  # 账超了就砍站，而不是假装来得及：先砍非必游、最省时间的
            raw.remove(victim)
            trimmed.append(victim["name"])
            raw = geo.order_by_distance(raw)
        backfilled = []
        if trimmed:  # 砍掉的是远/长的站，空出的时间补一两个近的短站
            tags = set()
            for it in params["interests"]:
                tags |= set(trip.INTEREST_TAGS.get(it, [it]))
            if params["party"] in ("亲子", "家庭", "带孩子"):
                tags.add("亲子")
            backfilled = _backfill(raw, params["pace"], kb, closed | used | set(trimmed) | {s["name"] for s in raw} | {f["name"] for f in day["food"]},
                                   tags, d.month, params["interests"])
        key = decision_key([s["name"] for s in raw], [f["name"] for f in day["food"]])
        meal_first = False
        if key and key in choices:
            raw, meal_first = apply_choice(key, choices[key], raw)
        stops = schedule_day(raw, d, params["pace"], meal_first=meal_first)
        for j, s in enumerate(stops):
            s["reason"] = reason_for(s, j, d, wx_i, is_last=(j == len(stops) - 1))
            if s.get("how"):
                s["reason"] += "；" + s["how"]
            if j == 0 and meal_first:
                s["reason"] = "先在户部巷过早再登楼（你选了怕饿）；" + s["reason"]
            used.add(s["name"])
        for f in day["food"]:
            used.add(f["name"])
        notable_closed = sorted(n for n in closed if any(a["name"] == n and (a.get("level") in ("5A", "4A") or a.get("category") == "文博") for a in kb.attractions))
        entry = {"date": d.isoformat(), "weekday": WEEKDAYS[d.weekday()], "area": day["area"], "stops": stops,
                 "food": [{"name": f["name"], "when": next((x["meal_before"] for x in stops if x.get("meal_before")), "12:30"),
                           "before": next((x["name"] for x in stops if x.get("meal_before")), ""), "summary": f.get("summary", ""),
                           "nav": geo.nav_url(f)} for f in day["food"]],
                 "time_account": time_account(stops, params["pace"]),
                 "cost_account": cost_account(stops, params.get("people", 1), params["pace"]),
                 "closed_avoided": notable_closed[:3], "trimmed": trimmed, "backfilled": backfilled}
        entry["decision"] = decision_for(entry, choices)
        plan_days.append(entry)

    notes = [f"{e['weekday']}（{e['date']}）闭馆已避开：{'、'.join(e['closed_avoided'])}" for e in plan_days if e["closed_avoided"]]
    notes += [f"Day {i + 1} 时间账超预算，砍掉了：{'、'.join(e['trimmed'])}" + (f"，补了近处的：{'、'.join(e['backfilled'])}" if e.get("backfilled") else "")
              for i, e in enumerate(plan_days) if e["trimmed"]]
    if any(w["source"] == "climate" for w in wx):
        notes.append("出发日超出 15 天预报范围，天气按月气候估计。")
    notes.append("门票按手册标价，以景区当日公告为准；博物馆多需提前预约。")
    result = {"params": {"start": start.isoformat(), **{k: params[k] for k in ("days", "party", "interests", "must", "pace", "people")}},
              "weather": wx, "days": plan_days,
              "decision": next((e["decision"] for e in plan_days if e["decision"] and not e["decision"].get("chosen")), None),
              "choices": choices, "notes": notes, "summary": ""}
    result["decided"] = [e["decision"] for e in plan_days if e["decision"] and e["decision"].get("chosen")]
    result["todo"] = [{"name": s["name"], "date": e["date"], "weekday": e["weekday"], "how": s["booking"]["how"], "query": s["booking"]["query"]}
                      for e in plan_days for s in e["stops"] if s.get("booking")]
    if llm_write:
        try:
            result["summary"] = (await _maybe_thread(llm_write, result)) or ""
        except Exception as e:  # noqa: BLE001
            degraded.append(f"总述没写出来（{type(e).__name__}），行程本身不受影响。")
    if degraded:
        result["notes"] = degraded + result["notes"]
        result["degraded"] = degraded
    return result
