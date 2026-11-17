from receptionist import recognize
from receptionist.vision import VisionResult


def test_match_attraction_exact_and_alias():
    a, s = recognize.match_attraction("黄鹤楼")
    assert a and a["name"] == "黄鹤楼公园" and s >= 0.8
    a, s = recognize.match_attraction("湖北省博")
    assert a and a["name"] == "湖北省博物馆"


def test_match_attraction_none():
    a, s = recognize.match_attraction("迪士尼")
    assert a is None and s == 0


def test_build_card_landmark():
    card = recognize.build_card(VisionResult("landmark", [("黄鹤楼", 0.9)], "", "仰拍"))
    assert card["kind"] == "card" and card["name"] == "黄鹤楼公园"
    assert card["facts"]["ticket"].startswith("70") and card["stamp"]["earned"] is True
    assert any("松间" in s["angle"] for s in card["spots"])


def test_build_card_low_confidence_asks():
    card = recognize.build_card(VisionResult("landmark", [("黄鹤楼", 0.45), ("晴川阁", 0.4)], "", ""))
    assert card["kind"] == "ask" and "黄鹤楼公园" in card["options"]


def test_build_card_unknown():
    card = recognize.build_card(VisionResult("unknown", [], "", ""))
    assert card["kind"] == "unknown"


def test_poster_topic():
    assert recognize.detect_poster_topic("数命SPU社区 智民里") == "community"
    assert recognize.detect_poster_topic("SAIG 国际AI大赛 让AI属于每一个人") == "saig"
    assert recognize.detect_poster_topic("周黑鸭 买一送一") is None


def test_build_card_food_without_attraction_still_card():
    card = recognize.build_card(VisionResult("food", [("热干面", 0.9)], "", ""))
    assert card["kind"] == "card" and card["type"] == "food" and card["name"] == "热干面"
    assert card["stamp"]["earned"] is False and card["intro"]


def test_build_card_relic_links_museum():
    card = recognize.build_card(VisionResult("relic", [("曾侯乙编钟", 0.95)], "", ""))
    assert card["type"] == "relic" and card["facts"]["address"].startswith("武昌区东湖路") and card["stamp"]["earned"]
