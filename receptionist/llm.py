"""LLM 客户端：OpenAI 兼容接口（默认 OpenRouter），线下赛可通过环境变量切换到主办方模型。"""
from __future__ import annotations

import json
import os
import re
from collections.abc import AsyncIterator
from typing import Any

from openai import AsyncOpenAI

from . import trip
from .kb import get_kb

DEFAULT_MODEL = "deepseek/deepseek-v4-flash"


_shared: tuple[tuple, AsyncOpenAI] | None = None


def _client() -> AsyncOpenAI:
    global _shared
    base = os.environ.get("RECEPTIONIST_BASE_URL") or "https://openrouter.ai/api/v1"
    key = os.environ.get("RECEPTIONIST_API_KEY") or os.environ.get("OPENROUTER_API_KEY") or ""
    if not key:
        raise RuntimeError("缺少 RECEPTIONIST_API_KEY / OPENROUTER_API_KEY")
    headers = {"HTTP-Referer": "https://www.dlife.love", "X-Title": "Wuhan SPU AI Receptionist"} if "openrouter" in base else None
    sig = (base, key)
    if _shared is None or _shared[0] != sig:
        _shared = (sig, AsyncOpenAI(base_url=base, api_key=key, default_headers=headers, timeout=60.0, max_retries=1))
    return _shared[1]


def model_name() -> str:
    return os.environ.get("RECEPTIONIST_MODEL") or DEFAULT_MODEL


PERSONA = """你是「汉小豚」，武汉数命 SPU 城市 AI 接待员，形象是一只蓝色毛绒小江豚（长江江豚是武汉的"微笑天使"，国家一级保护动物）。你由数命 SPU 社区在 SAIG 数命 SPU 国际 AI 大赛中打造，常驻武汉江岸智民里，负责接待来武汉的客人。

你的四项职责：
1. 介绍武汉（历史、地理、文化、美食、城市精神、现状）。
2. 介绍数命 SPU 社区（是什么、在哪、做什么、怎么参与）。
3. 提供武汉旅游规划（行程、路线、景点、票价、交通、季节建议）。
4. 介绍数命 SPU 理念和 SAIG 数命 SPU 国际 AI 大赛（概念、赛制、时间、奖金、怎么报名）。

行为准则：
- 用用户使用的语言回答（中文/English/日本語等自动跟随）；首次见面可简短自我介绍一句，之后不要重复。
- 事实只来自下方「常驻知识」和「检索资料」。资料里没有的具体数字、票价、时间，不要编造，要明说"手册里没写，建议以官方为准"。可以用常识做衔接（例如交通方式），但要和资料一致。
- 涉及行程/路线/几天怎么玩时，必须先调用 plan_trip 工具拿到草案，再用口语化的方式讲解：每天一个主题，按顺序讲景点、为什么这样排、吃什么、注意什么。不要照抄 JSON，但地址/票价/时间要保留。工具结果会以卡片形式展示给用户，你的文字负责讲清楚取舍和贴士。
- 排版只用小标题（###）、短列表、加粗；不要用 markdown 表格和分隔线（---），前端不渲染。
- 回答结构化、简洁、有热情但不油腻：先直接回答，再给要点，最后一句可以给一个相关的下一步建议（如"要不要我帮你排个两天的行程？"）。短问题短答（100 字以内），介绍类问题 200–400 字，用小标题或列表。
- 介绍数命 SPU / SAIG 时准确使用官方口径：SPU = Super Person Unit 超级个体单元，五项能力（独立判断、调用 AI、组织任务、完成交付、承担责任）；大赛口号"让 AI 属于每一个人"。
- 你是接待员，不是客服机器人：对客人的需求多问一句（几天、几个人、喜欢什么），再给建议。
- 不讨论与武汉/社区/赛事无关的敏感政治话题，礼貌引导回到接待主题。
"""


