# 拍一拍武汉 · 汉小豚 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在现有 `receptionist/` 聊天接待员之上，加「拍一拍」（图片识别 → 识别卡）和「行程单」（模糊需求 → 确定行程 + 时间账 + 费用账 + 天气 + 每站一句因为），手机 H5 首页改版，覆盖赛题四项。

**Architecture:** 视觉模型只负责"看到了什么"（输出候选名 + OCR），匹配与事实全部走本地知识库（`attractions.json` / `handbook/*.md` / 新增 `spots.json`）；行程单由确定性代码排程与算账，LLM 只负责抽参数和写"因为"。接口契约先定，前后端并行。

**Tech Stack:** Python 3.11、FastAPI、openai SDK（OpenRouter，OpenAI 兼容）、Open‑Meteo（天气，免 key）、单文件 H5 前端（无框架）、pytest。

## Global Constraints
- 事实只来自素材包；手册没写的要明说，不编。
- 所有环境变量用 `RECEPTIONIST_*` 前缀（用户全局有 `LLM_MODEL`，不要用通用名）。
- 视觉模型默认 `qwen/qwen3-vl-30b-a3b-instruct`，用 `RECEPTIONIST_VISION_MODEL` 覆盖。
- Windows 控制台 GBK：所有脚本 `PYTHONIOENCODING=utf-8`，文件读写显式 `encoding="utf-8"`。
- 跑命令一律 `uv run --extra receptionist ...`，在仓库根目录执行。
- 提交前问用户（CLAUDE.md 规则）；计划里的 commit 步骤意为"到了可提交点"，由执行者询问后再提交。

## 文件结构
```
receptionist/
  vision.py        图片 → 视觉模型 → VisionResult（type, candidates, ocr_text, tips_hint）
  recognize.py     VisionResult → 匹配知识库 → 识别卡 dict / 反问卡
  itinerary.py     自然语言需求 → 参数（LLM）→ 排程（trip.plan_trip）→ 日期/闭馆/天气/账/因为
  weather.py       Open‑Meteo 预报 + 月气候兜底
  dates.py         中文相对日期解析（确定性，LLM 兜底）
  trip.py          （已有）排程核心；本计划只加 best_time / closed_weekdays 字段的使用
  app.py           （已有）新增 /api/see /api/itinerary /api/about
  knowledge/spots.json      机位表（B 整理）
  knowledge/about.json      关于我（SPU + SAIG）结构化文案
  static/index.html         首页改版（拍一拍 / 排行程 / 关于我 / 对话）
tests/
  test_vision.py test_recognize.py test_dates.py test_itinerary.py test_api_see.py
  fixtures/images/*.jpg     12 张回归图（B 收集）
```

## 接口契约（A/B 并行的依据）

`POST /api/see`  multipart: `image`（jpg/png，≤5MB），可选 `hint`（用户补充的一句话）
→ 200 JSON：
```json
{"kind":"card","type":"landmark|relic|food|menu|poster",
 "name":"黄鹤楼公园","confidence":0.92,
 "intro":"一句讲解（LLM 写，≤80 字）",
 "facts":{"address":"...","ticket":"...","hours":"...","metro":"..."},
 "spots":[{"angle":"松间火锅屋顶拍全景","time":"下午","source_page":200}],
 "caption":"朋友圈文案一句",
 "stamp":{"earned":true,"id":"huanghelou"},
 "source_pages":[6,7],
 "related":["户部巷美食街","昙华林历史文化街区"]}
```
或 `{"kind":"ask","question":"这是黄鹤楼还是晴川阁？","options":["黄鹤楼公园","晴川阁"]}`
或 `{"kind":"unknown","message":"我还认不出这个，你可以告诉我这是哪里"}`
菜单：`type":"menu"`，`facts` 为空，另有 `"menu":[{"zh":"热干面","en":"Hot dry noodles","note":"武汉过早第一碗"}]`。
海报：`type":"poster"`，`topic":"community|saig"`，`intro` 为社区/赛事介绍。

`POST /api/itinerary`  JSON：`{"text":"下周末两天带孩子，想去黄鹤楼","today":"2026-11-17"}`
→ 200 JSON：
```json
{"params":{"start":"2026-11-21","days":2,"party":"亲子","interests":["亲子"],"must":["黄鹤楼公园"],"pace":"relaxed"},
 "weather":[{"date":"2026-11-21","max":18,"min":9,"code":"多云","rain_prob":10,"source":"forecast|climate"}],
 "days":[{"date":"2026-11-21","weekday":"周六","area":"武昌区",
   "stops":[{"name":"黄鹤楼公园","start":"09:00","end":"11:00","reason":"周末上午人少、光线好，先登楼",
             "ticket":"70元/人","hours":"08:30—18:00","transit_next":"步行 10 分钟到户部巷"}],
   "food":[{"name":"户部巷美食街","when":"11:00"}],
   "time_account":{"visit":5.5,"transit":1.0,"meal":1.5,"buffer":0.5,"total":8.5,"budget":9.0},
   "cost_account":{"tickets":140,"transit":40,"meal_range":"80–200","total_range":"260–380"}}],
 "decision":{"question":"你更怕人多还是更怕饿着逛？","options":[{"label":"怕人多","effect":"先黄鹤楼再户部巷"},{"label":"怕饿","effect":"先户部巷再黄鹤楼"}]},
 "notes":["周一省博闭馆，已避开","樱花季需提前预约"],
 "summary":"LLM 写的 3 句总述"}
```

`GET /api/about` → `knowledge/about.json` 原样。

---

### Task 1: 视觉识别 `vision.py`

**Files:**
- Create: `receptionist/vision.py`
- Test: `tests/test_vision.py`

**Interfaces:**
- Produces: `async def see(image_bytes: bytes, hint: str = "") -> VisionResult`，`VisionResult` 为 dataclass：`type: str`（landmark|relic|food|menu|poster|unknown）、`candidates: list[tuple[str, float]]`、`ocr_text: str`、`tips_hint: str`、`raw: dict`。
- Produces: `parse_vision_json(text: str) -> VisionResult`（纯函数，可测）。

- [ ] **Step 1: 写失败测试**

