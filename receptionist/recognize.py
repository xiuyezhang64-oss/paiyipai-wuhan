"""识别卡：把视觉候选名对回知识库，产出接口契约里的 card / ask / unknown。"""
from __future__ import annotations

import re

from .kb import get_kb
from .vision import VisionResult

ALIASES = {
    "黄鹤楼": "黄鹤楼公园", "省博": "湖北省博物馆", "湖北省博": "湖北省博物馆", "东湖": "东湖风景区",
    "江汉关": "江汉关博物馆", "江汉关大楼": "江汉关博物馆", "省博物馆": "湖北省博物馆", "湖北博物馆": "湖北省博物馆", "长江大桥": "武汉长江大桥", "武汉大桥": "武汉长江大桥", "户部巷": "户部巷美食街",
    "昙华林": "昙华林历史文化街区", "江汉路": "江汉路步行街", "汉街": "楚河汉街", "江滩": "汉口江滩",
    "武大樱花": "武汉大学樱花", "武汉大学": "武汉大学樱花", "黎黄陂路": "黎黄陂路步行街", "磨山": "东湖磨山景区",
}
RELIC_HOME = {"曾侯乙编钟": "湖北省博物馆", "编钟": "湖北省博物馆", "越王勾践剑": "湖北省博物馆", "勾践剑": "湖北省博物馆",
              "元青花四爱图梅瓶": "武汉博物馆", "四爱图梅瓶": "武汉博物馆", "江汉揽胜图": "武汉博物馆",
              "青铜大圆鼎": "盘龙城遗址博物院", "绿松石镶金饰件": "盘龙城遗址博物院"}
FOOD_NOTES = {
    "热干面": "武汉过早第一碗：碱水面拌芝麻酱，要趁热拌匀，本地人配一杯蛋酒。",
    "豆皮": "糯米、鸡蛋、豆皮煎到金黄，三鲜豆皮是老通城的招牌。",
    "面窝": "米浆加黄豆炸的圆饼，中间薄脆四周厚软，常和热干面一起吃。",
    "糊汤粉": "鲜鱼熬的糊汤配细米粉，撒胡椒，蘸油条吃；徐嫂糊汤粉在户部巷。",
    "汤包": "四季美汤包是武汉老字号，先开窗再喝汤。",
    "油饼包烧麦": "粮道街的网红过早，油饼裹着重油烧麦。",
    "烧麦": "武汉烧麦重油重胡椒，严老幺是老字号。",
    "小龙虾": "万松园、雪松路的油焖大虾是夏天的武汉宵夜。",
    "武昌鱼": "团头鲂，清蒸最经典，《武汉概览》称其为经济名贵鱼种。",
    "排骨藕汤": "湖北人的家常汤，蔡甸莲藕粉糯，吉庆街和老字号都有。",
}
ASK_THRESHOLD = 0.6
STREET_CATS = ("都市漫游", "美食街区", "商圈")   # 街景类：没有路牌文字时视觉模型分不清是哪条街
GAP_REJECT = 0.15   # 首选候选不在手册、命中的候选置信度又低这么多 → 说不认识


def _norm(s: str) -> str:
    return re.sub(r"[\s（）()·・\-·]", "", s or "")


def match_attraction(name: str) -> tuple[dict | None, float]:
    kb = get_kb()
    n = _norm(name)
    if not n:
        return None, 0.0
    target = _norm(ALIASES.get(n, n))
    for a in kb.attractions:
        if _norm(a["name"]) == target:
            return a, 1.0
    best, score = None, 0.0
    for a in kb.attractions:
        an = _norm(a["name"])
        if target in an or an in target:
            s = min(len(target), len(an)) / max(len(target), len(an))
            if s > score:
                best, score = a, s
    if best and score >= 0.4:
        return best, round(0.5 + score / 2, 2)
    return None, 0.0


def detect_poster_topic(ocr: str) -> str | None:
    t = (ocr or "").upper()
    if "SAIG" in t or "国际AI大赛" in t or "AI大赛" in t:
        return "saig"
    if "数命" in t or "SPU" in t or "智民里" in t:
        return "community"
    return None


def _spots_for(name: str) -> list[dict]:
    return [s for s in get_kb().spots if s.get("place") == name]


def _stamp_id(name: str) -> str:
    from pypinyin import lazy_pinyin
    return "".join(lazy_pinyin(name))[:24]


def _facts(a: dict) -> dict:
    return {k: a.get(k, "") for k in ("address", "ticket", "hours", "metro")}


def _related(a: dict) -> list[str]:
    kb = get_kb()
    same = [x["name"] for x in kb.attractions
            if x["name"] != a["name"] and x.get("district") == a.get("district") and x.get("category") in ("美食街区", a.get("category"))]
    return same[:3]


def _base(kind_type: str, name: str, conf: float) -> dict:
    return {"kind": "card", "type": kind_type, "name": name, "confidence": round(conf, 2), "intro": "", "facts": {},
            "spots": [], "caption": "", "stamp": {"earned": False, "id": ""}, "source_pages": [], "related": []}


def _named_in(a: dict, text: str) -> bool:
    """文字（OCR 或用户提示）里有没有出现这个景点的名字/别名。"""
    t = _norm(text)
    if not t:
        return False
    core = re.sub(r"(步行街|历史文化街区|美食街|民俗街|风景区|公园|博物馆)$", "", a["name"])
    keys = {a["name"], core} | {k for k, v in ALIASES.items() if v == a["name"]}
    return any(len(_norm(k)) >= 2 and _norm(k) in t for k in keys)


