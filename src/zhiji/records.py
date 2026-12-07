"""Personal records: the full history of conversations between a person and AI models, plus the
decision preferences distilled from them (part of the personal profile).

    <knowledge base>/个人记录/            (no knowledge base yet: <data_dir>/个人记录/ in the demo environment)
    ├── 对话记录/      every conversation, verbatim, one Markdown file each (+ reports)
    └── 决策偏好.md    preferences distilled from those conversations, confirmed by the user.
                       Tagged `profile`, so every future question takes them into account:
                       how someone chose a car can inform how they should choose a laptop.

Raw conversations are deliberately NOT used as facts about the person (most of the text is the
AI's own words); only the confirmed preferences are.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import List

from pydantic import BaseModel, Field

RECORDS_FOLDER = "个人记录"
CHATS_FOLDER = "对话记录"
PREFS_FILE = "决策偏好.md"
PREFS_HEADER = """---
tags: [profile, zhiji-prefs]
---
# 决策偏好

> 从我和 AI 的对话里提炼出来、经我确认的决策习惯。知己每次回答都会参考这一页。
> 可以直接修改或删除任何一条；新的偏好由 `zhiji prefs` 提炼，我确认后追加。
"""


# ---------------------------------------------------------------------- locations
def uses_demo_vault(cfg) -> bool:
    from .config import DEMO_DIR
    try:
        return cfg.demo or DEMO_DIR.resolve() in cfg.vault_path.resolve().parents
    except OSError:
        return cfg.demo


def records_root(cfg) -> Path:
    """Own knowledge base -> <vault>/个人记录 ; bundled demo -> <data_dir>/个人记录 (never inside demo/)."""
    return cfg.data_dir / RECORDS_FOLDER if uses_demo_vault(cfg) else cfg.vault_path / RECORDS_FOLDER


def prefs_path(cfg) -> Path:
    return records_root(cfg) / PREFS_FILE


def legacy_chat_dirs(cfg) -> list[Path]:
    """Chat folders used by earlier versions, so nothing gets left behind when migrating."""
    return [cfg.data_dir / "对话记录", cfg.data_dir.parent / "对话记录", cfg.vault_path / "AI对话"]


# ---------------------------------------------------------------------- preferences
class Preference(BaseModel):
    domain: str = Field(description="决策领域，如 买车、买房、买电子产品、理财、职业选择、通用决策风格")
    preference: str = Field(description="一句话的偏好，如：偏实用而不是外观；看重保值；倾向老牌子")
    evidence: str = Field(description="依据：哪段对话（标题和日期）里用户说了什么或选了什么")
    confidence: str = Field(description="把握：高 / 中 / 低")


class PreferenceList(BaseModel):
    items: List[Preference]


PREFS_SYSTEM = """你是用户的私人助理，运行在用户本地电脑上。下面是用户和 AI 的历史对话。
请从中提炼用户的**决策偏好**：用户在做选择时一贯看重什么、回避什么、风险态度如何。
例如：买车偏实用还是偏好看、看重保值还是新鲜感、倾向老品牌还是新品牌、价格敏感度、是否愿意借钱、做决定快还是慢。
规则：
- 只根据**用户自己说的话和做的选择**来提炼，不要把 AI 的建议当成用户的偏好。
- 每条偏好必须写明依据（对话标题和日期，以及用户的原话或选择）。
- 能推广到其他领域的，也可以归到"通用决策风格"。
- 证据不足就不要写；宁缺毋滥。"""


def _conversation_text(conv: dict, limit: int = 3000) -> str:
    lines = [f"【对话】{conv['title']}（{conv['created'][:10]}）"]
    for m in conv["messages"]:
        who = "用户" if m["role"] == "user" else "AI"
        lines.append(f"{who}：{m['content']}")
    text = "\n".join(lines)
    return text if len(text) <= limit else text[:limit] + "\n……（后面省略）"


def _state_file(cfg) -> Path:
    return records_root(cfg) / ".zhiji" / "prefs_state.json"


def conversations_to_review(cfg, all_history: bool = False) -> list[dict]:
    from .chatlog import ChatStore, resolve_chat_dir
    chat_dir = resolve_chat_dir(cfg)
    if not (chat_dir / ".zhiji").is_dir():
        return []
    store = ChatStore(chat_dir)
    since = ""
    if not all_history and _state_file(cfg).exists():
        since = json.loads(_state_file(cfg).read_text(encoding="utf-8")).get("last_reviewed", "")
    convs = [store.load(c["id"]) for c in store.list() if c["updated"] > since]
    return [c for c in convs if any(m["role"] == "user" for m in c["messages"])]


def extract_preferences(cfg, llm, conversations: list[dict]) -> list[Preference]:
    if not conversations:
        return []
    body = "\n\n".join(_conversation_text(c) for c in conversations)
    existing = prefs_path(cfg).read_text(encoding="utf-8") if prefs_path(cfg).exists() else "（还没有）"
    user = f"【已经记录的偏好（不要重复）】\n{existing}\n\n【历史对话】\n{body}"
    return llm.chat_json(PREFS_SYSTEM, user, PreferenceList).items


def save_preferences(cfg, prefs: list[Preference], conversations: list[dict] | None = None) -> Path:
    """Append confirmed preferences to 决策偏好.md, grouped by domain; identical lines are skipped."""
    path = prefs_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.exists() else PREFS_HEADER
    for p in prefs:
        line = f"- {p.preference}（依据：{p.evidence}；把握：{p.confidence}）"
        if p.preference in text:
            continue
        head = f"\n## {p.domain}\n"
        if head in text:
            i = text.index(head) + len(head)
            nxt = text.find("\n## ", i)
            nxt = len(text) if nxt == -1 else nxt
            text = text[:nxt].rstrip("\n") + "\n" + line + "\n" + text[nxt:]
        else:
            text = text.rstrip("\n") + "\n" + head + line + "\n"
    text = re.sub(r"\n> 最后更新：.*\n?$", "\n", text).rstrip("\n") + f"\n\n> 最后更新：{time.strftime('%Y-%m-%d')}\n"
    path.write_text(text, encoding="utf-8")
    if conversations is not None:
        mark_reviewed(cfg, conversations)
    return path


def mark_reviewed(cfg, conversations: list[dict]) -> None:
    if not conversations:
        return
    f = _state_file(cfg)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"last_reviewed": max(c["updated"] for c in conversations)}, ensure_ascii=False),
                 encoding="utf-8")


# ---------------------------------------------------------------------- connect + migrate
def merge_prefs_file(src: Path, dst: Path) -> bool:
    """Bring preferences from another 决策偏好.md (e.g. the demo environment) into dst."""
    if not src.is_file() or src.resolve() == (dst.resolve() if dst.exists() else dst):
        return False
    body = re.sub(r"^---\n.*?\n---\n", "", src.read_text(encoding="utf-8"), count=1, flags=re.S)
    body = re.sub(r"^# 决策偏好\n(>.*\n)*", "", body.lstrip(), count=1).strip()
    body = re.sub(r"\n?> 最后更新：.*$", "", body).strip()
    if not body:
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    text = dst.read_text(encoding="utf-8") if dst.exists() else PREFS_HEADER
    text = text.rstrip("\n") + f"\n\n## 从演示环境迁入（{time.strftime('%Y-%m-%d')}）\n\n" + body + "\n"
    dst.write_text(text, encoding="utf-8")
    src.rename(src.with_name(src.name + ".已迁移"))
    return True


def migrate_records(sources: list[Path], prefs_sources: list[Path], dst_root: Path) -> dict:
    """Move conversations (and reports) from every source folder into dst_root/对话记录 and merge
    preference files into dst_root/决策偏好.md. Nothing is overwritten."""
    from .chatlog import migrate_chats
    total = {"conversations": 0, "reports": 0, "skipped": 0, "prefs": 0}
    dst_chats = dst_root / CHATS_FOLDER
    for src in sources:
        if src.is_dir() and src.resolve() != dst_chats.resolve() and ((src / ".zhiji").is_dir() or (src / ".pca").is_dir()):
            for k, v in migrate_chats(src, dst_chats).items():
                total[k] += v
    for p in prefs_sources:
        total["prefs"] += int(merge_prefs_file(p, dst_root / PREFS_FILE))
    return total


def connect_vault(vault: Path) -> dict:
    """Point this installation at the user's own knowledge base and move the personal records
    collected so far (in the demo environment) into it. Safe to run more than once."""
    from .chatlog import chosen_chat_dir
    from .config import CONFIG_FILE, DEMO_CONFIG, load_config
    vault = vault.expanduser().resolve()
    if not vault.is_dir():
        raise FileNotFoundError(f"找不到这个文件夹：{vault}")
    demo = load_config(DEMO_CONFIG)
    sources = [chosen_chat_dir(demo) or records_root(demo) / CHATS_FOLDER, *legacy_chat_dirs(demo)]
    prefs_sources = [prefs_path(demo)]

    # write / update the config so the knowledge base is used from now on
    if CONFIG_FILE.exists():
        text = CONFIG_FILE.read_text(encoding="utf-8")
        line = f"path = {json.dumps(str(vault), ensure_ascii=False)}"
        if re.search(r"^\[vault\]\s*$", text, re.M):
            sec = re.search(r"^\[vault\]\s*$(.*?)(?=^\[|\Z)", text, re.M | re.S)
            body = sec.group(1)
            body = re.sub(r"^path\s*=.*$", line, body, count=1, flags=re.M) if re.search(r"^path\s*=", body, re.M) else "\n" + line + body
            text = text[:sec.start(1)] + body + text[sec.end(1):]
        else:
            text = text.rstrip("\n") + f"\n\n[vault]\n{line}\n"
        CONFIG_FILE.write_text(text, encoding="utf-8")
    else:
        CONFIG_FILE.write_text(
            "# 由 `zhiji connect` 生成。云端模型等其他设置可以运行 `zhiji setup` 补充。\n\n"
            "[cloud]\npreset = \"none\"\n\n"
            f"[vault]\npath = {json.dumps(str(vault), ensure_ascii=False)}\n", encoding="utf-8")

    cfg = load_config()
    dst_root = records_root(cfg)
    moved = migrate_records(sources, prefs_sources, dst_root)
    moved.update({"vault": str(vault), "records": str(dst_root), "config": str(CONFIG_FILE),
                  "chat_dir_chosen": str(chosen_chat_dir(cfg) or "")})
    return moved