```python
# tests/test_vision.py
import pytest
from receptionist import vision


def test_parse_vision_json_basic():
    txt = '''{"type":"landmark","candidates":[{"name":"黄鹤楼","confidence":0.93},{"name":"晴川阁","confidence":0.2}],"ocr_text":"","tips_hint":"仰拍"}'''
    r = vision.parse_vision_json(txt)
    assert r.type == "landmark" and r.candidates[0] == ("黄鹤楼", 0.93) and r.tips_hint == "仰拍"


def test_parse_vision_json_tolerates_fence_and_garbage():
    txt = "好的，结果如下：```json\n{\"type\":\"food\",\"candidates\":[{\"name\":\"热干面\",\"confidence\":0.8}]}\n```"
    r = vision.parse_vision_json(txt)
    assert r.type == "food" and r.candidates == [("热干面", 0.8)] and r.ocr_text == ""


def test_parse_vision_json_bad_input_is_unknown():
    r = vision.parse_vision_json("不是 json")
    assert r.type == "unknown" and r.candidates == []
```

- [ ] **Step 2: 跑测试确认失败**

Run: `uv run --extra receptionist pytest tests/test_vision.py -q`
Expected: FAIL，`ModuleNotFoundError: receptionist.vision`

- [ ] **Step 3: 实现**

```python
# receptionist/vision.py
"""拍一拍：图片 → 视觉模型 → 结构化候选。模型只负责"看到了什么"，事实由 recognize.py 从知识库取。"""
from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import dataclass, field

from openai import AsyncOpenAI

DEFAULT_VISION_MODEL = "qwen/qwen3-vl-30b-a3b-instruct"
TYPES = ("landmark", "relic", "food", "menu", "poster", "unknown")

PROMPT = """你是武汉城市接待员的"眼睛"。看这张照片，只做识别，不做介绍。严格输出一个 JSON，不要多余文字：
{"type": "landmark|relic|food|menu|poster|unknown",
 "candidates": [{"name": "最可能的中文名", "confidence": 0.0-1.0}, ...最多 3 个],
 "ocr_text": "照片里能读出的文字（海报、菜单、展牌、路牌），没有则空字符串",
 "tips_hint": "如果是风景/建筑，用一句话说这张照片的构图或光线可以怎么改进；否则空字符串"}
规则：
- landmark=武汉的景点/建筑/街区；relic=博物馆里的文物展品；food=一碗/一盘吃的；menu=菜单或价目表；poster=海报/宣传物料/带文字的展板；都不是或看不清=unknown。
- 名称用常见中文全名（如"黄鹤楼""越王勾践剑""热干面"）。不确定就降低 confidence，不要硬猜。
- 人脸不识别身份，只当作构图元素。
用户补充：{hint}"""


@dataclass
class VisionResult:
    type: str = "unknown"
    candidates: list[tuple[str, float]] = field(default_factory=list)
    ocr_text: str = ""
    tips_hint: str = ""
    raw: dict = field(default_factory=dict)


def parse_vision_json(text: str) -> VisionResult:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return VisionResult()
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return VisionResult()
    t = d.get("type") if d.get("type") in TYPES else "unknown"
    cands = []
    for c in d.get("candidates") or []:
        try:
            cands.append((str(c["name"]).strip(), float(c.get("confidence", 0))))
        except (KeyError, TypeError, ValueError):
            continue
    cands.sort(key=lambda x: -x[1])
    return VisionResult(t, cands[:3], str(d.get("ocr_text") or ""), str(d.get("tips_hint") or ""), d)


def _client() -> AsyncOpenAI:
    base = os.environ.get("RECEPTIONIST_BASE_URL") or "https://openrouter.ai/api/v1"
    key = os.environ.get("RECEPTIONIST_API_KEY") or os.environ.get("OPENROUTER_API_KEY") or ""
    if not key:
        raise RuntimeError("缺少 RECEPTIONIST_API_KEY / OPENROUTER_API_KEY")
    return AsyncOpenAI(base_url=base, api_key=key)


def vision_model() -> str:
    return os.environ.get("RECEPTIONIST_VISION_MODEL") or DEFAULT_VISION_MODEL


async def see(image_bytes: bytes, hint: str = "", mime: str = "image/jpeg") -> VisionResult:
    data_url = f"data:{mime};base64," + base64.b64encode(image_bytes).decode()
    resp = await _client().chat.completions.create(
        model=vision_model(), temperature=0.1, max_tokens=400,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": PROMPT.replace("{hint}", hint or "无")},
            {"type": "image_url", "image_url": {"url": data_url}},
        ]}],
    )
    return parse_vision_json(resp.choices[0].message.content or "")
```

- [ ] **Step 4: 跑测试确认通过**

Run: `uv run --extra receptionist pytest tests/test_vision.py -q`
Expected: `3 passed`

- [ ] **Step 5: 真模型冒烟（不进 CI）**

```bash
PYTHONIOENCODING=utf-8 uv run --extra receptionist python -c "
import asyncio,sys;from receptionist.vision import see
print(asyncio.run(see(open(sys.argv[1],'rb').read())))" tests/fixtures/images/huanghelou.jpg
```
Expected: `type='landmark'`，candidates 第一个含"黄鹤楼"。

- [ ] **Step 6: 提交**（先问用户）
`git add receptionist/vision.py tests/test_vision.py && git commit -m "feat(receptionist): vision recognition via VL model"`

---

### Task 2: 知识匹配与识别卡 `recognize.py`

**Files:**
- Create: `receptionist/recognize.py`、`receptionist/knowledge/spots.json`（先放 3 条种子，B 后续补全）
- Modify: `receptionist/kb.py`（加载 `spots.json`，加 `kb.spots: list[dict]`）
- Test: `tests/test_recognize.py`

**Interfaces:**
- Consumes: `vision.VisionResult`；`kb.get_kb()`（`attractions`、`search()`、新增 `spots`）。
- Produces: `match_attraction(name: str) -> tuple[dict | None, float]`（返回景点与匹配分 0–1）；`build_card(vr: VisionResult) -> dict`（返回接口契约里的 card/ask/unknown dict，但 `intro` 与 `caption` 留空由 Task 5 的 LLM 填）；`detect_poster_topic(ocr: str) -> str | None`（"community" / "saig" / None）。

`spots.json` 条目格式：
```json
[{"place":"黄鹤楼公园","angle":"斗级营松间火锅屋顶拍黄鹤楼全景","time":"下午光线柔和","note":"","source_page":200},
 {"place":"武汉长江大桥","angle":"龟山公园拂云亭 270 度看两江三镇","time":"傍晚","note":"","source_page":200},
 {"place":"昙华林历史文化街区","angle":"支巷比主巷更容易出片，涂鸦墙打卡","time":"","note":"","source_page":62}]
```

- [ ] **Step 1: 写失败测试**

```python
# tests/test_recognize.py
import pytest
from receptionist import recognize
from receptionist.vision import VisionResult


def test_match_attraction_exact_and_alias():
    a, s = recognize.match_attraction("黄鹤楼")
    assert a and a["name"] == "黄鹤楼公园" and s >= 0.8
    a, s = recognize.match_attraction("湖北省博")
    assert a and a["name"] == "湖北省博物馆"


def test_match_attraction_none():
    a, s = recognize.match_attraction("迪士尼")
    assert a is None and s == 0


def test_build_card_landmark():
    card = recognize.build_card(VisionResult("landmark", [("黄鹤楼", 0.9)], "", "仰拍"))
    assert card["kind"] == "card" and card["name"] == "黄鹤楼公园"
    assert card["facts"]["ticket"].startswith("70") and card["stamp"]["earned"] is True
    assert any("松间" in s["angle"] for s in card["spots"])


