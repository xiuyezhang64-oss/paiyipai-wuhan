"""旅游规划工具：基于人工整理的景点表生成按天行程（确定性，不靠模型编数据）。"""
from __future__ import annotations

from .kb import get_kb

HOURS_PER_DAY = {"relaxed": 5.5, "normal": 7.5, "packed": 9.5}

INTEREST_TAGS = {
    "历史": ["历史", "红色"],
    "人文": ["历史", "研学"],
    "自然": ["自然"],
    "美食": ["美食"],
    "亲子": ["亲子"],
    "摄影": ["摄影", "网红打卡"],
    "夜游": ["夜游"],
    "购物": ["购物"],
    "演出": ["演出"],
    "免费": ["免费"],
    "情侣": ["情侣", "摄影"],
    "科技": ["研学"],
    "赏花": ["摄影"],
}

SEASON_OF_MONTH = {12: "冬", 1: "冬", 2: "冬", 3: "春", 4: "春", 5: "春", 6: "夏", 7: "夏", 8: "夏", 9: "秋", 10: "秋", 11: "秋"}

# 核心必游（第一次来武汉的默认骨架）
MUST_SEE = ["黄鹤楼公园", "湖北省博物馆", "东湖风景区", "汉口江滩", "江汉路步行街", "昙华林", "楚河汉街", "武汉长江大桥", "江汉关博物馆", "黎黄陂路"]

# 片区：一天尽量待在一个片区（同一江岸），减少跨江奔波
BANK = {
    "江岸区": "汉口", "江汉区": "汉口", "硚口区": "汉口", "东西湖区": "汉口",
    "武昌区": "武昌", "洪山区": "武昌", "青山区": "武昌", "东湖高新区": "武昌", "": "武昌", "东湖风景区": "武昌",
    "汉阳区": "汉阳", "蔡甸区": "汉阳", "武汉经开区": "汉阳", "汉南区": "汉阳",
    "黄陂区": "郊北", "新洲区": "郊北", "江夏区": "郊南",
}
# 招牌季节景点：当季时额外加权
SIGNATURE = {"武汉大学樱花": 3.0, "东湖樱花园": 3.0, "东湖梅园": 3.0, "东湖荷园": 2.0, "木兰云雾山": 2.0}
SUBURBS = {"黄陂区", "新洲区", "江夏区", "蔡甸区", "东西湖区", "汉南区"}


def _match_name(name: str, attractions: list[dict]) -> dict | None:
    for a in attractions:
        if a["name"] == name or name in a["name"] or a["name"] in name:
            return a
    return None


def _is_must(a: dict) -> bool:
    return a["name"] in MUST_SEE


INTEREST_CATEGORY = {
    "历史": ["文博", "红色旅游"], "人文": ["文博", "都市漫游"], "自然": ["湖光山色", "乡村休闲", "赏花"],
    "赏花": ["赏花"], "科技": ["科技研学"], "亲子": ["主题乐园", "科技研学"], "演出": ["演艺"],
    "购物": ["商圈"], "夜游": ["长江游览"], "美食": ["美食街区"], "摄影": ["赏花", "都市漫游"],
}


def score(a: dict, tags: set[str], month: int | None, first_time: bool, days: int = 2, interests: list[str] | None = None) -> float:
    interests = interests or []
    s = 0.0
    s += 1.5 * len(tags & set(a.get("tags", [])))
    s += 2.0 * sum(1 for i in interests if a.get("category") in INTEREST_CATEGORY.get(i, []))
    s += {"5A": 2.0, "4A": 1.0}.get(a.get("level", ""), 0.0)
    if month:
        season = SEASON_OF_MONTH[month]
        if season not in a.get("seasons", ["春", "夏", "秋", "冬"]):
            s -= 6
        if month in a.get("months_best", []):
            s += 4
            if "赏花" in interests and a.get("category") == "赏花":
                s += 3  # 赏花主题优先当季花海
            s += SIGNATURE.get(a["name"], 0.0)
    if first_time and _is_must(a):
        s += 3.0
    if a.get("category") == "美食街区":
        s -= 1  # 美食街单独排进餐，不占游览位
    if a.get("category") in ("商圈",):
        s -= 1.5
    if a.get("district") in SUBURBS and first_time and days <= 3 and not (tags & {"自然", "亲子"}):
        s -= 3.0  # 短途首游不往远郊跑
    return s


