# 拍一拍武汉 · 汉小豚

SAIG S01 线上赛作品：武汉数命 SPU 城市 AI 接待员。一句话：**举手机拍一拍，江豚就接待你；说一句想法，就给你一张确定的行程单。**

## 界面（2026-11-19 改版）

单文件前端 `receptionist/static/index.html`，四个栏目用底部导航和 hash 切换：`#home` 首页（全屏主视觉、功能介绍、集章、主办方）、`#snap` 拍一拍（含「没有照片？试试这些」示例图，评委不在现场也能点）、`#trip` 行程、`#chat` 问问。右上角「夜景 / 明亮」切换主题并记在 localStorage。旧版聊天式页面保留为 `/static/index_classic.html`；选型用的两个原型在 `/static/proto/`。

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

## 公网体验地址

```powershell
.\scripts\start_public.ps1
```

起本地服务（只监听 127.0.0.1:8765）和一条 Cloudflare 临时隧道，打印 `https://xxx.trycloudflare.com`。窗口开着地址就有效，Ctrl+C 停止；每次重启地址会变，电脑要保持开机联网。需要 cloudflared（官方发布页下载，放到 `%USERPROFILE%	ools\cloudflared\` 或 PATH）。本机有 VPN 虚拟网卡时 QUIC 不通，脚本已固定用 `--protocol http2`。脚本会设 `TRUSTED_IP_HEADER=cf-connecting-ip`，限流按访客真实 IP 计。

## 接口

- `POST /api/see`（multipart `image`，可选 `hint`）→ 识别卡 / 反问 / 不认识
- `POST /api/itinerary`（`{"text": "...", "today": "2026-11-17"}`）→ 行程单；每站带 `nav`（高德导航链接）、`transit_next`（真实距离估算）、`time_account.route_km`
- 识别卡上「保存打卡海报」：前端 canvas 把照片 + 讲解 + 文案 + 盖章合成一张图，不调模型
- `GET /api/itinerary/{id}.ics` → 行程单的日历文件（每站一个日程，带地址、导航、提醒；要预约的站前一晚 20:00 提醒）。行程单返回里有 `ics`、`todo`（出发前要办的预约）、每站 `booking`
- `POST /api/sticker`（`{"name": "黄鹤楼公园", "kind": "landmark"}`）→ Q 版打卡贴纸。只给手册里有的名字做，同名全站只生成一次并落盘缓存，每天新生成上限 `STICKER_DAILY_CAP`（默认 15）
- 限流：调模型的接口单 IP 每分钟 10 次、每天 120 次，全站每天 2000 次；超了返回 429 和一句人话。可用 `RATE_LLM_PER_MIN` / `RATE_LLM_PER_DAY` / `RATE_GLOBAL_PER_DAY` 调，`RATE_DISABLED=1` 关闭
- 上公网时来源 IP：请求头可伪造，所以默认只认直连地址。用 cloudflared 隧道时设 `TRUSTED_IP_HEADER=cf-connecting-ip`，服务只在请求来自本机隧道进程时读这个头；不设则隧道后所有人共用一个 IP 的额度。聊天单条 2000 字、最多 30 条，图片 5MB，hint 100 字。
- `GET /api/nearby?lng=&lat=&cat=吃的|咖啡奶茶|便利店|厕所|药店&kw=臭豆腐` → 某站附近 600 米的店（高德周边搜索，按距离排；没配 AMAP_KEY 时返回空 + reason）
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

## 高德 key（景点坐标 / 周边商户 / 导航）

1. 打开 https://lbs.amap.com ，注册并登录，先完成**个人开发者实名认证**（身份证，几分钟到几小时）。
2. 控制台 → 应用管理 → 我的应用 → 创建新应用（名称随意，类型选"出行"或"生活服务"）。
3. 该应用右侧「添加 Key」→ 服务平台务必选 **Web服务**（不是 Web端(JS API)，那个不能调 REST 接口）→ 提交，复制 Key。
4. Key 写进 `local.env`：`AMAP_KEY=xxx`（不进 git）。
5. 跑一次 `PYTHONIOENCODING=utf-8 uv run python scripts/geocode_attractions.py`，给 203 个景点补经纬度（约 1 分钟，只跑一次，结果进 attractions.json）。

个人开发者有免费日配额，我们的用量：地理编码一次性 203 次，之后每张行程单几次周边搜索，远低于额度。

## 海报与主视觉（演示素材）

`receptionist/static/gen/` 下四张 AI 底图（蓝调时刻写实风，每张只调过一次 `gemini-3-pro-image-preview`，喂了手册实拍图作结构参考）：
`kv_wuhan.png` 黄鹤楼+长江大桥、`bg_zhiminli.png` 智民里、`bg_jianghanguan.png` 江汉关、`bg_dawn_bridge.png` 清晨大桥。
文字、徽标、"AI 生成示意图"标注全部由 `scripts/make_posters.py` 用 PIL 合成，输出 `poster_community.png`（拍一拍 → 社区卡）、`poster_saig.png`（→ SAIG 卡）、`poster_cover.png`（视频封面）、`poster_ending.png`（视频结尾）。改文案重跑脚本即可，不再花钱。生图入口是 `receptionist/imagegen.py`（`IMAGE_API_KEY`）。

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
- 街景类（步行街、美食街、历史街区）画面里没有路牌文字时，视觉模型两次识别可能给出不同的街，所以改为反问"是这里吗"；普通巷子说不认识。回归 `PYTHONPATH=. uv run python tests/regression_see.py` 当前 16/16。
- 预约入口不提供网址：手册只写了"官方公众号预约"，所以只复制搜索词并引导去微信搜，不编链接。
- 行程排序：一天内按坐标最近邻排，时间账超预算先砍非必游、最省时间的站，空出的时间补近处短站（`backfilled`）。
- 高德接口是国内直连，代码里已绕过 `HTTPS_PROXY`；但若本机开了 TUN/虚拟网卡模式的代理（DNS 解析到 198.18.x.x），要在代理里给 `restapi.amap.com` 加直连规则，否则周边搜索会报 URLError，界面会显示"周边搜索失败"而不是崩。
- 模型/网络异常统一翻成人话（密钥无效、超时、限流），拍一拍失败返回"没看成"卡，行程单抽参失败按默认排并在 notes 里说明。