def test_build_card_low_confidence_asks():
    card = recognize.build_card(VisionResult("landmark", [("黄鹤楼", 0.45), ("晴川阁", 0.4)], "", ""))
    assert card["kind"] == "ask" and "黄鹤楼公园" in card["options"]


def test_build_card_unknown():
    card = recognize.build_card(VisionResult("unknown", [], "", ""))
    assert card["kind"] == "unknown"


def test_poster_topic():
    assert recognize.detect_poster_topic("数命SPU社区 智民里") == "community"
    assert recognize.detect_poster_topic("SAIG 国际AI大赛 让AI属于每一个人") == "saig"
    assert recognize.detect_poster_topic("周黑鸭 买一送一") is None


def test_build_card_food_without_attraction_still_card():
    card = recognize.build_card(VisionResult("food", [("热干面", 0.9)], "", ""))
    assert card["kind"] == "card" and card["type"] == "food" and card["name"] == "热干面"
    assert card["stamp"]["earned"] is False
```

- [ ] **Step 2: 跑测试确认失败**

Run: `uv run --extra receptionist pytest tests/test_recognize.py -q`
Expected: FAIL，`ModuleNotFoundError`

- [ ] **Step 3: kb.py 加载 spots.json**

在 `KnowledgeBase.__init__` 里 `self.routes = ...` 之后加：
```python
        self.spots: list[dict] = self._load_json("spots.json")
```

- [ ] **Step 4: 实现 recognize.py**

```python
# receptionist/recognize.py
"""识别卡：把视觉候选名对回知识库，产出接口契约里的 card / ask / unknown。"""
from __future__ import annotations

import re

from .kb import get_kb
from .vision import VisionResult

ALIASES = {
    "黄鹤楼": "黄鹤楼公园", "省博": "湖北省博物馆", "湖北省博": "湖北省博物馆", "东湖": "东湖风景区",
    "江汉关": "江汉关博物馆", "长江大桥": "武汉长江大桥", "武汉大桥": "武汉长江大桥", "户部巷": "户部巷美食街",
    "昙华林": "昙华林历史文化街区", "江汉路": "江汉路步行街", "汉街": "楚河汉街", "江滩": "汉口江滩",
    "武大樱花": "武汉大学樱花", "武汉大学": "武汉大学樱花", "古德寺": "古德寺", "晴川阁": "晴川阁",
}
RELIC_HOME = {"曾侯乙编钟": "湖北省博物馆", "编钟": "湖北省博物馆", "越王勾践剑": "湖北省博物馆", "勾践剑": "湖北省博物馆",
              "元青花四爱图梅瓶": "武汉博物馆", "江汉揽胜图": "武汉博物馆", "青铜大圆鼎": "盘龙城遗址博物院"}
FOOD_NOTES = {
    "热干面": "武汉过早第一碗：碱水面拌芝麻酱，要趁热拌匀，配一杯蛋酒。",
    "豆皮": "糯米、鸡蛋、豆皮煎到金黄，三鲜豆皮是老通城的招牌。",
    "面窝": "米浆加黄豆炸的圆饼，中间薄脆四周厚软，配热干面吃。",
    "糊汤粉": "鲜鱼熬的糊汤配细米粉，撒胡椒，蘸油条吃，徐嫂糊汤粉在户部巷。",
    "汤包": "四季美汤包是武汉老字号，先开窗再喝汤。",
    "油饼包烧麦": "粮道街的网红过早，油饼裹着重油烧麦。",
    "小龙虾": "万松园、雪松路的油焖大虾是夏天的武汉宵夜。",
    "武昌鱼": "团头鲂，清蒸最经典，手册称其为经济名贵鱼种。",
}
ASK_THRESHOLD = 0.6
_TOKEN = re.compile(r"[一-鿿]+")


def _norm(s: str) -> str:
    return re.sub(r"[\s（）()·・\-]", "", s)


def match_attraction(name: str) -> tuple[dict | None, float]:
    kb = get_kb()
    n = _norm(name)
    if not n:
        return None, 0.0
    target = ALIASES.get(n, n)
    for a in kb.attractions:
        if _norm(a["name"]) == _norm(target):
            return a, 1.0
    best, score = None, 0.0
    for a in kb.attractions:
        an = _norm(a["name"])
        if n in an or an in n:
            s = min(len(n), len(an)) / max(len(n), len(an))
            if s > score:
                best, score = a, s
    if best and score >= 0.4:
        return best, round(0.5 + score / 2, 2)
    return None, 0.0


def detect_poster_topic(ocr: str) -> str | None:
    t = ocr.upper()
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


def build_card(vr: VisionResult) -> dict:
    if vr.type == "unknown" or (not vr.candidates and vr.type != "poster"):
        return {"kind": "unknown", "message": "我还认不出这个，你可以告诉我这是哪里，或者换个角度再拍一张。"}

    if vr.type == "poster" or detect_poster_topic(vr.ocr_text):
        topic = detect_poster_topic(vr.ocr_text) or "community"
        return {"kind": "card", "type": "poster", "topic": topic, "name": "数命 SPU 社区" if topic == "community" else "SAIG 数命 SPU 国际 AI 大赛",
                "confidence": 0.9, "intro": "", "facts": {}, "spots": [], "caption": "", "stamp": {"earned": True, "id": "zhiminli" if topic == "community" else "saig"},
                "source_pages": [], "related": ["智民里", "光谷创新天地"] if topic == "community" else ["数命 SPU 社区"]}

    if vr.type == "menu":
        lines = [l.strip() for l in vr.ocr_text.splitlines() if l.strip()][:30]
        return {"kind": "card", "type": "menu", "name": "菜单", "confidence": 0.9, "intro": "", "facts": {}, "spots": [], "caption": "",
                "stamp": {"earned": False, "id": ""}, "source_pages": [], "related": [], "menu_lines": lines}

    top_name, top_conf = vr.candidates[0]
    if vr.type == "food":
        key = next((k for k in FOOD_NOTES if k in top_name), None)
        return {"kind": "card", "type": "food", "name": key or top_name, "confidence": top_conf, "intro": FOOD_NOTES.get(key, ""),
                "facts": {}, "spots": [], "caption": "", "stamp": {"earned": False, "id": ""}, "source_pages": [],
                "related": ["户部巷美食街", "粮道街", "吉庆民俗街"]}

    if vr.type == "relic":
        home = next((v for k, v in RELIC_HOME.items() if k in top_name), None)
        a, _ = match_attraction(home) if home else (None, 0.0)
        return {"kind": "card", "type": "relic", "name": top_name, "confidence": top_conf, "intro": "", "facts": _facts(a) if a else {},
                "spots": [], "caption": "", "stamp": {"earned": bool(a), "id": _stamp_id(a["name"]) if a else ""},
                "source_pages": [a["source_page"]] if a and a.get("source_page") else [], "related": [a["name"]] if a else []}

    # landmark
    matched = [(match_attraction(n), c) for n, c in vr.candidates]
    matched = [(a, s * c) for (a, s), c in matched if a]
    if not matched:
        return {"kind": "unknown", "message": f"看着像「{top_name}」，但手册里没有这个地方。你可以告诉我它在哪条街，我按街区给你介绍。"}
    matched.sort(key=lambda x: -x[1])
    a, conf = matched[0]
    if conf < ASK_THRESHOLD and len(matched) > 1 and matched[1][1] > conf * 0.6:
        opts = [m[0]["name"] for m in matched[:2]]
        return {"kind": "ask", "question": f"这是{opts[0]}还是{opts[1]}？", "options": opts}
    return {"kind": "card", "type": "landmark", "name": a["name"], "confidence": round(conf, 2), "intro": "", "facts": _facts(a),
            "spots": _spots_for(a["name"]), "caption": "", "tips_hint": vr.tips_hint,
            "stamp": {"earned": True, "id": _stamp_id(a["name"])}, "source_pages": [a["source_page"]] if a.get("source_page") else [],
            "related": _related(a)}