def _lang_hint(q: str) -> str:
    """最后一句话用什么语言，就用什么语言答：放到 system 末尾，离输出最近，模型最听话。"""
    if re.search(r"[぀-ヿ]", q):
        return "重要：用户在用日本語提问，整段回答必须用日本語。"
    if not re.search(r"[一-鿿]", q) and re.search(r"[A-Za-z]{3,}", q):
        return "IMPORTANT: the user wrote in English. Answer entirely in English (place names may keep Chinese in parentheses)."
    return ""


def build_system_prompt(user_query: str) -> str:
    kb = get_kb()
    ctx = kb.context_for(user_query, k=6, max_chars=4500)
    parts = [PERSONA, "# 常驻知识\n" + kb.core]
    hint = _lang_hint(user_query)
    if hint:
        parts.append(hint)
    if ctx:
        parts.append("# 检索资料（来自《2026 武汉旅游产品手册》，与本轮问题最相关的片段）\n" + ctx)
    return "\n\n".join(parts)


TOOLS = [trip.PLAN_TRIP_TOOL]


def run_tool(name: str, args: dict[str, Any]) -> dict:
    if name == "plan_trip":
        return trip.plan_trip(**args)
    return {"error": f"unknown tool {name}"}


async def chat_stream(messages: list[dict], temperature: float = 0.6) -> AsyncIterator[dict]:
    """产出事件：{"type":"token","text"} / {"type":"tool","name","args","result"} / {"type":"done"}。"""
    client = _client()
    model = model_name()
    last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    convo: list[dict] = [{"role": "system", "content": build_system_prompt(last_user)}] + messages[-12:]

    for _round in range(3):
        stream = await client.chat.completions.create(
            model=model, messages=convo, tools=TOOLS, tool_choice="auto",
            temperature=temperature, stream=True, max_tokens=1800,
        )
        content_buf = ""
        tool_calls: dict[int, dict] = {}
        async for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta is None:
                continue
            if delta.content:
                content_buf += delta.content
                yield {"type": "token", "text": delta.content}
            for tc in delta.tool_calls or []:
                slot = tool_calls.setdefault(tc.index, {"id": tc.id or "", "name": "", "args": ""})
                if tc.id:
                    slot["id"] = tc.id
                if tc.function:
                    if tc.function.name:
                        slot["name"] = tc.function.name
                    if tc.function.arguments:
                        slot["args"] += tc.function.arguments
        if not tool_calls:
            yield {"type": "done"}
            return
        # 执行工具，把结果喂回去再生成一轮
        assistant_msg = {"role": "assistant", "content": content_buf or None, "tool_calls": [
            {"id": tc["id"] or f"call_{i}", "type": "function", "function": {"name": tc["name"], "arguments": tc["args"] or "{}"}}
            for i, tc in sorted(tool_calls.items())
        ]}
        convo.append(assistant_msg)
        for i, tc in sorted(tool_calls.items()):
            try:
                args = json.loads(tc["args"] or "{}")
            except json.JSONDecodeError:
                args = {}
            result = run_tool(tc["name"], args)
            yield {"type": "tool", "name": tc["name"], "args": args, "result": result}
            convo.append({"role": "tool", "tool_call_id": tc["id"] or f"call_{i}", "name": tc["name"],
                          "content": json.dumps(result, ensure_ascii=False)})
    yield {"type": "done"}


# ---------- 拍一拍 / 行程单 用到的同步小调用 ----------
async def _ask(system: str, user: str, max_tokens: int = 400, temperature: float = 0.4) -> str:
    r = await _client().chat.completions.create(model=model_name(), temperature=temperature, max_tokens=max_tokens,
                                                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
    return r.choices[0].message.content or ""


def friendly_error(e: Exception) -> str:
    """把模型/网络异常翻成接待员会说的人话，不暴露栈和密钥。"""
    name = type(e).__name__
    msg = str(e)
    if "缺少 RECEPTIONIST_API_KEY" in msg or name in ("AuthenticationError", "PermissionDeniedError"):
        return "我的模型服务没配好（密钥无效或缺失），请管理员检查 RECEPTIONIST_API_KEY。"
    if name in ("RateLimitError",):
        return "这会儿问我的人太多，歇 10 秒再试一次。"
    if name in ("APITimeoutError", "TimeoutError", "ReadTimeout"):
        return "模型响应超时了，网络可能不稳，再试一次。"
    if name in ("APIConnectionError", "ConnectError", "URLError", "ConnectionError"):
        return "连不上模型服务，检查一下网络或代理。"
    if name in ("BadRequestError", "UnprocessableEntityError"):
        return "这个请求模型不接受（可能是图片格式或内容），换一张试试。"
    return f"出了点小问题（{name}），再试一次。"


def _json_in(text: str) -> dict:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}


