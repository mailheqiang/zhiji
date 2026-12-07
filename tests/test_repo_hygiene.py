"""This repository is public: make sure no personal paths, names or secrets slip in."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", ".venv", "data", "secrets", "__pycache__", ".pytest_cache", "dist", "build"}
SKIP_FILES = {"config.toml", "config.toml.bak", Path(__file__).name}
PUBLIC_REPO_URL = "github.com/mailheqiang/zhiji"
PATTERNS = {
    "个人绝对路径": re.compile(r"/Users/(?!<|你的用户名)[A-Za-z0-9_.-]+/"),
    "Anthropic key": re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}"),
    "OpenAI 风格 key": re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{24,}"),
    "32 位十六进制 token": re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])"),
    "作者个人信息": re.compile(r"heqiang|mailheqiang|何强", re.I),
}


def _files():
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT)
        if p.is_file() and not (set(rel.parts) & SKIP_DIRS) and p.name not in SKIP_FILES:
            yield p, rel


def test_no_personal_data_or_secrets():
    hits = []
    for p, rel in _files():
        if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf"}:
            hits.append(f"{rel}: 公开仓库不放图片等二进制个人资料（确需请加入白名单）")
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        text = text.replace(PUBLIC_REPO_URL, "")          # the project's own public address is fine
        for name, rx in PATTERNS.items():
            if name == "32 位十六进制 token" and p.name == "uv.lock":
                continue
            m = rx.search(text)
            if m:
                hits.append(f"{rel}: {name} → {m.group(0)[:12]}…")
    assert not hits, "发现可能的个人信息 / 密钥：\n" + "\n".join(hits)