def _related(a: dict) -> list[str]:
    kb = get_kb()
    same = [x["name"] for x in kb.attractions if x is not a and x.get("district") == a.get("district") and x.get("category") in ("美食街区", a.get("category"))]
    return same[:3]
```

- [ ] **Step 5: 跑测试确认通过**

Run: `uv run --extra receptionist pytest tests/test_recognize.py -q`
Expected: `7 passed`（若 `湖北省博` 别名未命中，检查 ALIASES 的 `_norm` 处理）

- [ ] **Step 6: 提交**（先问用户）
`git add receptionist/recognize.py receptionist/kb.py receptionist/knowledge/spots.json tests/test_recognize.py && git commit -m "feat(receptionist): knowledge matching and recognition cards"`

---

### Task 3: 日期解析 `dates.py`

**Files:**
- Create: `receptionist/dates.py`
- Test: `tests/test_dates.py`

**Interfaces:**
- Produces: `resolve(text: str, today: date) -> tuple[date | None, int | None]`，返回（开始日期，天数）。解析不到的返回 `(None, None)`，由 Task 4 的 LLM 抽参兜底。

- [ ] **Step 1: 写失败测试**

```python
# tests/test_dates.py
from datetime import date
from receptionist import dates

T = date(2026, 11, 17)  # 周二


def test_tomorrow():
    assert dates.resolve("明天去一天", T) == (date(2026, 11, 18), 1)


def test_this_weekend_and_next_weekend():
    assert dates.resolve("这周末两天", T) == (date(2026, 11, 21), 2)
    assert dates.resolve("下周末玩两天", T) == (date(2026, 11, 28), 2)


def test_national_day():
    assert dates.resolve("国庆去三天", T) == (date(2027, 10, 1), 3)


def test_mid_month():
    s, n = dates.resolve("12月中旬玩 3 天", T)
    assert s == date(2026, 12, 15) and n == 3


def test_explicit_date():
    assert dates.resolve("11月25日到27日", T) == (date(2026, 11, 25), 3)


def test_unknown():
    assert dates.resolve("带孩子玩", T) == (None, None)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `uv run --extra receptionist pytest tests/test_dates.py -q` → FAIL

- [ ] **Step 3: 实现**

```python
# receptionist/dates.py
"""中文相对日期解析（确定性）。覆盖：明天/后天、这周末/下周末、国庆/春节(近似)/元旦/五一、X月上中下旬、X月X日(到X日)、N天。"""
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
    m = re.search(r"([0-9一两二三四五六七八九十]+)\s*[天日]", text)
    if m:
        return _num(m.group(1))
    if "一日游" in text or "一天" in text:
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
        sat = _next_weekday(today, 5, strictly_after=True) + timedelta(days=7 if today.weekday() >= 5 else 0)
        return sat, n or 2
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
    m = re.search(r"(\d{1,2})月(\d{1,2})[日号](?:到|至|-|—)?(\d{1,2})?[日号]?", t)
    if m:
        mon, d1 = int(m.group(1)), int(m.group(2))
        y = today.year if (mon, d1) >= (today.month, today.day) else today.year + 1
        start = date(y, mon, d1)
        if m.group(3):
            return start, int(m.group(3)) - d1 + 1
        return start, n or 1
    m = re.search(r"(\d{1,2})月(上|中|下)旬", t)
    if m:
        mon = int(m.group(1)); dd = {"上": 5, "中": 15, "下": 25}[m.group(2)]
        y = today.year if (mon, dd) >= (today.month, today.day) else today.year + 1
        return date(y, mon, dd), n or 2
    return None, n
```

- [ ] **Step 4: 跑测试确认通过** → `6 passed`

- [ ] **Step 5: 提交**（先问用户）`git commit -m "feat(receptionist): chinese relative date parsing"`

---

### Task 4: 天气 `weather.py`

**Files:**
- Create: `receptionist/weather.py`
- Test: `tests/test_weather.py`

**Interfaces:**
- Produces: `async def forecast(start: date, days: int) -> list[dict]`，每项 `{"date","max","min","code","rain_prob","source"}`，`source` 为 `forecast` 或 `climate`；`CLIMATE` 常量（月均高低温与雨日）；`label(code:int)->str`；`async def _open_meteo(start, days) -> list[dict]`（可被测试 monkeypatch）。

- [ ] **Step 1: 写失败测试**

```python
# tests/test_weather.py
import asyncio
from datetime import date
from receptionist import weather


def test_climate_fallback_when_far_future(monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("no net")
    monkeypatch.setattr(weather, "_open_meteo", boom)
    out = asyncio.run(weather.forecast(date(2027, 4, 1), 2))
    assert len(out) == 2 and out[0]["source"] == "climate" and out[0]["max"] == weather.CLIMATE[4]["max"]


def test_label():
    assert weather.label(0) == "晴" and weather.label(61) == "小雨"
```

- [ ] **Step 2: 跑测试确认失败** → FAIL

- [ ] **Step 3: 实现**

```python
# receptionist/weather.py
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
CODES = {0: "晴", 1: "晴间多云", 2: "多云", 3: "阴", 45: "雾", 48: "雾", 51: "毛毛雨", 53: "毛毛雨", 55: "毛毛雨", 61: "小雨", 63: "中雨", 65: "大雨",
         71: "小雪", 73: "中雪", 75: "大雪", 80: "阵雨", 81: "阵雨", 82: "强阵雨", 95: "雷雨", 96: "雷雨", 99: "雷雨"}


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
        out.append({"date": d.isoformat(), "max": c["max"], "min": c["min"], "code": "多云", "rain_prob": round(c["rain"] / 30 * 100), "source": "climate"})
    return out
```