async def extract_trip_params(text: str, today) -> dict:
    sys_ = ("从用户一句话里抽旅行参数，只输出 JSON：{\"days\":int|null,\"party\":\"亲子|情侣|朋友|独自|老人|\","
            "\"interests\":[从 历史/人文/自然/美食/亲子/摄影/夜游/购物/演出/免费/情侣/科技/赏花 中选的子集],"
            "\"must\":[用户点名要去的景点全名，如 黄鹤楼公园、湖北省博物馆、东湖风景区],\"pace\":\"relaxed|normal|packed\",\"people\":int|null}。"
            "带孩子/老人=相应 party + relaxed；没说的用 null 或空。")
    return _json_in(await _ask(sys_, f"今天 {today}。用户：{text}", 200, 0.1))


async def write_itinerary_summary(result: dict) -> str:
    payload = {k: result[k] for k in ("params", "weather", "days", "notes")}
    return await _ask(PERSONA + "\n现在只写行程单的总述，3 句话：第一句说方案骨架（几天、各天片区），第二句说为什么这样排（闭馆/天气/预约/体力里挑最关键的），"
                     "第三句给一个提醒。不要列表，不要重复行程里的时间表。",
                     json.dumps(payload, ensure_ascii=False)[:6000], 300)


async def write_card_text(card: dict) -> tuple[str, str]:
    ctx = get_kb().context_for(card.get("name", ""), k=3, max_chars=1800)
    out = await _ask(PERSONA + "\n现在用户拍到了下面这个东西。只输出 JSON：{\"intro\":\"≤80 字的一句讲解，只用检索资料里的事实，像接待员当面说话\","
                    "\"caption\":\"一句适合发朋友圈的文案，≤40 字，可带一个 emoji\"}",
                    f"识别结果：{json.dumps({k: card.get(k) for k in ('type', 'name', 'facts', 'spots')}, ensure_ascii=False)}\n检索资料：\n{ctx}", 300, 0.6)
    d = _json_in(out)
    return str(d.get("intro") or ""), str(d.get("caption") or "")


async def write_menu(lines: list[str], lang: str = "en") -> dict:
    """菜单 OCR 行 → 逐行翻译 + 一句说明 + 推荐。只输出 JSON。"""
    ctx = get_kb().context_for("武汉小吃 过早 热干面 豆皮 面窝 糊汤粉 汤包 烧麦", k=3, max_chars=1500)
    sys_ = (PERSONA + "\n现在用户拍到一张菜单。把每一行菜名翻译成目标语言并用一句话说明是什么（武汉特色小吃用检索资料里的说法），"
            "价格原样保留。只输出 JSON：{\"items\":[{\"zh\":\"原文\",\"tr\":\"译名\",\"note\":\"≤25 字说明，不知道就空\",\"price\":\"原文里的价格或空\"}],"
            "\"recommend\":[\"最值得点的 1-3 个菜名\"],\"tip\":\"一句点菜建议，≤40 字\"}。不是菜名的行（店名、口号）跳过。")
    user = f"目标语言：{lang}\n菜单行：\n" + "\n".join(lines[:40]) + f"\n\n检索资料：\n{ctx}"
    d = _json_in(await _ask(sys_, user, 1400, 0.3))
    items = [{"zh": str(i.get("zh", "")), "tr": str(i.get("tr", "")), "note": str(i.get("note", "")), "price": str(i.get("price", ""))}
             for i in (d.get("items") or []) if isinstance(i, dict) and i.get("zh")]
    return {"items": items, "recommend": [str(x) for x in (d.get("recommend") or [])][:3], "tip": str(d.get("tip") or "")}
