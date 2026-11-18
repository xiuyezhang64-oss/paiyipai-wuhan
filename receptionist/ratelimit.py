"""上公网前的保护：按 IP 的每分钟/每天限流 + 全站每日总量上限。纯内存，单进程够用。

环境变量（都可不设）：
  RATE_LLM_PER_MIN=10      单 IP 每分钟调模型的接口次数（拍一拍 / 行程单 / 聊天）
  RATE_LLM_PER_DAY=120     单 IP 每天
  RATE_GLOBAL_PER_DAY=2000 全站每天调模型总次数（花费上限的兜底）
  RATE_NEARBY_PER_MIN=30   单 IP 每分钟查附近
  RATE_DISABLED=1          关闭限流（本地调试）
  TRUSTED_IP_HEADER=cf-connecting-ip   隧道写入真实来源 IP 的那个请求头（cloudflared 用这个）。
                           只有请求来自本机（隧道进程）时才读它；不设就只用直连地址——
                           那样隧道后面所有人共用一个 IP 的额度，安全但偏紧。别的头一律不信（可伪造）。
"""
from __future__ import annotations

import os
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


class Limiter:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.minute: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self.day: dict[tuple[str, str, str], int] = {}
        self._today = ""
        self._calls = 0

    def _sweep(self, now: float, today: str) -> None:
        """日期变了清掉昨天的计数；每 500 次调用清一遍已过期的分钟窗口。表的大小只跟"最近一分钟/今天的真实来源数"有关。"""
        if today != self._today:
            self.day = {k: v for k, v in self.day.items() if k[2] == today}
            self._today = today
        self._calls += 1
        if self._calls % 500 == 0 or len(self.minute) > 5000:
            for k in [k for k, q in self.minute.items() if not q or now - q[-1] >= 60]:
                del self.minute[k]

    def check(self, bucket: str, ip: str, per_min: int, per_day: int, global_day: int, now: float | None = None) -> str | None:
        """通过返回 None 并计数；超限返回给用户看的一句话（不计数）。"""
        now = time.time() if now is None else now
        today = time.strftime("%Y-%m-%d", time.localtime(now))
        self._sweep(now, today)
        q = self.minute.get((bucket, ip))          # 只读：被拒的请求不在表里留新条目
        if q:
            while q and now - q[0] >= 60:
                q.popleft()
        if per_min and q and len(q) >= per_min:
            return "你问得有点快，汉小豚喘口气，过一分钟再试。"
        if per_day and self.day.get((bucket, ip, today), 0) >= per_day:
            return "今天你已经用了很多次啦，明天再来找汉小豚。"
        if global_day and self.day.get((bucket, "*", today), 0) >= global_day:
            return "今天来的客人太多，汉小豚今天的接待名额用完了，明天再来。"
        self.minute[(bucket, ip)].append(now)
        self.day[(bucket, ip, today)] = self.day.get((bucket, ip, today), 0) + 1
        self.day[(bucket, "*", today)] = self.day.get((bucket, "*", today), 0) + 1
        return None


LIMITER = Limiter()


def client_ip(request: Request) -> str:
    """来源 IP。请求头可以随便伪造，所以只在"直连对端是本机（=隧道进程）且配置了 TRUSTED_IP_HEADER"时才读那一个头。"""
    peer = request.client.host if request.client else "unknown"
    header = os.environ.get("TRUSTED_IP_HEADER", "").strip().lower()
    if header and peer in ("127.0.0.1", "::1", "localhost"):
        v = request.headers.get(header, "").strip()
        if v and len(v) <= 45:
            return v
    return peer


def limit(bucket: str):
    """FastAPI 依赖：@app.post(..., dependencies=[Depends(limit("llm"))])"""
    async def dep(request: Request) -> None:
        if os.environ.get("RATE_DISABLED") == "1":
            return
        if bucket == "nearby":
            per_min, per_day, global_day = _env_int("RATE_NEARBY_PER_MIN", 30), 0, _env_int("RATE_NEARBY_GLOBAL_PER_DAY", 3000)
        elif bucket == "sticker":
            per_min, per_day, global_day = 3, _env_int("RATE_STICKER_PER_DAY", 6), _env_int("RATE_STICKER_GLOBAL_PER_DAY", 60)
        else:
            per_min, per_day, global_day = _env_int("RATE_LLM_PER_MIN", 10), _env_int("RATE_LLM_PER_DAY", 120), _env_int("RATE_GLOBAL_PER_DAY", 2000)
        msg = LIMITER.check(bucket, client_ip(request), per_min, per_day, global_day)
        if msg:
            raise HTTPException(429, msg)
    return dep