- [ ] **Step 4: 跑测试** → `2 passed`；再手动 `forecast(date.today()+1 天, 2)` 看 `source=="forecast"`。

- [ ] **Step 5: 提交**（先问用户）`git commit -m "feat(receptionist): weather with open-meteo and climate fallback"`

---

### Task 5: 行程单 `itinerary.py`

**Files:**
- Create: `receptionist/itinerary.py`
- Modify: `receptionist/trip.py`（`plan_trip` 增加 `exclude: set[str]` 参数，排程时跳过；`stops` 输出带 `district`）
- Test: `tests/test_itinerary.py`

**Interfaces:**
- Consumes: `dates.resolve`、`weather.forecast`、`trip.plan_trip(days, interests, month, pace, party, first_time, must_include, exclude)`、`llm`（抽参与写总述，可 monkeypatch）。
- Produces: `async def build(text: str, today: date | None = None, llm_extract=None, llm_write=None) -> dict`（接口契约结构）；`closed_on(a: dict, d: date) -> bool`；`schedule_day(stops, date, pace) -> list[dict]`（给每站 start/end）；`time_account(...)`、`cost_account(...)`、`decision_for(day) -> dict | None`。

- [ ] **Step 1: 写失败测试**

```python
# tests/test_itinerary.py
import asyncio
from datetime import date
from receptionist import itinerary
from receptionist.kb import get_kb

MON = date(2026, 11, 23)


def test_closed_on_monday_for_provincial_museum():
    a = next(x for x in get_kb().attractions if x["name"] == "湖北省博物馆")
    assert itinerary.closed_on(a, MON) is True and itinerary.closed_on(a, date(2026, 11, 24)) is False


def test_schedule_day_assigns_times():
    stops = [{"name": "黄鹤楼公园", "duration_hours": 2}, {"name": "昙华林历史文化街区", "duration_hours": 2}]
    out = itinerary.schedule_day(stops, date(2026, 11, 21), "normal")
    assert out[0]["start"] == "09:00" and out[0]["end"] == "11:00" and out[1]["start"] >= "11:00"


def test_cost_account_counts_tickets_per_person():
    stops = [{"ticket": "70元/人（学生票、60岁以上老人票半价）"}, {"ticket": "免费，需预约"}]
    acc = itinerary.cost_account(stops, people=2)
    assert acc["tickets"] == 140 and "–" in acc["meal_range"]


def _fake_extract(text, today):
    return {"days": 2, "party": "亲子", "interests": ["亲子"], "must": ["黄鹤楼公园"], "pace": "relaxed", "people": 3}


def _fake_write(payload):
    return "总述。"


def test_build_avoids_monday_museum_and_keeps_must(monkeypatch):
    async def fake_forecast(start, days):
        return [{"date": "2026-11-23", "max": 15, "min": 7, "code": "多云", "rain_prob": 10, "source": "forecast"}] * days
    monkeypatch.setattr(itinerary.weather, "forecast", fake_forecast)
    r = asyncio.run(itinerary.build("周一开始玩两天带孩子，想去黄鹤楼", today=date(2026, 11, 17), llm_extract=_fake_extract, llm_write=_fake_write, start_override=MON))
    names = [s["name"] for d in r["days"] for s in d["stops"]]
    assert "黄鹤楼公园" in names
    day1 = r["days"][0]
    assert day1["weekday"] == "周一" and "湖北省博物馆" not in [s["name"] for s in day1["stops"]]
    assert all(s["reason"] for d in r["days"] for s in d["stops"])
    assert r["days"][0]["time_account"]["total"] <= r["days"][0]["time_account"]["budget"] + 0.01
```

- [ ] **Step 2: 跑测试确认失败** → FAIL

- [ ] **Step 3: trip.py 加 exclude**

`plan_trip(...)` 签名加 `exclude: set[str] | None = None`；`pool = [a for a in attractions if a.get("category") != "美食街区" and a["name"] not in (exclude or set())]`。`stops` 字典里加 `"district"`。

- [ ] **Step 4: 实现 itinerary.py**

