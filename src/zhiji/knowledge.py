"""Local vector index (a JSON file) and retrieval of personal context."""
from __future__ import annotations

import hashlib
import json
import math
import time
from pathlib import Path

from .config import Config
from .providers import Embedder
from .vault import chunk_note, scan_vault


class IndexMissing(RuntimeError):
    pass


def index_file(cfg: Config) -> Path:
    key = f"{cfg.vault_path.resolve()}|{cfg.local.embed_model}"
    return cfg.data_dir / f"index-{hashlib.sha1(key.encode()).hexdigest()[:10]}.json"


def _norm(v: list[float]) -> float:
    return math.sqrt(sum(x * x for x in v)) or 1e-9


def _extra_roots(cfg: Config) -> list[Path]:
    """Personal records live outside the vault in demo mode; their 决策偏好.md is part of the profile."""
    from .records import records_root
    root = records_root(cfg)
    inside = cfg.vault_path.resolve() in root.resolve().parents
    return [] if inside or not root.is_dir() else [root]


def build_index(cfg: Config, embedder: Embedder) -> dict:
    notes, private = scan_vault(cfg.vault_path, cfg.vault)
    for root in _extra_roots(cfg):
        extra, extra_private = scan_vault(root, cfg.vault)
        for n in extra:
            n.rel = f"个人记录/{n.rel}"
        notes += extra
        private += extra_private
    chunks = [c for n in notes for c in chunk_note(n)]
    t0 = time.time()
    vecs = embedder.embed([f"{c['heading']}\n{c['text']}" for c in chunks]) if chunks else []
    for c, v in zip(chunks, vecs):
        c["vec"] = v
    data = {"vault": str(cfg.vault_path.resolve()), "embed_model": cfg.local.embed_model,
            "created": time.strftime("%Y-%m-%d %H:%M:%S"), "chunks": chunks}
    index_file(cfg).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return {"notes": len(notes), "profile_notes": sum(n.is_profile for n in notes),
            "chunks": len(chunks), "private_skipped": private, "seconds": time.time() - t0}


def load_index(cfg: Config) -> list[dict]:
    f = index_file(cfg)
    if not f.exists():
        raise IndexMissing("还没有建立索引，请先运行：uv run zhiji index")
    chunks = json.loads(f.read_text(encoding="utf-8"))["chunks"]
    for c in chunks:
        c["_norm"] = _norm(c["vec"])
    return chunks


def index_is_stale(cfg: Config) -> bool:
    f = index_file(cfg)
    if not f.exists():
        return True
    paths = [p for root in [cfg.vault_path, *_extra_roots(cfg)] for p in root.rglob("*.md")]
    newest = max((p.stat().st_mtime for p in paths), default=0)
    return newest > f.stat().st_mtime


def retrieve(chunks: list[dict], embedder: Embedder, queries: list[str], k: int, cap: int) -> list[dict]:
    if not chunks or not queries:
        return []
    best: dict[int, float] = {}
    for q in embedder.embed(queries):
        qn = _norm(q)
        scored = sorted(((sum(a * b for a, b in zip(q, c["vec"])) / (qn * c["_norm"]), i)
                         for i, c in enumerate(chunks)), reverse=True)
        for s, i in scored[:k]:
            best[i] = max(best.get(i, 0.0), s)
    return [chunks[i] for i, _ in sorted(best.items(), key=lambda x: -x[1])[:cap]]


def format_chunks(chunks: list[dict]) -> str:
    return "\n\n".join(f"[来源: {c['source']} | {c['heading']}]\n{c['text']}" for c in chunks)


def personal_context(cfg: Config, chunks: list[dict], embedder: Embedder, question: str
                     ) -> tuple[str, list[str], list[str]]:
    """Profile notes are always included; other notes are retrieved by relevance.
    Returns (context text, source files, warnings)."""
    used, warnings = select_context(cfg, chunks, embedder, question)
    return format_chunks(used), sorted({c["source"] for c in used}), warnings


def select_context(cfg: Config, chunks: list[dict], embedder: Embedder, question: str
                   ) -> tuple[list[dict], list[str]]:
    """The exact chunks the local model will read for this question, plus warnings."""
    warnings = []
    profile = [c for c in chunks if c["profile"]]
    others = [c for c in chunks if not c["profile"]]
    k = cfg.pipeline.retrieve_k if profile else cfg.pipeline.retrieve_k * 2
    if not profile:
        warnings.append(f"没有找到画像笔记。建议给描述你自己的笔记加上 `{cfg.vault.profile_tag}` 标签（见用户手册）。")
    size = sum(len(c["text"]) for c in profile)
    if size > cfg.pipeline.profile_char_budget:
        warnings.append(f"画像笔记共 {size} 字，超过建议的 {cfg.pipeline.profile_char_budget} 字，"
                        "本地模型可能读不全。建议精简，或把日常记录移出画像。")
    picked = retrieve(others, embedder, [question], k=k, cap=k)
    return profile + picked, warnings
