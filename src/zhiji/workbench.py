"""Data for the workbench page. Everything here is read-only except where noted, and no
function ever returns the content of a private note or the API key."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from .config import CONFIG_FILE, Config
from .vault import classify_vault

_REPORT_NAME = re.compile(r"^[0-9A-Za-z_\-]+\.md$")


# ---------------------------------------------------------------------- audit log
def read_audit(cfg: Config, limit: int = 500) -> list[dict]:
    f = cfg.data_dir / "audit.log"
    if not f.exists():
        return []
    rows = []
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        rows.append({
            "ts": e.get("ts", ""), "mode": e.get("mode", ""), "stage": e.get("stage", ""),
            "target": e.get("target", ""), "remote": bool(e.get("remote")),
            "privacy_level": e.get("privacy_level", ""), "sent": e.get("sent"),
        })
    return list(reversed(rows))


# ---------------------------------------------------------------------- activity
def _chat_messages(chat_dir: Path | None) -> list[dict]:
    if not chat_dir:
        return []
    meta = chat_dir / ".zhiji" / "conversations"
    out = []
    for f in meta.glob("*.json") if meta.is_dir() else []:
        try:
            out.extend(json.loads(f.read_text(encoding="utf-8")).get("messages", []))
        except (OSError, ValueError):
            continue
    return out


def activity(cfg: Config, chat_dir: Path | None, days: int = 35) -> dict:
    today = dt.date.today()
    start = today - dt.timedelta(days=days - 1)
    per_day = {start + dt.timedelta(days=i): {"questions": 0, "cloud": 0} for i in range(days)}
    for m in _chat_messages(chat_dir):
        if m.get("role") != "user":
            continue
        try:
            d = dt.date.fromisoformat(m.get("ts", "")[:10])
        except ValueError:
            continue
        if d in per_day:
            per_day[d]["questions"] += 1
    for e in read_audit(cfg, limit=5000):
        try:
            d = dt.date.fromisoformat(e["ts"][:10])
        except ValueError:
            continue
        if d in per_day and e["remote"]:
            per_day[d]["cloud"] += 1
    series = [{"date": d.isoformat(), "weekday": d.weekday(), **v} for d, v in per_day.items()]
    active = [s["questions"] > 0 for s in series]
    longest = cur = 0
    for a in active:
        cur = cur + 1 if a else 0
        longest = max(longest, cur)
    return {"days": series, "active_days": sum(active), "longest_streak": longest,
            "questions": sum(s["questions"] for s in series), "cloud_sends": sum(s["cloud"] for s in series)}


# ---------------------------------------------------------------------- notes
def notes(cfg: Config) -> list[dict]:
    try:
        return classify_vault(cfg.vault_path, cfg.vault)
    except FileNotFoundError:
        return []


def note_content(cfg: Config, rel: str) -> str:
    """Content of one note. Private notes are refused; paths must stay inside the vault."""
    root = cfg.vault_path.resolve()
    p = (root / rel).resolve()
    if root not in p.parents or p.suffix.lower() != ".md" or not p.is_file():
        raise KeyError(rel)
    meta = next((n for n in notes(cfg) if n["path"] == p.relative_to(root).as_posix()), None)
    if meta is None:
        raise KeyError(rel)
    if meta["kind"] == "private":
        raise PermissionError("这是私密笔记，工作台不会显示它的内容")
    return p.read_text(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------------- reports
def _report_dirs(cfg: Config, chat_dir: Path | None) -> dict[str, Path]:
    dirs = {"cli": cfg.data_dir / "results"}
    if chat_dir:
        dirs["chat"] = chat_dir / "报告"
    return dirs


def reports(cfg: Config, chat_dir: Path | None) -> list[dict]:
    out = []
    for src, d in _report_dirs(cfg, chat_dir).items():
        if not d.is_dir():
            continue
        for f in d.glob("*.md"):
            if f.name.endswith("-offline.md") or not _REPORT_NAME.match(f.name):
                continue
            head = f.read_text(encoding="utf-8", errors="replace")[:2000]
            q = re.search(r"- 问题：\*\*(.+?)\*\*", head)
            out.append({"src": src, "name": f.name, "mtime": f.stat().st_mtime,
                        "question": q.group(1) if q else f.stem})
    return sorted(out, key=lambda r: r["mtime"], reverse=True)


def report_content(cfg: Config, chat_dir: Path | None, src: str, name: str) -> str:
    d = _report_dirs(cfg, chat_dir).get(src)
    if d is None or not _REPORT_NAME.match(name or ""):
        raise KeyError(name)
    p = d / name
    if not p.is_file():
        raise KeyError(name)
    return p.read_text(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------------- settings / overview
def settings(cfg: Config, chat_dir: Path | None) -> dict:
    c, l, v, p = cfg.cloud, cfg.local, cfg.vault, cfg.pipeline
    return {
        "config_file": str(CONFIG_FILE),
        "cloud": {"preset": c.preset, "type": c.type, "model": c.model or "-", "base_url": c.base_url or "（默认）",
                  "api_key": "已设置" if c.api_key else "未设置", "timeout": c.timeout},
        "local": {"type": l.type, "base_url": l.base_url, "chat_model": l.chat_model, "embed_model": l.embed_model},
        "vault": {"path": str(cfg.vault_path), "profile_tag": v.profile_tag, "private_tag": v.private_tag,
                  "private_dirs": ", ".join(v.private_dirs), "exclude_tags": ", ".join(v.exclude_tags)},
        "pipeline": {"n_candidates": p.n_candidates, "n_supplement": p.n_supplement,
                     "min_score": p.min_score, "top_n": p.top_n, "retrieve_k": p.retrieve_k},
        "paths": {"data_dir": str(cfg.data_dir), "chat_dir": str(chat_dir) if chat_dir else "未选择"},
    }


def overview(cfg: Config, chat_dir: Path | None) -> dict:
    from .chatlog import ChatStore
    from .knowledge import index_file, index_is_stale
    ns = notes(cfg)
    kinds = {k: sum(n["kind"] == k for n in ns) for k in ("profile", "normal", "private", "excluded")}
    convs = ChatStore(chat_dir).list() if chat_dir else []
    idx = index_file(cfg)
    chunks = None
    if idx.exists():
        try:
            chunks = len(json.loads(idx.read_text(encoding="utf-8"))["chunks"])
        except (OSError, ValueError, KeyError):
            chunks = None
    audit = read_audit(cfg, limit=5000)
    return {
        "notes": kinds, "notes_total": len(ns),
        "conversations": len(convs), "reports": len(reports(cfg, chat_dir)),
        "index": {"exists": idx.exists(), "stale": index_is_stale(cfg), "chunks": chunks},
        "cloud_sends_total": sum(e["remote"] for e in audit),
        "last_cloud_send": next((e["ts"] for e in audit if e["remote"]), None),
        "activity": activity(cfg, chat_dir),
    }