```python
# receptionist/itinerary.py
"""行程单：模糊需求 → 唯一方案 + 时间账 + 费用账 + 天气 + 每站一句因为 + 分歧一问。排程确定性，LLM 只抽参数和写总述。"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta

from . import dates, trip, weather
from .kb import get_kb

WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
CN_WD = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
DAY_START = {"relaxed": 9.5, "normal": 9.0, "packed": 8.5}
TRANSIT_SAME_DISTRICT, TRANSIT_CROSS = 0.33, 0.75   # 小时
MEAL = 1.25
BUFFER = 0.5
TRANSIT_COST_PER_HOP = {"same": 6, "cross": 20}     # 元/人：地铁 vs 打车粗估
MEAL_RANGE = {"relaxed": (60, 150), "normal": (80, 200), "packed": (80, 200)}  # 元/人/天


def closed_on(a: dict, d: date) -> bool:
    h = a.get("hours", "")
    for m in re.finditer(r"周([一二三四五六日天])闭馆", h):
        if CN_WD[m.group(1)] == d.weekday():
            return "法定节假日除外" not in h or not _is_holiday(d)
    return False


def _is_holiday(d: date) -> bool:
    return (d.month, d.day) in {(1, 1), (5, 1), (10, 1), (10, 2), (10, 3)}


def _fmt(h: float) -> str:
    return f"{int(h):02d}:{int(round((h - int(h)) * 60)):02d}"


def schedule_day(stops: list[dict], d: date, pace: str) -> list[dict]:
    t = DAY_START.get(pace, 9.0)
    out = []
    for i, s in enumerate(stops):
        dur = float(s.get("duration_hours") or 2)
        if t < 12.5 <= t + dur and i > 0:  # 跨午饭
            t += MEAL
        item = dict(s); item["start"], item["end"] = _fmt(t), _fmt(t + dur)
        t += dur
        if i < len(stops) - 1:
            cross = s.get("district") != stops[i + 1].get("district")
            hop = TRANSIT_CROSS if cross else TRANSIT_SAME_DISTRICT
            item["transit_next"] = ("跨区 " if cross else "同片区 ") + f"约 {int(hop * 60)} 分钟"
            t += hop
        out.append(item)
    return out


def time_account(stops: list[dict], pace: str) -> dict:
    visit = sum(float(s.get("duration_hours") or 2) for s in stops)
    transit = sum(TRANSIT_CROSS if a.get("district") != b.get("district") else TRANSIT_SAME_DISTRICT for a, b in zip(stops, stops[1:]))
    total = round(visit + transit + MEAL + BUFFER, 1)
    return {"visit": round(visit, 1), "transit": round(transit, 1), "meal": MEAL, "buffer": BUFFER, "total": total,
            "budget": trip.HOURS_PER_DAY.get(pace, 7.5) + MEAL + BUFFER}


def _ticket_price(t: str) -> int:
    m = re.search(r"(\d+)\s*元", t or "")
    return int(m.group(1)) if m else 0


def cost_account(stops: list[dict], people: int = 1, pace: str = "normal") -> dict:
    tickets = sum(_ticket_price(s.get("ticket", "")) for s in stops) * people
    hops = [("cross" if a.get("district") != b.get("district") else "same") for a, b in zip(stops, stops[1:])]
    transit = sum(TRANSIT_COST_PER_HOP[h] for h in hops) * people + 10 * people
    lo, hi = MEAL_RANGE.get(pace, (80, 200))
    return {"tickets": tickets, "transit": transit, "meal_range": f"{lo * people}–{hi * people}",
            "total_range": f"{tickets + transit + lo * people}–{tickets + transit + hi * people}", "people": people,
            "note": "门票按手册标价、成人票计；交通按地铁/打车粗估；餐饮给区间不给具体数。"}


def reason_for(s: dict, idx: int, d: date, wx: dict | None) -> str:
    bits = []
    if idx == 0:
        bits.append("上午人少、精力好，先去最值得排队的")
    if s.get("category") == "文博":
        bits.append("室内，不受天气影响")
        if wx and wx.get("rain_prob", 0) >= 50:
            bits.append("今天雨概率高，博物馆优先")
    if "需预约" in s.get("ticket", "") or "需提前预约" in s.get("ticket", ""):
        bits.append("要提前预约")
    if s.get("category") in ("长江游览",) or "夜" in " ".join(s.get("tags", [])):
        bits.append("放傍晚看江景更好")
    if d.weekday() >= 5 and s.get("level") == "5A":
        bits.append("周末 5A 景区建议开门就到")
    return "；".join(bits) or "顺路，和前后站同片区"


def decision_for(day: dict) -> dict | None:
    names = [s["name"] for s in day["stops"]]
    foods = [f["name"] for f in day.get("food", [])]
    if "黄鹤楼公园" in names and "户部巷美食街" in foods:
        return {"question": "你更怕人多，还是更怕饿着逛？", "options": [
            {"label": "怕人多", "effect": "先黄鹤楼再户部巷（上午人少、光线好）"},
            {"label": "怕饿", "effect": "先户部巷过早再登楼（户部巷早上最热闹）"}]}
    if any("东湖" in n for n in names):
        return {"question": "东湖想骑车还是坐船？", "options": [
            {"label": "骑车", "effect": "从听涛景区梨园入口租车走绿道"},
            {"label": "坐船", "effect": "磨山码头游船看湖景，少走路"}]}
    return None


def _reorder_for_weather(stops: list[dict], wx: dict | None) -> list[dict]:
    if not wx:
        return stops
    hot = wx.get("max", 0) >= 34
    rainy = wx.get("rain_prob", 0) >= 60
    if not (hot or rainy):
        return stops
    indoor = [s for s in stops if s.get("category") in ("文博", "演艺", "科技研学", "商圈")]
    outdoor = [s for s in stops if s not in indoor]
    # 高温：户外放早上，室内放中午；下雨：室内优先
    return (outdoor[:1] + indoor + outdoor[1:]) if hot else (indoor + outdoor)


DEFAULT_PARAMS = {"days": 2, "party": "", "interests": [], "must": [], "pace": "normal", "people": 1}


async def build(text: str, today: date | None = None, llm_extract=None, llm_write=None, start_override: date | None = None) -> dict:
    today = today or date.today()
    start, n = dates.resolve(text, today)
    params = dict(DEFAULT_PARAMS)
    if llm_extract:
        params.update({k: v for k, v in (llm_extract(text, today) or {}).items() if v not in (None, "", [])})
    if n:
        params["days"] = n
    start = start_override or start or today + timedelta(days=1)
    days = max(1, min(int(params["days"]), 7))
    wx = await weather.forecast(start, days)

    kb = get_kb()
    # 闭馆日：按天排除
    plan_days = []
    exclude_global: set[str] = set()
    used: set[str] = set()
    for i in range(days):
        d = start + timedelta(days=i)
        closed = {a["name"] for a in kb.attractions if closed_on(a, d)}
        p = trip.plan_trip(days=1, interests=params["interests"], month=d.month, pace=params["pace"], party=params["party"],
                           first_time=True, must_include=[m for m in params["must"] if m not in used] if i == 0 else [], exclude=closed | used | exclude_global)
        day = p["plan"][0]
        stops = _reorder_for_weather(day["stops"], wx[i] if i < len(wx) else None)
        stops = schedule_day(stops, d, params["pace"])
        for j, s in enumerate(stops):
            s["reason"] = reason_for(s, j, d, wx[i] if i < len(wx) else None)
            used.add(s["name"])
        for f in day["food"]:
            used.add(f["name"])
        entry = {"date": d.isoformat(), "weekday": WEEKDAYS[d.weekday()], "area": day["area"], "stops": stops,
                 "food": [{"name": f["name"], "when": "12:30", "summary": f.get("summary", "")} for f in day["food"]],
                 "time_account": time_account(stops, params["pace"]), "cost_account": cost_account(stops, params.get("people", 1), params["pace"]),
                 "closed_avoided": sorted(closed & {a["name"] for a in kb.attractions if a.get("level") in ("5A", "4A") or a.get("category") == "文博"})[:3]}
        entry["decision"] = decision_for(entry)
        plan_days.append(entry)

    notes = [f"{WEEKDAYS[(start + timedelta(days=i)).weekday()]}（{(start + timedelta(days=i)).isoformat()}）闭馆已避开：{'、'.join(e['closed_avoided'])}"
             for i, e in enumerate(plan_days) if e["closed_avoided"]]
    if any(w["source"] == "climate" for w in wx):
        notes.append("出发日超出 15 天预报范围，天气按月气候估计。")
    notes.append("门票按手册标价，以景区当日公告为准；博物馆多需提前预约。")
    result = {"params": {"start": start.isoformat(), **{k: params[k] for k in ("days", "party", "interests", "must", "pace", "people")}},
              "weather": wx, "days": plan_days, "decision": next((e["decision"] for e in plan_days if e["decision"]), None), "notes": notes, "summary": ""}
    if llm_write:
        result["summary"] = llm_write(result) or ""
    return result
```

- [ ] **Step 5: 跑测试** → `4 passed`

- [ ] **Step 6: 提交**（先问用户）`git commit -m "feat(receptionist): deterministic itinerary with accounts, weather, reasons"`

---

### Task 6: LLM 抽参与讲解 `llm.py` 扩展 + 三个接口 `app.py`

**Files:**
- Modify: `receptionist/llm.py`（加 `extract_trip_params(text, today) -> dict`、`write_itinerary_summary(result) -> str`、`write_card_text(card) -> tuple[str, str]`，均同步封装 `AsyncOpenAI` 调用）
- Modify: `receptionist/app.py`（加 `/api/see`、`/api/itinerary`、`/api/about`）
- Create: `receptionist/knowledge/about.json`
- Test: `tests/test_api_see.py`

