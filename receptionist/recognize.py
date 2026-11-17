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


def build_card(vr: VisionResult) -> dict:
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
    for n, conf in vr.candidates:
        a, s = match_attraction(n)
        if a:
            matched.append((a, s * conf))
    if not matched:
        return {"kind": "unknown", "message": f"看着像「{top_name}」，但手册里没有这个地方。你可以告诉我它在哪条街，我按街区给你介绍。"}
    matched.sort(key=lambda x: -x[1])
    a, conf = matched[0]
    if conf < ASK_THRESHOLD and len(matched) > 1 and matched[1][1] > conf * 0.6:
        opts = [m[0]["name"] for m in matched[:2]]
        return {"kind": "ask", "question": f"这是{opts[0]}还是{opts[1]}？", "options": opts}
    c = _base("landmark", a["name"], conf)
    c.update({"facts": _facts(a), "spots": _spots_for(a["name"]), "tips_hint": vr.tips_hint,
              "stamp": {"earned": True, "id": _stamp_id(a["name"])},
              "source_pages": [a["source_page"]] if a.get("source_page") else [], "related": _related(a)})
    return c
