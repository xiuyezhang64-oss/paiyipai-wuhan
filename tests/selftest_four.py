"""四项评分项自测（真模型，手动跑）：
PYTHONIOENCODING=utf-8 uv run python tests/selftest_four.py [http://localhost:8765]

每项 5 个问题，按关键词判对错，输出一张 Markdown 表，贴进 README。
"""
import json
import pathlib
import sys
import time
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8765"
IMG = pathlib.Path("tests/fixtures/images")

# (评分项, 方式, 输入, 必须命中的关键词列表（任一命中即可用 | 分隔）)
CASES = [
    ("介绍武汉", "chat", "用三句话介绍武汉", ["长江|汉水|三镇"]),
    ("介绍武汉", "chat", "武汉为什么叫江城？有几个区？", ["长江", "13|十三"]),
    ("介绍武汉", "chat", "武汉的过早文化是什么？", ["热干面"]),
    ("介绍武汉", "see", "huanghelou.jpg", ["黄鹤楼"]),
    ("介绍武汉", "see", "jianghanguan.jpg", ["江汉关"]),
    ("数命 SPU 社区", "chat", "数命 SPU 社区在哪里？多大？", ["智民里", "8000"]),
    ("数命 SPU 社区", "chat", "社区是怎么培养人的？", ["订单"]),
    ("数命 SPU 社区", "chat", "BIWEN 是什么？", ["智能体|调度|交付"]),
    ("数命 SPU 社区", "chat", "一人公司可以在社区得到什么支持？", ["OPC|一人公司", "订单|政策|孵化"]),
    ("数命 SPU 社区", "chat", "Where is the Shuming SPU community and what does it do?", ["Zhimin|Jiang'an|Jiangan", "order"]),
    ("旅游规划", "itinerary", "下周末两天带孩子，想去黄鹤楼", ["黄鹤楼公园"]),
    ("旅游规划", "itinerary", "明天一天，第一次来武汉", ["黄鹤楼公园|湖北省博物馆|汉口江滩"]),
    ("旅游规划", "itinerary", "12月中旬三天，情侣，想拍照", ["武昌区|江岸区"]),
    ("旅游规划", "chat", "黄鹤楼门票多少钱，几点开门？", ["70", "08:30|8:30"]),
    ("旅游规划", "chat", "湖北省博物馆周一开吗？", ["周一|闭馆|Monday"]),
    ("SPU 与 SAIG", "chat", "什么是 SPU？", ["Super Person Unit|超级个体"]),
    ("SPU 与 SAIG", "chat", "SPU 的五项能力是什么？", ["独立判断", "承担责任"]),
    ("SPU 与 SAIG", "chat", "SAIG 大赛奖金多少？什么时候线下赛？", ["100 万|100万|一百万", "12 月 18|12月18|12-18"]),
    ("SPU 与 SAIG", "chat", "线下赛怎么评分？", ["40|60"]),
    ("SPU 与 SAIG", "about", "", ["U = P^S", "让 AI 属于每一个人"]),
]


def post_json(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.read().decode()


def chat(q):
    raw = post_json("/api/chat", {"messages": [{"role": "user", "content": q}]})
    out = []
    for line in raw.split("\n\n"):
        if line.startswith("data:"):
            ev = json.loads(line[5:])
            if ev.get("type") == "token":
                out.append(ev["text"])
            elif ev.get("type") == "tool":
                out.append(json.dumps(ev.get("result", {}), ensure_ascii=False))
    return "".join(out)


def see(name):
    data = (IMG / name).read_bytes()
    boundary = "----x"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\nContent-Type: image/jpeg\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(BASE + "/api/see", data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return r.read().decode()


def main():
    rows, ok = [], 0
    for item, how, q, keys in CASES:
        t = time.time()
        try:
            if how == "chat":
                text = chat(q)
            elif how == "see":
                text = see(q)
            elif how == "itinerary":
                text = post_json("/api/itinerary", {"text": q})
            else:
                text = urllib.request.urlopen(BASE + "/api/about", timeout=30).read().decode()
            hit = all(any(k in text for k in alt.split("|")) for alt in keys)
        except Exception as e:  # noqa: BLE001
            text, hit = f"ERROR {e}", False
        ok += hit
        rows.append((item, how, q or "/api/about", "✅" if hit else "❌", f"{time.time() - t:.1f}s", "" if hit else text[:120].replace("\n", " ")))
        print(rows[-1][3], item, how, q[:30], rows[-1][4])
    print("\n| 评分项 | 方式 | 输入 | 结果 | 耗时 | 备注 |\n|---|---|---|---|---|---|")
    for r in rows:
        print("| " + " | ".join(r) + " |")
    print(f"\n{ok}/{len(CASES)}")
    sys.exit(0 if ok >= len(CASES) - 2 else 1)


main()
