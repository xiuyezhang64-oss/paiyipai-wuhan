"""生图：走 newapi 中转（OpenAI 兼容 chat 接口，Gemini 图像模型）。只在手动脚本里调，线上接口不调，省钱。

用法（命令行）：
  PYTHONIOENCODING=utf-8 uv run python -m receptionist.imagegen "提示词" out.png [参考图.png]
环境变量：IMAGE_API_KEY（必填）、IMAGE_BASE_URL（默认 https://newapi.bananapro.top/v1）、IMAGE_MODEL（默认 gemini-3.1-flash-image-preview）
"""
from __future__ import annotations

import base64
import json
import os
import pathlib
import re
import sys
import urllib.request

DEFAULT_BASE = "https://newapi.bananapro.top/v1"
DEFAULT_MODEL = "gemini-3.1-flash-image-preview"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0"  # 中转站前面的 Cloudflare 会拦 Python 默认 UA


def _load_env() -> None:
    env = pathlib.Path(__file__).resolve().parents[1] / "local.env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def _extract_image(resp: dict) -> bytes:
    """从 OpenAI 兼容响应里把图抠出来：message.images[] / content 里的 data:URI / content 数组里的 image_url。"""
    msg = (resp.get("choices") or [{}])[0].get("message") or {}
    cands: list[str] = []
    for im in msg.get("images") or []:
        u = im.get("image_url", {}).get("url") if isinstance(im, dict) else None
        if u:
            cands.append(u)
    content = msg.get("content")
    if isinstance(content, str):
        cands += re.findall(r"data:image/[a-zA-Z]+;base64,[A-Za-z0-9+/=]+", content)
        cands += re.findall(r"https?://\S+\.(?:png|jpg|jpeg|webp)", content)
    elif isinstance(content, list):
        for part in content:
            if isinstance(part, dict) and part.get("type") in ("image_url", "image"):
                u = (part.get("image_url") or {}).get("url") or part.get("url")
                if u:
                    cands.append(u)
    if not cands:
        raise RuntimeError("响应里没有图片：" + json.dumps(resp, ensure_ascii=False)[:600])
    u = cands[0]
    if u.startswith("data:"):
        return base64.b64decode(u.split(",", 1)[1])
    with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=60) as r:
        return r.read()


def generate(prompt: str, reference: bytes | list[bytes] | None = None, model: str | None = None, timeout: int = 180) -> bytes:
    _load_env()
    key = os.environ.get("IMAGE_API_KEY", "")
    if not key:
        raise RuntimeError("缺少 IMAGE_API_KEY")
    base = os.environ.get("IMAGE_BASE_URL") or DEFAULT_BASE
    model = model or os.environ.get("IMAGE_MODEL") or DEFAULT_MODEL
    parts: list[dict] = [{"type": "text", "text": prompt}]
    refs = reference if isinstance(reference, (list, tuple)) else ([reference] if reference else [])
    for ref in refs:  # 可传多张参考图；按文件头判断 jpg / png
        mime = "image/jpeg" if ref[:2] == bytes([0xFF, 0xD8]) else "image/png"
        parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64," + base64.b64encode(ref).decode()}})
    body = {"model": model, "messages": [{"role": "user", "content": parts}], "modalities": ["image", "text"]}
    req = urllib.request.Request(f"{base}/chat/completions", data=json.dumps(body).encode("utf-8"),
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        resp = json.loads(r.read().decode("utf-8"))
    return _extract_image(resp)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    ref = [pathlib.Path(a).read_bytes() for a in sys.argv[3:]] or None
    img = generate(sys.argv[1], ref)
    pathlib.Path(sys.argv[2]).write_bytes(img)
    print("saved", sys.argv[2], len(img), "bytes")
