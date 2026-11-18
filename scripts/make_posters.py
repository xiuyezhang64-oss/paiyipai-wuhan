"""用 AI 底图 + PIL 文字合成海报（不调模型）。

  PYTHONIOENCODING=utf-8 uv run python scripts/make_posters.py
底图在 receptionist/static/gen/（896x1200，蓝调时刻，上三分之一是干净天空）：
  kv_wuhan.png 黄鹤楼+长江大桥 / bg_zhiminli.png 智民里 / bg_jianghanguan.png 江汉关 / bg_dawn_bridge.png 清晨大桥
输出 poster_*.png，并在 tests/fixtures/images/ 下存识别回归用缩图。文字只用 knowledge/about.json 里的官方事实。
"""
import json
import pathlib

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[1]
GEN = ROOT / "receptionist" / "static" / "gen"
ABOUT = json.loads((ROOT / "receptionist" / "knowledge" / "about.json").read_text(encoding="utf-8"))
FONT_B = "C:/Windows/Fonts/msyhbd.ttc"
FONT_R = "C:/Windows/Fonts/msyh.ttc"
WHITE = (255, 255, 255)
GOLD = (255, 200, 96)
INDIGO = (12, 20, 48)


def font(path, size):
    return ImageFont.truetype(path, size)


def tw(d, s, f):
    b = d.textbbox((0, 0), s, font=f)
    return b[2] - b[0]


def center(d, y, s, f, fill, W, shadow=True):
    x = (W - tw(d, s, f)) // 2
    if shadow:
        d.text((x + 2, y + 3), s, font=f, fill=(0, 0, 0, 150))
    d.text((x, y), s, font=f, fill=fill)
    return y + d.textbbox((0, 0), s, font=f)[3] + 8


def gradient(im, top, bottom, a0, a1, color=INDIGO):
    """在 [top, bottom) 上叠一层纵向渐变暗角，让文字在任何底图上都清楚。"""
    W = im.size[0]
    ov = Image.new("RGBA", (W, bottom - top), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for i in range(bottom - top):
        a = int(a0 + (a1 - a0) * i / max(1, bottom - top - 1))
        od.line((0, i, W, i), fill=(*color, a))
    region = im.crop((0, top, W, bottom)).convert("RGBA")
    im.paste(Image.alpha_composite(region, ov).convert("RGB"), (0, top))


def badge(im, x, y, size=84):
    """角落小徽标：圆形汉小豚头像 + 细金边。吉祥物不进画面主体。"""
    av = Image.open(ROOT / "receptionist" / "static" / "avatar.png").convert("RGBA")
    side = min(av.size)
    av = av.crop(((av.width - side) // 2, (av.height - side) // 2, (av.width + side) // 2, (av.height + side) // 2)).resize((size, size))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size, size), fill=255)
    bg = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    bg.paste(av, (0, 0), av)
    im.paste(bg.convert("RGB"), (x, y), mask)
    ImageDraw.Draw(im).ellipse((x - 2, y - 2, x + size + 2, y + size + 2), outline=GOLD, width=3)


def compose(bg, title, subtitle, chips, bottom_big, bottom_small, out, fixture=True):
    im = Image.open(GEN / bg).convert("RGB")
    W, H = im.size
    gradient(im, 0, 380, 150, 0)
    gradient(im, H - 300, H, 0, 235)
    d = ImageDraw.Draw(im, "RGBA")
    y = 64
    y = center(d, y, title, font(FONT_B, 76 if len(title) <= 9 else 54), WHITE, W)
    y = center(d, y + 2, subtitle, font(FONT_R, 28), (235, 238, 250), W)
    if chips:
        y += 14
        f = font(FONT_B, 25)
        ws = [tw(d, c, f) + 40 for c in chips]
        gap = 14
        x = (W - (sum(ws) + gap * (len(chips) - 1))) // 2
        for c, w in zip(chips, ws):
            h = d.textbbox((0, 0), c, font=f)[3] + 20
            d.rounded_rectangle((x, y, x + w, y + h), radius=h // 2, outline=GOLD, width=2, fill=(12, 20, 48, 150))
            d.text((x + 20, y + 7), c, font=f, fill=GOLD)
            x += w + gap
    yb = H - 150
    yb = center(d, yb, bottom_big, font(FONT_B, 42), WHITE, W)
    center(d, yb, bottom_small, font(FONT_R, 22), GOLD, W)
    badge(im, (W - 72) // 2, H - 240, size=72)  # 底部文字正上方居中，不和长标题打架
    d = ImageDraw.Draw(im, "RGBA")
    d.text((W - 190, H - 36), "AI 生成示意图", font=font(FONT_R, 18), fill=(255, 255, 255, 150))
    im.save(GEN / out, quality=92)
    if fixture:
        im.resize((448, 600)).save(ROOT / "tests" / "fixtures" / "images" / (pathlib.Path(out).stem + ".jpg"), quality=85)
    print("saved", out, im.size)


def main():
    c, s, g = ABOUT["community"], ABOUT["spu"], ABOUT["saig"]
    compose("bg_zhiminli.png", c["title"], "江岸智民里 · 光谷创新天地 · " + c["area"],
            ["订单驱动", "一人公司 OPC", "BIWEN 智能体"], g["slogan"], s["title"] + "   " + s["formula"], "poster_community.png")
    compose("bg_jianghanguan.png", "SAIG 数命 SPU 国际 AI 大赛", "S01 · 奖金池 100 万美元 · 线下 48 小时赛 12-18 智民里",
            ["线上预选", "48 小时赛", "3 个月市场验证"], g["slogan"], "报名截止 2026-11-20 · 11-23 公布入围 · " + g["url"], "poster_saig.png")
    compose("kv_wuhan.png", "拍一拍武汉", "到武汉不用做攻略 · 举手机拍一拍，我就接待你",
            [], "汉小豚 · 武汉数命 SPU 城市 AI 接待员", "#SAIG   让 AI 属于每一个人", "poster_cover.png", fixture=False)
    compose("bg_dawn_bridge.png", "让 AI 属于每一个人", "我是汉小豚，在武汉等你",
            [], "拍一拍武汉", "SAIG 数命 SPU 国际 AI 大赛 · S01   #SAIG", "poster_ending.png", fixture=False)


if __name__ == "__main__":
    main()
