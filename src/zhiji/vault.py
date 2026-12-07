"""Read a local Markdown / Obsidian vault: privacy filtering, profile detection, chunking."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .config import VaultConfig

_FRONTMATTER = re.compile(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", re.S)
_MAX_CHUNK = 1200


@dataclass
class Note:
    rel: str
    text: str
    tags: set[str]
    is_profile: bool


def _clean(tag: str) -> str:
    return tag.strip().strip("\"'").lstrip("#").strip()


def parse_tags(text: str) -> set[str]:
    """Tags from YAML frontmatter (`tags: [a, b]`, `tags: a, b`, or a `- a` list) plus inline #tags."""
    tags: set[str] = set()
    m = _FRONTMATTER.match(text)
    if m:
        fm = m.group(1)
        inline = re.search(r"^tags:\s*\[(.*?)\]\s*$", fm, re.M)
        listed = re.search(r"^tags:\s*\n((?:[ \t]*-[ \t]*.+\n?)+)", fm, re.M)
        plain = re.search(r"^tags:[ \t]*(\S.*)$", fm, re.M)
        if inline:
            tags |= {_clean(t) for t in inline.group(1).split(",")}
        elif listed:
            tags |= {_clean(line.strip()[1:]) for line in listed.group(1).splitlines() if line.strip().startswith("-")}
        elif plain:
            tags |= {_clean(t) for t in re.split(r"[,\s]+", plain.group(1))}
        body = text[m.end():]
    else:
        body = text
    tags |= set(re.findall(r"(?<![\w#/])#([\w\-/一-鿿]+)", body))
    return {t for t in tags if t}


def is_private(rel: Path, tags: set[str], cfg: VaultConfig) -> bool:
    return any(p in cfg.private_dirs for p in rel.parts[:-1]) or cfg.private_tag in tags


def _walk(root: Path, cfg: VaultConfig):
    """Yield (path, rel, kind, tags, text) for every note. kind is one of
    profile | normal | private | excluded. Private notes are opened only to read their tags;
    their text is never returned (None)."""
    if not root.is_dir():
        raise FileNotFoundError(f"笔记文件夹不存在：{root}")
    for p in sorted(root.rglob("*.md")):
        rel = p.relative_to(root)
        dirs = rel.parts[:-1]
        if any(d.startswith(".") or d in cfg.ignore_dirs for d in dirs):   # .obsidian, .trash, .git ...
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        tags = parse_tags(text)
        if is_private(rel, tags, cfg):
            yield p, rel, "private", tags, None
        elif tags & set(cfg.exclude_tags):
            yield p, rel, "excluded", tags, text
        elif cfg.profile_tag in tags or any(d in cfg.profile_dirs for d in dirs):
            yield p, rel, "profile", tags, text
        else:
            yield p, rel, "normal", tags, text


def scan_vault(root: Path, cfg: VaultConfig) -> tuple[list[Note], list[str]]:
    """Return (notes that may be used, private notes that were skipped)."""
    notes, private = [], []
    for _, rel, kind, tags, text in _walk(root, cfg):
        if kind == "private":
            private.append(str(rel))
        elif kind in ("profile", "normal"):
            notes.append(Note(str(rel), text, tags, kind == "profile"))
    return notes, private


def classify_vault(root: Path, cfg: VaultConfig) -> list[dict]:
    """Metadata for every note (no content), for the workbench's note list."""
    out = []
    for p, rel, kind, tags, _ in _walk(root, cfg):
        st = p.stat()
        out.append({"path": rel.as_posix(), "kind": kind, "size": st.st_size, "mtime": st.st_mtime,
                    "tags": sorted(tags) if kind != "private" else []})
    return out


def _split_lines(para: str) -> list[str]:
    """Split one oversized paragraph by lines. Markdown tables keep their header row in every
    piece; a single line longer than the limit is cut by characters."""
    lines = para.splitlines()
    header = ""
    if len(lines) >= 2 and lines[0].lstrip().startswith("|") and re.match(r"^\s*\|?\s*:?-{2,}", lines[1]):
        header, lines = lines[0] + "\n" + lines[1] + "\n", lines[2:]
    room = max(_MAX_CHUNK - len(header), 200)
    pieces, buf = [], ""
    for ln in lines:
        while len(ln) > room:                                   # pathological single line
            if buf:
                pieces.append(buf)
                buf = ""
            pieces.append(ln[:room])
            ln = ln[room:]
        if buf and len(buf) + len(ln) + 1 > room:
            pieces.append(buf)
            buf = ""
        buf += ln + "\n"
    if buf.strip():
        pieces.append(buf)
    return [(header + p).strip() for p in pieces if p.strip()]


def _split_long(text: str) -> list[str]:
    if len(text) <= _MAX_CHUNK:
        return [text]
    parts, buf = [], ""
    for para in re.split(r"\n\s*\n", text):
        if len(para) > _MAX_CHUNK:                             # e.g. a big table with no blank lines
            if buf.strip():
                parts.append(buf.strip())
                buf = ""
            parts.extend(_split_lines(para))
            continue
        if buf and len(buf) + len(para) > _MAX_CHUNK:
            parts.append(buf.strip())
            buf = ""
        buf += para + "\n\n"
    if buf.strip():
        parts.append(buf.strip())
    return parts


def chunk_note(note: Note) -> list[dict]:
    text = _FRONTMATTER.sub("", note.text, count=1)
    title, heading, buf, sections = Path(note.rel).stem, "", [], []
    for line in text.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
        elif line.startswith("## "):
            if "".join(buf).strip():
                sections.append((heading, "\n".join(buf).strip()))
            heading, buf = line[3:].strip(), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        sections.append((heading, "\n".join(buf).strip()))
    chunks = []
    for h, body in sections:
        for part in _split_long(body):
            chunks.append({"source": note.rel, "heading": f"{title} > {h}" if h else title,
                           "text": part, "profile": note.is_profile})
    return chunks
