import json

import pytest

from receptionist import kb as kbmod
from receptionist import trip
from receptionist.kb import get_kb
from receptionist.llm import build_system_prompt


def test_tokenize_bigrams():
    assert "黄鹤" in kbmod.tokenize("黄鹤楼") and "wuhan" in kbmod.tokenize("Wuhan 2026")


def test_split_markdown_blocks():
    chunks = kbmod.split_markdown("# 章\n\n## 甲\n正文甲\n## 乙\n正文乙\n", "src")
    assert [c.title for c in chunks] == ["甲", "乙"] and chunks[1].text == "正文乙"


def test_core_knowledge_has_four_topics():
    core = get_kb().core
    for key in ("Super Person Unit", "智民里", "2026年12月18日".replace("年", "-").replace("月", "-").replace("日", "") or "12-18", "黄鹤楼"):
        assert key in core


@pytest.mark.parametrize("q,expect", [("黄鹤楼门票多少钱", "黄鹤楼"), ("湖北省博物馆几点开门", "湖北省博物馆"), ("东湖绿道骑行", "东湖")])
def test_search_hits_attraction(q, expect):
    kb = get_kb()
    if not kb.chunks:
        pytest.skip("handbook 未整理")
    titles = " ".join(c.title + c.text for c in kb.search(q, 3))
    assert expect in titles


def test_attractions_schema():
    kb = get_kb()
    if not kb.attractions:
        pytest.skip("attractions.json 未整理")
    assert len(kb.attractions) >= 60
    for a in kb.attractions:
        assert a["name"] and a["category"] and isinstance(a.get("tags", []), list)
        assert isinstance(a.get("duration_hours", 1), (int, float))


def test_plan_trip_structure():
    kb = get_kb()
    if not kb.attractions:
        pytest.skip("attractions.json 未整理")
    p = trip.plan_trip(days=2, interests=["历史", "美食"], month=4, pace="normal")
    assert p["days"] == 2 and len(p["plan"]) == 2
    names = [s["name"] for d in p["plan"] for s in d["stops"]]
    assert len(names) == len(set(names)), "景点不应重复"
    for d in p["plan"]:
        assert 0 < d["total_hours"] <= trip.HOURS_PER_DAY["normal"]
        assert d["stops"], "每天至少一个景点"
    assert any("黄鹤楼" in n for n in names), "首次来武汉应包含黄鹤楼"
    json.dumps(p, ensure_ascii=False)


def test_plan_trip_season_filter_excludes_offseason_flowers():
    kb = get_kb()
    if not kb.attractions:
        pytest.skip("attractions.json 未整理")
    p = trip.plan_trip(days=3, interests=["赏花"], month=8)
    names = [s["name"] for d in p["plan"] for s in d["stops"]]
    assert not any("樱" in n or "梅园" in n for n in names)


def test_system_prompt_injects_retrieval():
    sp = build_system_prompt("黄鹤楼怎么去")
    assert "汉小豚" in sp and "常驻知识" in sp
    if get_kb().chunks:
        assert "检索资料" in sp and "黄鹤楼" in sp.split("检索资料")[1]