def plan_trip(days: int = 2, interests: list[str] | None = None, month: int | None = None,
              pace: str = "normal", party: str = "", first_time: bool = True, must_include: list[str] | None = None,
              exclude: set[str] | None = None) -> dict:
    kb = get_kb()
    attractions = kb.attractions
    if not attractions:
        return {"error": "景点数据未加载"}
    days = max(1, min(int(days), 7))
    tags: set[str] = set()
    for i in interests or []:
        tags |= set(INTEREST_TAGS.get(i, [i]))
    if party in ("亲子", "家庭", "带孩子"):
        tags.add("亲子")
    budget = HOURS_PER_DAY.get(pace, HOURS_PER_DAY["normal"])

    sc = {a["name"]: score(a, tags, month, first_time, days, interests) for a in attractions}
    forced_names = {m["name"] for n in (must_include or []) if (m := _match_name(n, attractions))}
    for n in forced_names:
        sc[n] += 10
    excluded = set(exclude or ())
    pool = [a for a in attractions if a.get("category") != "美食街区" and a["name"] not in excluded]
    bank_of = lambda a: BANK.get(a.get("district") or "", "武昌")  # noqa: E731

    plan_days: list[dict] = []
    used: set[str] = set()
    prev_bank = None
    for d in range(1, days + 1):
        avail = [a for a in pool if a["name"] not in used]
        # 选片区：未用景点中 top-3 得分之和最高者，尽量不与前一天重复
        bank_scores: dict[str, float] = {}
        for b in set(map(bank_of, avail)):
            top = sorted((sc[a["name"]] for a in avail if bank_of(a) == b), reverse=True)[:3]
            bank_scores[b] = sum(top) - (2.5 if b == prev_bank else 0)
        bank = max(bank_scores, key=bank_scores.get) if bank_scores else "武昌"
        cands = sorted((a for a in avail if bank_of(a) == bank), key=lambda a: -sc[a["name"]])
        stops, hours = [], 0.0
        for a in cands:
            if a.get("district") in SUBURBS and stops and stops[0].get("district") != a.get("district"):
                continue  # 远郊景点只和同区的搭
            dur = float(a.get("duration_hours") or 2)
            if hours + dur > budget:
                continue
            stops.append(a)
            used.add(a["name"])
            hours += dur
            if hours >= budget - 0.75 or len(stops) >= 5:
                break
        prev_bank = bank
        main_district = Counter_most([s.get("district", "") for s in stops]) or bank
        food = [f for f in attractions if f.get("category") == "美食街区" and f["name"] not in used and f["name"] not in excluded
                and (f.get("district") == main_district or bank_of(f) == bank)]
        food.sort(key=lambda f: (f.get("district") != main_district, -sc[f["name"]]))
        food_pick = food[:1]
        for f in food_pick:
            used.add(f["name"])
        plan_days.append({
            "day": d,
            "area": main_district if main_district else bank,
            "bank": bank,
            "stops": [{k: a.get(k, "") for k in ("name", "category", "district", "address", "ticket", "hours", "duration_hours", "metro", "summary", "level", "tags", "lng", "lat")} for a in stops],
            "food": [{k: f.get(k, "") for k in ("name", "address", "summary", "lng", "lat")} for f in food_pick],
            "total_hours": round(hours, 1),
        })

    refs = []
    for r in kb.routes:
        if r.get("theme") == "地铁沿线":
            continue
        if r.get("days", 1) == days or any(t in r.get("theme", "") + r.get("name", "") for t in (interests or [])):
            refs.append({"name": r["name"], "theme": r.get("theme", ""), "stops": [s["name"] for s in r.get("stops", [])][:8]})
    return {
        "days": days,
        "month": month,
        "season": SEASON_OF_MONTH.get(month) if month else None,
        "interests": interests or [],
        "pace": pace,
        "plan": plan_days,
        "reference_routes": refs[:3],
        "notes": [
            "门票、开放时间以景区官方当日公告为准；博物馆多为周一闭馆、需提前预约。",
            "武汉夏季炎热（7–8 月常超 35℃），梅雨季 6–7 月多雨，请带伞防晒；3–4 月樱花季与节假日热门景点需提前预约。",
        ],
    }


def Counter_most(items: list[str]) -> str:
    from collections import Counter
    items = [i for i in items if i]
    return Counter(items).most_common(1)[0][0] if items else ""


PLAN_TRIP_TOOL = {
    "type": "function",
    "function": {
        "name": "plan_trip",
        "description": "根据天数、兴趣、月份、节奏和出行人群，从官方《武汉旅游产品手册》景点库生成按天的武汉行程草案（含地址、票价、开放时间、游览时长、餐饮街区）。用户询问行程/路线/怎么玩/几天安排时必须调用。",
        "parameters": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "游玩天数 1-7，未说明按 2"},
                "interests": {"type": "array", "items": {"type": "string"}, "description": "兴趣标签，取自：历史/人文/自然/美食/亲子/摄影/夜游/购物/演出/免费/情侣/科技/赏花"},
                "month": {"type": "integer", "description": "出行月份 1-12，未说明则省略"},
                "pace": {"type": "string", "enum": ["relaxed", "normal", "packed"], "description": "节奏"},
                "party": {"type": "string", "description": "出行人群，如 亲子/情侣/朋友/独自/老人"},
                "first_time": {"type": "boolean", "description": "是否第一次来武汉，默认 true"},
                "must_include": {"type": "array", "items": {"type": "string"}, "description": "用户点名要去的景点"},
            },
            "required": ["days"],
        },
    },
}
