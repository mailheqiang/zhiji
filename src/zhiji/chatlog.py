"""Chat history saved in a folder the user chooses.

<folder>/
├── 2026-11-24 1030 我想做副业，有什么建议.md   ← one readable Markdown file per conversation
├── 报告/20261124-103512.md                    ← full reports of "个性化建议" answers
└── .zhiji/conversations/<id>.json               ← machine-readable copy used by the chat page

Markdown files carry `tags: [zhiji-chat]`, so if the folder is inside your vault they are not
used as personal context (the AI's own suggestions must never be mistaken for facts about you).
"""
from __future__ import annotations

import json
import os
import re
import secrets
import time
from pathlib import Path

MODE_LABELS = {"personal": "个性化建议", "notes": "问我的笔记", "chat": "普通对话"}
_ID = re.compile(r"^[0-9a-z\-]{8,40}$")
_BAD_NAME = re.compile(r'[\\/:*?"<>|\r\n\t#^\[\]]+')


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def make_title(text: str, limit: int = 24) -> str:
    t = _BAD_NAME.sub(" ", text).strip()
    t = re.sub(r"\s+", " ", t)
    return (t[:limit].rstrip() + "…") if len(t) > limit else (t or "新对话")


def resolve_chat_dir(cfg) -> Path:
    """Folder for conversations and reports: the one chosen on the chat page (data/web.json),
    otherwise <data_dir>/对话记录 so everything works without any setup."""
    state = cfg.data_dir / "web.json"
    if state.exists():
        try:
            chosen = json.loads(state.read_text(encoding="utf-8")).get("chat_dir")
            if chosen:
                return Path(chosen)
        except (OSError, ValueError):
            pass
    return cfg.data_dir / "对话记录"


class ChatStore:
    def __init__(self, root: Path):
        self.root = root
        old = root / ".pca"                                   # folder name before the rename to 知己 Zhiji
        if old.is_dir() and not (root / ".zhiji").exists():
            old.rename(root / ".zhiji")
        self.meta_dir = root / ".zhiji" / "conversations"
        self.meta_dir.mkdir(parents=True, exist_ok=True)

    @property
    def report_dir(self) -> Path:
        return self.root / "报告"

    # ------------------------------------------------------------------ read
    def list(self) -> list[dict]:
        items = []
        for f in self.meta_dir.glob("*.json"):
            try:
                c = json.loads(f.read_text(encoding="utf-8"))
                items.append({"id": c["id"], "title": c["title"], "updated": c["updated"],
                              "count": len(c["messages"])})
            except (OSError, ValueError, KeyError):
                continue
        return sorted(items, key=lambda x: x["updated"], reverse=True)

    def load(self, cid: str) -> dict:
        if not _ID.match(cid or ""):
            raise KeyError(cid)
        f = self.meta_dir / f"{cid}.json"
        if not f.exists():
            raise KeyError(cid)
        return json.loads(f.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------ write
    def create(self, first_text: str) -> dict:
        cid = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
        title = make_title(first_text)
        base = f"{time.strftime('%Y-%m-%d %H%M')} {title}"
        md_name, n = f"{base}.md", 2
        while (self.root / md_name).exists():
            md_name, n = f"{base} ({n}).md", n + 1
        conv = {"id": cid, "title": title, "created": _now(), "updated": _now(),
                "md_file": md_name, "messages": []}
        self.save(conv)
        return conv

    def append(self, conv: dict, role: str, content: str, mode: str, meta: dict | None = None) -> dict:
        msg = {"role": role, "content": content, "mode": mode, "ts": _now(), "meta": meta or {}}
        conv["messages"].append(msg)
        conv["updated"] = msg["ts"]
        self.save(conv)
        return msg

    def save(self, conv: dict) -> None:
        _atomic_write(self.meta_dir / f"{conv['id']}.json", json.dumps(conv, ensure_ascii=False, indent=1))
        _atomic_write(self.root / conv["md_file"], self.render_markdown(conv))

    def report_path(self, rel: str) -> Path:
        """Resolve a report path and make sure it stays inside the report folder."""
        p = (self.root / rel).resolve()
        if self.report_dir.resolve() not in p.parents or p.suffix != ".md":
            raise KeyError(rel)
        return p

    # ------------------------------------------------------------------ markdown
    @staticmethod
    def render_markdown(conv: dict) -> str:
        lines = ["---", "tags: [zhiji-chat]", f"created: {conv['created']}", f"updated: {conv['updated']}",
                 f"id: {conv['id']}", "---", "", f"# {conv['title']}", ""]
        for m in conv["messages"]:
            mode = MODE_LABELS.get(m.get("mode", ""), m.get("mode", ""))
            if m["role"] == "user":
                lines += [f"## 🧑 我 · {m['ts']}（{mode}）", "", m["content"], ""]
            else:
                lines += [f"## 🤖 助手 · {m['ts']}", "", m["content"], ""]
                meta = m.get("meta") or {}
                notes = []
                if meta.get("cloud"):
                    notes.append(f"模型：{meta['cloud']}")
                if meta.get("sources"):
                    notes.append(f"使用的笔记：{', '.join(meta['sources'])}")
                if meta.get("report"):
                    notes.append(f"完整报告：[[{meta['report']}]]")
                if notes:
                    lines += ["> " + " ｜ ".join(notes), ""]
        return "\n".join(lines)
