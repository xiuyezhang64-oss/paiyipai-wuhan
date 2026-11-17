# 武汉数命 SPU 城市 AI 接待员「汉小豚」设计

日期：2026-11-17　赛事：SAIG S01 线上赛（四项功能各 25 分）

## 目标
一个可演示的网页版城市 AI 接待员，能：介绍武汉、介绍数命 SPU 社区、提供武汉旅游规划、介绍数命 SPU 与 SAIG 赛事。中/英/日跟随用户语言。所有事实来自官方素材包，不瞎编。

## 架构
- `receptionist/app.py`：FastAPI。`POST /api/chat`（SSE 流式）、`POST /api/tts`、静态页。
- `receptionist/kb.py`：知识库。官方三份说明 + 武汉概览精华常驻 system prompt；旅游手册按页分块，字符 bigram TF-IDF 检索 top-k 注入。
- `receptionist/trip.py`：`plan_trip` 工具。输入天数/兴趣/季节/出行人群，用人工整理的景点表（`knowledge/attractions.json`）产出按天行程 JSON，前端渲染卡片。
- `receptionist/llm.py`：OpenAI 兼容客户端，默认 OpenRouter，模型/base_url/key 走环境变量，线下赛可换主办方模型。
- `receptionist/static/index.html`：单文件前端，官方小海豚头像，四个功能入口卡片，流式输出，语音播报（Azure Speech）。

## 数据流
用户消息 → 判断是否需要检索（始终检索旅游手册 top-8）→ 拼 system prompt（人设 + 常驻知识 + 检索片段）→ LLM（带 plan_trip 工具）→ 若调用工具则执行并二次生成 → SSE 推给前端 → 可选 TTS。

## 错误处理
LLM 失败返回可读错误并提示重试；TTS 失败静默降级为纯文字；检索为空时不注入。

## 测试
`tests/test_receptionist.py`：检索命中（黄鹤楼→黄鹤楼页）、plan_trip 结构合法、四类问题的 system prompt 含对应知识。端到端用真实 key 手动跑四项功能各一问。
