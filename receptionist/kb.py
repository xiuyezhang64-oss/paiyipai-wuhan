"""知识库：常驻知识 + 旅游手册分块检索（字符 bigram TF-IDF，无外部依赖）。"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

KB_DIR = Path(__file__).parent / "knowledge"


@dataclass
class Chunk:
    title: str
    text: str
    source: str
    vec: dict[str, float] = field(default_factory=dict)
    norm: float = 0.0


_TOKEN_RE = re.compile(r"[一-鿿]|[A-Za-z0-9]+")


def tokenize(s: str) -> list[str]:
    """汉字按字 + 相邻双字 bigram；英文/数字按词。"""
    toks = _TOKEN_RE.findall(s.lower())
    out = list(toks)
    for a, b in zip(toks, toks[1:]):
        if len(a) == 1 and len(b) == 1:
            out.append(a + b)
    return out


def split_markdown(text: str, source: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    cur_title, buf = source, []
    for line in text.splitlines():
        if line.startswith("## "):
            if buf and "".join(buf).strip():
                chunks.append(Chunk(cur_title, "\n".join(buf).strip(), source))
            cur_title, buf = line[3:].strip(), []
        elif line.startswith("# "):
            continue
        else:
            buf.append(line)
    if buf and "".join(buf).strip():
        chunks.append(Chunk(cur_title, "\n".join(buf).strip(), source))
    return chunks


class KnowledgeBase:
    def __init__(self, kb_dir: Path = KB_DIR):
        self.dir = kb_dir
        self.core = (kb_dir / "core.md").read_text(encoding="utf-8")
        self.chunks: list[Chunk] = []
        for p in sorted((kb_dir / "handbook").glob("*.md")) if (kb_dir / "handbook").exists() else []:
            self.chunks += split_markdown(p.read_text(encoding="utf-8"), p.stem)
        self.attractions: list[dict] = self._load_json("attractions.json")
        self.routes: list[dict] = self._load_json("routes.json")
        self.spots: list[dict] = self._load_json("spots.json")
        for a in self.attractions:
            meta = " ".join(f"{k}：{a[k]}" for k in ("address", "ticket", "hours", "metro") if a.get(k))
            self.chunks.append(Chunk(a["name"], f"{a['name']}（{a.get('category','')}）{a.get('summary','')}\n{meta}", "attractions"))
        self._build_index()

    def _load_json(self, name: str) -> list[dict]:
        p = self.dir / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []

    def _build_index(self) -> None:
        df: Counter[str] = Counter()
        tfs = []
        for c in self.chunks:
            tf = Counter(tokenize(c.title + "\n" + c.text))
            tfs.append(tf)
            df.update(tf.keys())
        n = max(len(self.chunks), 1)
        self.idf = {t: math.log((n + 1) / (d + 1)) + 1 for t, d in df.items()}
        for c, tf in zip(self.chunks, tfs):
            total = sum(tf.values()) or 1
            c.vec = {t: (f / total) * self.idf[t] for t, f in tf.items()}
            c.norm = math.sqrt(sum(v * v for v in c.vec.values())) or 1.0

    def search(self, query: str, k: int = 6) -> list[Chunk]:
        q = Counter(tokenize(query))
        if not q or not self.chunks:
            return []
        total = sum(q.values())
        qv = {t: (f / total) * self.idf.get(t, 1.0) for t, f in q.items()}
        qn = math.sqrt(sum(v * v for v in qv.values())) or 1.0
        scored = []
        for c in self.chunks:
            dot = sum(w * c.vec.get(t, 0.0) for t, w in qv.items())
            if dot:
                s = dot / (qn * c.norm)
                if c.title and c.title in query:  # 标题直接命中加权
                    s += 0.3
                scored.append((s, c))
        scored.sort(key=lambda x: -x[0])
        return [c for _, c in scored[:k]]

    def context_for(self, query: str, k: int = 6, max_chars: int = 4000) -> str:
        out, used = [], 0
        for c in self.search(query, k):
            piece = f"### {c.title}（{c.source}）\n{c.text}"
            if used + len(piece) > max_chars:
                piece = piece[: max_chars - used]
            out.append(piece)
            used += len(piece)
            if used >= max_chars:
                break
        return "\n\n".join(out)


_kb: KnowledgeBase | None = None


def get_kb() -> KnowledgeBase:
    global _kb
    if _kb is None:
        _kb = KnowledgeBase()
    return _kb