def sticker_name(card: dict) -> str | None:
    """这张卡能做贴纸时返回规范名（/api/see 下发按钮和 /api/sticker 白名单共用同一套名字），否则 None。"""
    if card.get("kind") != "card":
        return None
    name, t = card.get("name") or "", card.get("type")
    if t == "poster":
        return name if name in POSTER_NAMES else None
    if t == "landmark":
        return name if any(a["name"] == name for a in get_kb().attractions) else None
    if t == "relic":
        return max((k for k in RELIC_HOME if k in name), key=len, default=None)
    if t == "food":
        return name if name in FOOD_NOTES else None
    return None


def sticker_names() -> set[str]:
    return {a["name"] for a in get_kb().attractions} | set(RELIC_HOME) | set(FOOD_NOTES) | set(POSTER_NAMES)


POSTER_NAMES = ("数命 SPU 社区", "SAIG 数命 SPU 国际 AI 大赛")


def build_card(vr: VisionResult, hint: str = "") -> dict:
    poster_topic = detect_poster_topic(vr.ocr_text)
    if vr.type == "poster" or poster_topic:
        topic = poster_topic or "community"
        c = _base("poster", "数命 SPU 社区" if topic == "community" else "SAIG 数命 SPU 国际 AI 大赛", 0.9)
        c.update({"topic": topic, "stamp": {"earned": True, "id": "zhiminli" if topic == "community" else "saig"},
                  "related": ["智民里", "光谷创新天地"] if topic == "community" else ["数命 SPU 社区"]})
        return c

    if vr.type == "unknown" or not vr.candidates and vr.type != "menu":
        return {"kind": "unknown", "message": "我还认不出这个，你可以告诉我这是哪里，或者换个角度再拍一张。"}

    if vr.type == "menu":
        lines = [l.strip() for l in vr.ocr_text.splitlines() if l.strip()][:30]
        c = _base("menu", "菜单", 0.9)
        c["menu_lines"] = lines
        return c

    top_name, top_conf = vr.candidates[0]
    if vr.type == "food":
        key = next((k for k in FOOD_NOTES if k in top_name), None)
        c = _base("food", key or top_name, top_conf)
        c["intro"] = FOOD_NOTES.get(key, "")
        c["related"] = ["户部巷美食街", "粮道街", "吉庆民俗街"]
        return c

    if vr.type == "relic":
        home = next((v for k, v in RELIC_HOME.items() if k in top_name), None)
        a = match_attraction(home)[0] if home else None
        c = _base("relic", top_name, top_conf)
        if a:
            c.update({"facts": _facts(a), "stamp": {"earned": True, "id": _stamp_id(a["name"])},
                      "source_pages": [a["source_page"]] if a.get("source_page") else [], "related": [a["name"]]})
        return c

    # landmark
    matched = []
    for idx, (n, conf) in enumerate(vr.candidates):
        a, s = match_attraction(n)
        if a:
            matched.append((a, s * conf, idx, conf))
    not_in_book = {"kind": "unknown", "message": f"看着像「{top_name}」，但手册里没有这个地方。你可以告诉我它在哪条街，我按街区给你介绍。"}
    if not matched:
        return not_in_book
    matched.sort(key=lambda x: -x[1])
    if hint and "都不是" in hint:
        return {"kind": "unknown", "message": "好，那我就不乱猜了。你可以告诉我这是哪条街，我按街区给你介绍。"}
    named = next((m for m in matched if _named_in(m[0], hint)), None) if hint else None
    if named:   # 用户已经点名（反问后选了某一项，不一定是第一项）：以用户说的为准，不再反问
        a, conf, idx, raw = named[0], max(named[1], ASK_THRESHOLD), 0, top_conf
        matched = [named]
    else:
        a, conf, idx, raw = matched[0]
    # 模型最有把握的那个名字手册里没有，只有靠后的低置信候选碰巧对上了景点：不能拿来当答案（普通巷子会被认成名胜）
    if idx > 0 and top_conf - raw >= GAP_REJECT:
        return not_in_book
    # 街景类 + 画面里没有路牌文字 + 模型自己也给了别的候选：实测同一张图两次会认成不同的街，所以反问而不是硬认
    if (a.get("category") in STREET_CATS and len(vr.candidates) > 1
            and not _named_in(a, vr.ocr_text) and not _named_in(a, hint)):
        opts = [a["name"]] + [m[0]["name"] for m in matched[1:2] if m[0]["name"] != a["name"]] + ["都不是"]
        return {"kind": "ask", "question": f"这像是{a['name']}一带的街景，但我没看到路牌，不敢确定。是这里吗？", "options": opts}
    if conf < ASK_THRESHOLD and len(matched) > 1 and matched[1][1] > conf * 0.6:
        opts = [m[0]["name"] for m in matched[:2]]
        return {"kind": "ask", "question": f"这是{opts[0]}还是{opts[1]}？", "options": opts}
    c = _base("landmark", a["name"], conf)
    c.update({"facts": _facts(a), "spots": _spots_for(a["name"]), "tips_hint": vr.tips_hint,
              "stamp": {"earned": True, "id": _stamp_id(a["name"])},
              "source_pages": [a["source_page"]] if a.get("source_page") else [], "related": _related(a)})
    return c