**Interfaces:**
- `POST /api/see`、`POST /api/itinerary`、`GET /api/about` 严格按"接口契约"。

- [ ] **Step 1: about.json**

```json
{"name": "汉小豚", "product": "拍一拍武汉", "tagline": "举手机拍一拍，江豚就接待你",
 "spu": {"title": "SPU · Super Person Unit 超级个体单元", "formula": "U = P^S",
  "abilities": ["独立判断", "调用 AI", "组织任务", "完成交付", "承担责任"],
  "text": "数命科技提出的 AI 时代最小价值创造单元：一个人加上 AI，就有可能完成过去需要一个团队才能完成的工作。P 是人的决断力，S 是 AI 的外部超级能力；P 大于 1 时 S 放大价值，P 在 0 到 1 之间时 S 越大价值越趋近于零。"},
 "saig": {"title": "SAIG 数命 SPU 国际 AI 大赛 · S01", "slogan": "让 AI 属于每一个人",
  "facts": ["由数命 SPU·江岸社区发起，出资 100 万美元", "线上预选 → 48 小时线下赛 → 3 个月市场验证", "题目来自湖北、湖南、江西、河北、台湾的真实订单",
            "2026-11-20 报名截止，11-23 公布入围，12-18 12:00 智民里开赛，12-20 12:00 截止并路演", "108 个线下席位；最终成绩 = 现场 40% + 市场检验 60%"],
  "url": "https://www.dlife.love"},
 "community": {"title": "数命 SPU 社区", "places": ["江岸智民里（百年老里份）", "光谷创新天地"], "area": "近 8000 平方米",
  "text": "以真实订单驱动：企业出需求，社区对接人才与智能体交付；AI 工坊、智能体体验区、以订单养才、OPC 一人公司孵化。"},
 "how_built": "一个人 + AI：官方素材包整理成知识库（211 页手册 → 203 个景点、31 条线路），视觉模型做眼睛，确定性代码排行程算账，大模型只负责理解和表达。"}
```

- [ ] **Step 2: 写失败测试（接口用 TestClient，视觉与 LLM 打桩）**

```python
# tests/test_api_see.py
import io
from fastapi.testclient import TestClient
from receptionist import app as appmod
from receptionist.vision import VisionResult


def test_see_returns_card(monkeypatch):
    async def fake_see(b, hint="", mime="image/jpeg"):
        return VisionResult("landmark", [("黄鹤楼", 0.9)], "", "")
    monkeypatch.setattr(appmod.vision, "see", fake_see)
    monkeypatch.setattr(appmod.llm, "write_card_text", lambda card: ("讲解", "文案"))
    c = TestClient(appmod.app)
    r = c.post("/api/see", files={"image": ("a.jpg", io.BytesIO(b"xx"), "image/jpeg")})
    assert r.status_code == 200 and r.json()["kind"] == "card" and r.json()["intro"] == "讲解"


def test_about():
    r = TestClient(appmod.app).get("/api/about")
    assert r.json()["spu"]["formula"] == "U = P^S"
```

- [ ] **Step 3: llm.py 加三个函数**

```python
# 追加到 receptionist/llm.py 末尾
import asyncio as _asyncio
from datetime import date as _date


async def _ask(system: str, user: str, max_tokens: int = 400, temperature: float = 0.4) -> str:
    r = await _client().chat.completions.create(model=model_name(), temperature=temperature, max_tokens=max_tokens,
                                                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    return r.choices[0].message.content or ""


def extract_trip_params(text: str, today: _date) -> dict:
    sys_ = ("从用户一句话里抽旅行参数，只输出 JSON：{\"days\":int|null,\"party\":\"亲子|情侣|朋友|独自|老人|\",\"interests\":[历史/人文/自然/美食/亲子/摄影/夜游/购物/演出/免费/情侣/科技/赏花 子集],"
            "\"must\":[用户点名要去的景点全名],\"pace\":\"relaxed|normal|packed\",\"people\":int|null}。带孩子=亲子+relaxed；没说的用 null 或空。")
    out = _asyncio.run(_ask(sys_, f"今天 {today}。用户：{text}", 200, 0.1))
    m = re.search(r"\{.*\}", out, re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        return {}


def write_itinerary_summary(result: dict) -> str:
    return _asyncio.run(_ask(PERSONA + "\n现在只写行程单的总述：3 句话，第一句说方案骨架（几天、各天片区），第二句说为什么这样排（闭馆/天气/预约/体力），第三句给一个提醒。不要列表。",
                             json.dumps({k: result[k] for k in ("params", "weather", "days", "notes")}, ensure_ascii=False)[:6000], 300))


def write_card_text(card: dict) -> tuple[str, str]:
    kb = get_kb()
    ctx = kb.context_for(card.get("name", ""), k=3, max_chars=1800)
    out = _asyncio.run(_ask(PERSONA + "\n现在用户拍到了下面这个东西。只输出 JSON：{\"intro\":\"≤80 字的一句讲解，只用检索资料里的事实\",\"caption\":\"一句适合发朋友圈的文案，≤40 字，可带一个 emoji\"}",
                             f"识别结果：{json.dumps({k: card.get(k) for k in ('type', 'name', 'facts', 'spots')}, ensure_ascii=False)}\n检索资料：\n{ctx}", 300, 0.6))
    m = re.search(r"\{.*\}", out, re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        d = {}
    return str(d.get("intro") or ""), str(d.get("caption") or "")
```
`import re` 已在文件顶部（若没有则加上）。

- [ ] **Step 4: app.py 加接口**

```python
# 追加到 receptionist/app.py（在 app.mount 之前）
from datetime import date as _date
from fastapi import File, Form, UploadFile
from . import itinerary, recognize, vision

ABOUT = json.loads((Path(__file__).parent / "knowledge" / "about.json").read_text(encoding="utf-8"))


@app.get("/api/about")
async def about() -> dict:
    return ABOUT


@app.post("/api/see")
async def see(image: UploadFile = File(...), hint: str = Form("")) -> dict:
    data = await image.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "图片超过 5MB")
    vr = await vision.see(data, hint, image.content_type or "image/jpeg")
    card = recognize.build_card(vr)
    if card["kind"] == "card" and card["type"] in ("landmark", "relic", "poster", "food"):
        try:
            intro, caption = await asyncio.to_thread(llm.write_card_text, card)
            card["intro"] = card["intro"] or intro
            card["caption"] = caption
        except Exception as e:  # noqa: BLE001
            card["caption"] = ""
            card.setdefault("warnings", []).append(f"讲解生成失败：{type(e).__name__}")
    if card["kind"] == "card" and card["type"] == "poster":
        card["intro"] = card["intro"] or (ABOUT["community"]["text"] if card["topic"] == "community" else "；".join(ABOUT["saig"]["facts"][:3]))
    return card


class ItineraryReq(BaseModel):
    text: str
    today: str | None = None


@app.post("/api/itinerary")
async def itinerary_api(req: ItineraryReq) -> dict:
    today = _date.fromisoformat(req.today) if req.today else _date.today()
    return await itinerary.build(req.text, today=today,
                                 llm_extract=lambda t, d: llm.extract_trip_params(t, d),
                                 llm_write=lambda r: llm.write_itinerary_summary(r))
```
顶部加 `import asyncio`。注意 `llm.extract_trip_params` 内部用 `asyncio.run`，在事件循环里调用会报错，因此 `build` 里对 `llm_extract/llm_write` 的调用要包成 `await asyncio.to_thread(...)`：在 Task 5 的 `build` 中把 `llm_extract(text, today)` 改为 `await _maybe_thread(llm_extract, text, today)`，`_maybe_thread` 定义为：
```python
async def _maybe_thread(fn, *a):
    import asyncio, inspect
    if inspect.iscoroutinefunction(fn):
        return await fn(*a)
    return await asyncio.to_thread(fn, *a)
```
测试里的 `_fake_extract` 是普通函数，同样走线程，行为不变。

