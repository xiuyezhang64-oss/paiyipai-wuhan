from receptionist import vision


def test_parse_vision_json_basic():
    txt = '{"type":"landmark","candidates":[{"name":"黄鹤楼","confidence":0.93},{"name":"晴川阁","confidence":0.2}],"ocr_text":"","tips_hint":"仰拍"}'
    r = vision.parse_vision_json(txt)
    assert r.type == "landmark" and r.candidates[0] == ("黄鹤楼", 0.93) and r.tips_hint == "仰拍"


def test_parse_vision_json_tolerates_fence_and_garbage():
    txt = "好的，结果如下：```json\n{\"type\":\"food\",\"candidates\":[{\"name\":\"热干面\",\"confidence\":0.8}]}\n```"
    r = vision.parse_vision_json(txt)
    assert r.type == "food" and r.candidates == [("热干面", 0.8)] and r.ocr_text == ""


def test_parse_vision_json_bad_input_is_unknown():
    r = vision.parse_vision_json("不是 json")
    assert r.type == "unknown" and r.candidates == []
