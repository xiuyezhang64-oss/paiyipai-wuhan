"""拍一拍回归（真模型，手动跑）：PYTHONIOENCODING=utf-8 uv run python tests/regression_see.py

图放在 tests/fixtures/images/<stem>.jpg。EXPECT 值为 None 表示应当拒绝/反问（kind != card）。
"""
import asyncio
import pathlib
import sys

from receptionist import recognize, vision

EXPECT = {
    "huanghelou": "黄鹤楼公园", "jianghanguan": "江汉关博物馆", "daqiao": "武汉长江大桥", "shengbo": "湖北省博物馆",
    "food1": "黎黄陂路", "food2": "户部巷",
    "bianzhong": "编钟", "goujianjian": "勾践剑", "reganmian": "热干面", "doupi": "豆皮", "menu": "菜单",
    "poster_community": "数命 SPU 社区", "poster_saig": "SAIG",
    "lifen": None, "cat": None, "blur": None,
}


async def main() -> None:
    ok = total = 0
    for stem, exp in EXPECT.items():
        p = next(pathlib.Path("tests/fixtures/images").glob(stem + ".*"), None)
        if not p:
            print("MISSING", stem)
            continue
        total += 1
        card = recognize.build_card(await vision.see(p.read_bytes()))
        got = card.get("name") if card["kind"] == "card" else None
        # 认对了算过；街景没路牌时反问（ask）也算过——要的是"不敢确定就问"，不是硬认
        hit = (exp is None and card["kind"] != "card") or (exp is not None and (card["kind"] == "ask" or (got is not None and exp in got)))
        ok += hit
        print("OK " if hit else "BAD", stem, card["kind"], got or card.get("question") or card.get("message"))
    print(f"{ok}/{total}")
    sys.exit(0 if total and ok / total >= 0.9 else 1)


asyncio.run(main())