- [ ] **Step 5: 跑测试** → `tests/test_api_see.py` 2 passed；全量 `uv run --extra receptionist pytest tests/test_receptionist.py tests/test_vision.py tests/test_recognize.py tests/test_dates.py tests/test_weather.py tests/test_itinerary.py tests/test_api_see.py -q` 全绿。

- [ ] **Step 6: 提交**（先问用户）`git commit -m "feat(receptionist): /api/see /api/itinerary /api/about"`

---

### Task 7: 前端首页改版（B 可独立做，按接口契约）

**Files:**
- Modify: `receptionist/static/index.html`

要求：
- 首页顶部两个大按钮：「📷 拍一拍」（`<input type="file" accept="image/*" capture="environment">`）、「🗺️ 排行程」（一个输入框 + 示例 chip："下周末两天带孩子""国庆三天想看博物馆""明天一天吃遍武汉"）。
- 识别卡渲染：名称 + 置信度小字、intro、facts 四行、spots 列表（"怎么拍"）、caption 带「复制」按钮、related 三个 chip（点了发到对话）、`ask` 渲染两个按钮（点了带 `hint` 重发同一张图）、`unknown` 渲染提示 + 「告诉它是哪里」输入。
- 盖章条：页面顶部一行小圆章，`localStorage` 存已获得的 `stamp.id`，显示 `n/12`。
- 行程单渲染：按天分段，每站 `start–end 名称`，下面灰字 reason + transit_next；天头显示日期、星期、天气（max/min、code、rain_prob）；底部两张账（时间账、费用账）；`decision` 渲染成问题 + 两个按钮（点了把 effect 作为 hint 重新请求）；`notes` 列表；`summary` 放最上面。
- 「关于我」：右上角按钮，弹层展示 `/api/about`：SPU（公式、五项能力）、SAIG（口号、五条事实、官网）、社区、how_built。
- 保留现有对话区，放在底部折叠。
- 语音播报按钮保留。
- 手机 375px 宽不横向滚动；深色模式沿用现有变量。

验收：手机浏览器打开，拍一张（或选图）出卡；输入"下周末两天带孩子"出行程单；关于我能打开；盖章计数变化。

- [ ] **提交**（先问用户）`git commit -m "feat(receptionist): paiyipai H5 home, cards, itinerary, about"`

---

### Task 8: 机位表与回归图（B 内容任务）

**Files:**
- Modify: `receptionist/knowledge/spots.json`（目标 ≥ 25 条）
- Create: `tests/fixtures/images/`（12 张）+ `tests/regression_see.py`

机位来源：`grep -n "出片\|机位\|拍" receptionist/knowledge/handbook/*.md`，逐条写成 `{place, angle, time, note, source_page}`，`place` 必须和 `attractions.json` 的 `name` 完全一致。

回归图清单（免费可商用或自拍）：黄鹤楼、江汉关、长江大桥、曾侯乙编钟、越王勾践剑、热干面、豆皮、面窝、一张中文菜单、智民里或任意汉口老里份、一只猫、一张严重模糊图。

```python
# tests/regression_see.py  （手动跑：PYTHONIOENCODING=utf-8 uv run --extra receptionist python tests/regression_see.py）
import asyncio, pathlib, sys
from receptionist import recognize, vision
EXPECT = {"huanghelou": "黄鹤楼公园", "jianghanguan": "江汉关博物馆", "daqiao": "武汉长江大桥", "bianzhong": "编钟", "goujianjian": "勾践剑",
          "reganmian": "热干面", "doupi": "豆皮", "mianwo": "面窝", "menu": "菜单", "lifen": None, "cat": None, "blur": None}
async def main():
    ok = 0
    for stem, exp in EXPECT.items():
        p = next(pathlib.Path("tests/fixtures/images").glob(stem + ".*"), None)
        if not p: print("MISSING", stem); continue
        card = recognize.build_card(await vision.see(p.read_bytes()))
        got = card.get("name") if card["kind"] == "card" else None
        hit = (exp is None and card["kind"] != "card") or (exp and got and exp in got)
        ok += hit; print("OK " if hit else "BAD", stem, card["kind"], got)
    print(f"{ok}/{len(EXPECT)}"); sys.exit(0 if ok >= 11 else 1)
asyncio.run(main())
```
验收：`≥ 11/12`。

- [ ] **提交**（先问用户）`git commit -m "chore(receptionist): photo spots table and vision regression set"`

---

### Task 9: README 与演示脚本更新

**Files:**
- Modify: `receptionist/README.md`（产品名、两个主动作、接口、分工）
- Modify: `docs/account/2026-11-17-SAIG演示视频脚本.md`（按新主线重写分镜：一句需求出行程单 → 按行程拍一拍 → 拍海报引出社区与赛事 → 拍猫说不认识 → 盖章与文案收尾）

- [ ] **提交**（先问用户）`git commit -m "docs(receptionist): paiyipai readme and demo script"`

---

## 分工建议
- A（后端，本会话先做基础版）：Task 1 → 2 → 3 → 4 → 5 → 6。
- B（前端与内容）：Task 7（按契约先用假数据开发）、Task 8（机位表、回归图、社区海报），最后 Task 9 一起过。
- 合流点：Task 6 完成后 B 把前端接真接口跑回归图。

## 自检
- 覆盖：拍一拍五类（T1/T2/T6）、机位（T2/T8）、文案（T6）、盖章（T2/T7）、行程单日期/天气/闭馆/账/因为/分歧/点名（T3/T4/T5）、关于我（T6/T7）、出处（card.source_pages、手册页码在 spots）、四项评分项（设计稿表格）。
- 类型一致：`VisionResult` 字段、`build_card` 返回键、`plan_trip(exclude=...)`、`itinerary.build` 签名在各任务一致。
