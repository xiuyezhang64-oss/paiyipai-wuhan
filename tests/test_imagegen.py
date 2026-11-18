import base64

from receptionist import imagegen

PNG = base64.b64encode(b"\x89PNG fake").decode()


def test_extract_from_images_field():
    resp = {"choices": [{"message": {"content": "here", "images": [{"image_url": {"url": "data:image/png;base64," + PNG}}]}}]}
    assert imagegen._extract_image(resp) == b"\x89PNG fake"


def test_extract_from_markdown_content():
    resp = {"choices": [{"message": {"content": "![img](data:image/png;base64," + PNG + ")"}}]}
    assert imagegen._extract_image(resp) == b"\x89PNG fake"


def test_extract_missing_raises():
    try:
        imagegen._extract_image({"choices": [{"message": {"content": "no image"}}]})
    except RuntimeError as e:
        assert "没有图片" in str(e)
    else:
        raise AssertionError("should raise")
