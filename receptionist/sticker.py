"""Q 版打卡贴纸：汉小豚 + 你打卡的地方。按名字落盘缓存，同一个地方全站只生成一次；每天新生成有总量上限。"""
from __future__ import annotations

import asyncio
import hashlib
import os
import time
from pathlib import Path

from . import imagegen

DIR = Path(__file__).parent / "static" / "gen" / "stickers"
AVATAR = Path(__file__).parent / "static" / "avatar.png"
_lock = asyncio.Lock()
_made_today: dict[str, int] = {}

PROMPT = (
    "Design ONE die-cut sticker. Subject: the blue plush Yangtze finless porpoise mascot from the reference image (keep its look: round blue body, "
    "white belly, friendly smile), drawn in a polished chibi style, happily posing next to a small chibi-style rendition of {subject} in Wuhan, China. "
    "{hint}Clean bold outlines, soft shading, limited palette of blue, warm gold and cream, a thick white sticker border around the whole design, "
    "plain flat light-grey background, centered, square 1:1. Charming but tidy, suitable for adults to share in chat. "
    "No text, no letters, no watermark."
)
HINTS = {
    "landmark": "The landmark must be recognisable by its real architecture. ",
    "relic": "The artefact is a museum treasure; render it accurately and respectfully, on a small display stand. ",
    "food": "It is a famous Wuhan street food; show it in a bowl or on a plate looking appetising, the mascot holding chopsticks. ",
    "poster": "Show a tidy old brick lane neighbourhood behind the mascot. ",
}


def key_for(name: str) -> str:
    return hashlib.sha1(name.strip().encode("utf-8")).hexdigest()[:16]


def path_for(name: str) -> Path:
    return DIR / f"{key_for(name)}.png"


def url_for(name: str) -> str:
    return f"/static/gen/stickers/{key_for(name)}.png"


def daily_cap() -> int:
    try:
        return int(os.environ.get("STICKER_DAILY_CAP", 15))
    except ValueError:
        return 15


async def get_or_make(name: str, kind: str = "landmark") -> dict:
    """返回 {url, cached} 或 {error}。生图是阻塞的 urllib 调用，放到线程里跑。"""
    name = name.strip()[:30]
    if not name:
        return {"error": "没有可做贴纸的名字。"}
    p = path_for(name)
    if p.exists():
        return {"url": url_for(name), "cached": True}
    if not os.environ.get("IMAGE_API_KEY"):
        return {"error": "贴纸功能没开（缺 IMAGE_API_KEY）。"}
    async with _lock:  # 串行生成：避免同一名字被并发请求重复花钱
        if p.exists():
            return {"url": url_for(name), "cached": True}
        today = time.strftime("%Y-%m-%d")
        if _made_today.get(today, 0) >= daily_cap():
            return {"error": "今天的新贴纸名额用完了，已经做过的地方还能直接领，明天再来做新的。"}
        prompt = PROMPT.format(subject=name, hint=HINTS.get(kind, ""))
        count = _made_today.get(today, 0) + 1   # 调用前就计数：上游可能已扣费但本地失败，失败不退还名额
        _made_today.clear()                     # 只留今天的计数
        _made_today[today] = count
        try:
            img = await asyncio.to_thread(imagegen.generate, prompt, AVATAR.read_bytes(), os.environ.get("STICKER_MODEL") or None)
        except Exception as e:  # noqa: BLE001
            return {"error": f"贴纸没画出来（{type(e).__name__}），过会儿再试。"}
        DIR.mkdir(parents=True, exist_ok=True)
        p.write_bytes(img)
        return {"url": url_for(name), "cached": False}
