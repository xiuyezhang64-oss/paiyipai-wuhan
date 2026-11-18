"""拍一拍：图片 → 视觉模型 → 结构化候选。模型只负责"看到了什么"，事实由 recognize.py 从知识库取。"""
from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import dataclass, field

from openai import AsyncOpenAI

DEFAULT_VISION_MODEL = "qwen/qwen3-vl-235b-a22b-instruct"  # 实测比 30b 版更准更快（省博/江汉关），30b 会把省博认成武汉博物馆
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


_shared: tuple[tuple, AsyncOpenAI] | None = None


def _client() -> AsyncOpenAI:
    global _shared
    base = os.environ.get("RECEPTIONIST_BASE_URL") or "https://openrouter.ai/api/v1"
    key = os.environ.get("RECEPTIONIST_API_KEY") or os.environ.get("OPENROUTER_API_KEY") or ""
    if not key:
        raise RuntimeError("缺少 RECEPTIONIST_API_KEY / OPENROUTER_API_KEY")
    sig = (base, key)
    if _shared is None or _shared[0] != sig:
        _shared = (sig, AsyncOpenAI(base_url=base, api_key=key, timeout=45.0, max_retries=1))
    return _shared[1]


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
