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


def test_generic_lane_not_forced_onto_a_landmark():
    """首选「武汉老里弄」不在手册，靠后的低置信候选碰巧对上昙华林/江汉路：应当说不认识，而不是硬认。"""
    for cands in ([("武汉老里弄", 0.85), ("汉口里", 0.6), ("昙华林", 0.55)],
                  [("武汉老里弄", 0.85), ("汉口老街", 0.7), ("江汉路步行街周边巷弄", 0.6)]):
        c = recognize.build_card(VisionResult("landmark", cands, "", ""))
        assert c["kind"] == "unknown" and "武汉老里弄" in c["message"]


def test_second_candidate_close_to_top_still_matches():
    c = recognize.build_card(VisionResult("landmark", [("蛇山上的楼", 0.8), ("黄鹤楼", 0.75)], "", ""))
    assert c["kind"] == "card" and c["name"] == "黄鹤楼公园"


def test_street_scene_without_signage_asks_then_confirms_with_hint():
    vr = VisionResult("landmark", [("江汉路步行街", 0.95), ("汉口租界区", 0.7), ("黎黄陂路", 0.6)], "", "")
    c = recognize.build_card(vr)
    assert c["kind"] == "ask" and c["options"][0] == "江汉路步行街" and c["options"][-1] == "都不是"
    assert recognize.build_card(vr, "这是江汉路步行街")["kind"] == "card"
    assert recognize.build_card(vr, "这是都不是")["kind"] == "unknown"


def test_street_with_signage_or_single_candidate_is_card():
    assert recognize.build_card(VisionResult("landmark", [("江汉路步行街", 0.9), ("汉口老街", 0.6)], "江汉路 JIANGHAN ROAD", ""))["kind"] == "card"
    assert recognize.build_card(VisionResult("landmark", [("户部巷", 0.95)], "万松园 大排档", ""))["name"] == "户部巷美食街"


def test_buildings_are_not_asked():
    c = recognize.build_card(VisionResult("landmark", [("黄鹤楼", 0.98), ("武汉长江大桥", 0.85), ("龟山电视塔", 0.75)], "", ""))
    assert c["kind"] == "card" and c["name"] == "黄鹤楼公园"
