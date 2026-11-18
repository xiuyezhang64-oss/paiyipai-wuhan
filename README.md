# 拍一拍武汉 · 汉小豚

SAIG S01 线上赛作品：武汉数命 SPU 城市 AI 接待员。一句话：**举手机拍一拍，江豚就接待你；说一句想法，就给你一张确定的行程单。**

## 两个主动作

| 动作 | 用户做什么 | 它给什么 |
|---|---|---|
| 📷 拍一拍 | 拍景点 / 文物 / 一碗吃的 / 菜单 / 社区海报 | 识别卡：这是什么、一句讲解、票价开放时间、这里怎么拍（机位表）、朋友圈文案、自动盖章；认不出就反问，不硬猜 |
| 🗺️ 排行程 | 一句模糊需求："下周末两天带孩子，想去黄鹤楼" | 行程单：唯一方案、每站几点到几点、每站一句"因为"、时间账、费用账、天气、闭馆避开、超时砍站、一个决定性问题 |

四项评分项的覆盖：介绍武汉（拍到就讲 + 文字问）、旅游规划（行程单）、介绍社区（拍到社区海报 + 文字问 + 行程单可含智民里）、介绍 SPU 与 SAIG（「关于我」+ 拍到赛事海报 + 文字问）。文字对话保留，中英日自动跟随，语音播报用浏览器自带 TTS。

## 原则

- 事实只来自官方素材包：三份说明、《武汉概览》、211 页《2026 武汉旅游产品手册》（整理成 203 个景点、31 条线路、机位表）。识别卡带手册页码；手册没写的明说。
- 视觉模型只做"眼睛"（输出候选名和 OCR），匹配和事实走本地知识库；行程单由确定性代码排程和算账，大模型只抽参数、写讲解。
- 行程单敢定：只给一个方案；账超了就砍站，而不是假装来得及。

## 运行

```bash
uv sync
```

`local.env`（或环境变量）：

```
OPENROUTER_API_KEY=sk-or-...                      # 默认走 OpenRouter
# RECEPTIONIST_MODEL=deepseek/deepseek-v4-flash   # 对话/抽参/讲解模型
# RECEPTIONIST_VISION_MODEL=qwen/qwen3-vl-235b-a22b-instruct   # 视觉模型（30b 版会把省博认成武汉博物馆）
# RECEPTIONIST_BASE_URL / RECEPTIONIST_API_KEY    # 线下赛切主办方的 OpenAI 兼容接口
```

```bash
uv run uvicorn receptionist.app:app --port 8765
```

手机和电脑都打开 http://localhost:8765 。天气用 Open‑Meteo（免 key，15 天内预报，超出按月气候估计并标注）。

## 接口

- `POST /api/see`（multipart `image`，可选 `hint`）→ 识别卡 / 反问 / 不认识
- `POST /api/itinerary`（`{"text": "...", "today": "2026-11-17"}`）→ 行程单
- `GET /api/about` → SPU、SAIG、社区、怎么做出来的
- `POST /api/chat`（SSE）→ 对话；`GET /api/plan`、`/api/search`、`/api/health` 调试用

接口字段契约见 [实施计划](docs/superpowers/plans/2026-11-17-paiyipai-wuhan.md)。

## 目录

```
receptionist/
  app.py          FastAPI 入口与接口
  vision.py       图片 → 视觉模型 → 候选名/OCR
  recognize.py    候选名 → 知识库匹配 → 识别卡（别名表、文物归属馆、小吃说明、置信度反问）
  itinerary.py    行程单：日期/闭馆/天气/排程/时间账/费用账/因为/砍站/决定性问题
  dates.py        中文相对日期（明天、下周末、国庆、12 月中旬、11月25日到27日）
  weather.py      Open‑Meteo + 月气候兜底
  trip.py         排程核心（按汉口/武昌/汉阳/郊区分片，季节与招牌景点加权）
  llm.py          人设、知识注入、对话流式与工具调用、抽参/总述/讲解
  kb.py           知识库与检索
  knowledge/      core.md（常驻知识）、handbook/（手册分块）、attractions.json、routes.json、spots.json（机位）、about.json
  static/         index.html 单文件 H5 + 官方小海豚头像
tests/            单元测试 + regression_see.py（真模型回归）+ fixtures/images
```

## 测试

```bash
uv run pytest tests/ -q --ignore=tests/test_asr.py
PYTHONIOENCODING=utf-8 uv run python tests/regression_see.py   # 真模型，需要 key
```

## 分工（见实施计划 Task 7 / 8）

- 后端与接口：已完成基础版。
- 前端打磨、机位表补全（目前 8 条，目标 25+）、回归图补齐（目前 6 张，目标 14 张）、社区海报设计：待队友。

## 四项评分项自测（2026-11-18，真模型）

`tests/selftest_four.py` 每项 5 问按关键词判定，20/20 通过（模型 deepseek-v4-flash + qwen3-vl-235b）：

| 评分项 | 测法 | 示例 | 结果 |
|---|---|---|---|
| 介绍武汉 | 3 问文字 + 拍黄鹤楼、拍江汉关 | "武汉的过早文化是什么？" → 热干面、豆皮… | 5/5 |
| 介绍数命 SPU 社区 | 4 问中文 + 1 问英文 | "BIWEN 是什么？" → 组织交付智能体 | 5/5 |
| 旅游规划 | 3 条行程单（下周末带娃 / 明天一天 / 12 月中旬情侣三天）+ 2 问票价闭馆 | 行程单含必去景点、避开周一闭馆 | 5/5 |
| 介绍 SPU 与 SAIG | 4 问 + 关于我接口 | "线下赛怎么评分？" → 现场 40% + 市场 60% | 5/5 |

单问响应 4–8 秒，行程单 14–27 秒（含天气与总述生成）。复跑：

```bash
PYTHONIOENCODING=utf-8 uv run python tests/selftest_four.py http://localhost:8765
```

## 已知边界

- 不在武汉，演示用手册图模拟拍摄；拍一拍对手册没覆盖的店面只能按街区介绍。
- 《武汉概览》统计口径为 2020 年；交通时长和餐饮费用是粗估并在界面标明。
- 视觉识别偶有认错，低置信会反问；演示前跑一遍回归脚本。
