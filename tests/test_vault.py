"""Offline tests (no model needed): privacy filtering, profile detection, chunking, JSON parsing."""
from pathlib import Path

import pytest

from zhiji.config import VaultConfig
from zhiji.providers.base import extract_json, strip_think
from zhiji.vault import Note, chunk_note, parse_tags, scan_vault


def write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


@pytest.mark.parametrize("text,expected", [
    ("---\ntags: [profile, a]\n---\nbody", {"profile", "a"}),
    ("---\ntags:\n  - private\n  - b\n---\nbody", {"private", "b"}),
    ("---\ntags: profile\n---\nbody", {"profile"}),
    ("no frontmatter but #private inline", {"private"}),
    ("url http://x.com/#anchor is not a tag", set()),
])
def test_parse_tags(text, expected):
    assert parse_tags(text) == expected


def test_private_notes_never_returned(tmp_path):
    write(tmp_path, "关于我.md", "---\ntags: [profile]\n---\n# 关于我\n内容")
    write(tmp_path, "private/财务.md", "# 财务\n银行卡")
    write(tmp_path, "日记/a.md", "---\ntags: [private]\n---\n秘密")
    write(tmp_path, "日记/b.md", "今天 #private 的事")
    write(tmp_path, "日记/c.md", "普通日记")
    write(tmp_path, ".obsidian/x.md", "配置")
    notes, private = scan_vault(tmp_path, VaultConfig())
    names = {n.rel for n in notes}
    assert names == {"关于我.md", str(Path("日记/c.md"))}
    assert len(private) == 3
    assert not any("银行卡" in n.text or "秘密" in n.text for n in notes)


def test_profile_detection(tmp_path):
    write(tmp_path, "_profile/技能.md", "# 技能\n写作")
    write(tmp_path, "tagged.md", "---\ntags: [profile]\n---\nx")
    write(tmp_path, "other.md", "y")
    notes, _ = scan_vault(tmp_path, VaultConfig())
    assert {n.rel: n.is_profile for n in notes} == {
        str(Path("_profile/技能.md")): True, "other.md": False, "tagged.md": True}


def test_chunking_by_heading_and_length():
    long = "\n\n".join("段落" * 200 for _ in range(5))
    note = Note("n.md", f"---\ntags: [profile]\n---\n# 标题\n## 一\nA\n## 二\n{long}", {"profile"}, True)
    chunks = chunk_note(note)
    assert chunks[0]["heading"] == "标题 > 一" and chunks[0]["text"] == "A"
    assert all(len(c["text"]) <= 1300 for c in chunks)
    assert all(c["profile"] for c in chunks)


def test_big_table_without_blank_lines_is_split_with_header():
    rows = "\n".join(f"|别名{i}|功能{i}|" for i in range(3000))
    note = Note("t.md", f"# 表\n|别名|功能|\n|--|--|\n{rows}\n" + "x" * 5000, set(), False)
    chunks = chunk_note(note)
    assert len(chunks) > 20 and all(len(c["text"]) <= 1300 for c in chunks)
    table_chunks = [c for c in chunks if "别名" in c["text"]]
    assert all(c["text"].startswith("|别名|功能|\n|--|--|") for c in table_chunks)
    joined = "".join(c["text"] for c in chunks)
    assert "|别名2999|功能2999|" in joined and "|别名0|功能0|" in joined     # nothing lost


def test_extract_json_lenient():
    raw = '<think>hmm</think>好的：\n```json\n{"a": [1, 2]}\n```'
    assert extract_json(raw) == '{"a": [1, 2]}'
    assert strip_think("<think>x</think> hi") == "hi"


def test_machine_overrides_merge(tmp_path, monkeypatch):
    import zhiji.config as c
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text('[cloud]\npreset = "none"\n[vault]\npath = "v"\n[local]\nchat_model = "qwen3:8b"\nnum_ctx = 8192\n', encoding="utf-8")
    machine = tmp_path / "machine.toml"
    monkeypatch.setattr(c, "MACHINE_FILE", machine)
    assert c.load_config(cfg_file).local.chat_model == "qwen3:8b"           # no override file
    machine.write_text('[local]\nchat_model = "qwen3:4b"\n', encoding="utf-8")
    loaded = c.load_config(cfg_file)
    assert loaded.local.chat_model == "qwen3:4b" and loaded.local.num_ctx == 8192   # merged, not replaced


def test_api_key_file(tmp_path, monkeypatch):
    import zhiji.config as c
    monkeypatch.setattr(c, "ROOT", tmp_path)
    monkeypatch.setattr(c, "MACHINE_FILE", tmp_path / "none.toml")
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / "k").write_text("sk-test-123\n", encoding="utf-8")
    cfg = tmp_path / "config.toml"
    cfg.write_text('[cloud]\npreset = "deepseek"\nmodel = "m"\napi_key_file = "secrets/k"\n[vault]\npath = "v"\n', encoding="utf-8")
    assert c.load_config(cfg).cloud.api_key == "sk-test-123"
    cfg.write_text('[cloud]\npreset = "deepseek"\nmodel = "m"\napi_key_file = "secrets/missing"\n[vault]\npath = "v"\n', encoding="utf-8")
    with pytest.raises(c.ConfigError, match="密钥文件"):
        c.load_config(cfg)


def test_demo_mode_without_config(tmp_path, monkeypatch):
    """A fresh download with no config.toml runs on the bundled demo data."""
    import zhiji.config as c
    monkeypatch.setattr(c, "CONFIG_FILE", tmp_path / "config.toml")      # does not exist
    monkeypatch.setattr(c, "ROOT", tmp_path)
    monkeypatch.setattr(c, "MACHINE_FILE", tmp_path / "none.toml")
    monkeypatch.delenv("ZHIJI_CONFIG", raising=False)
    monkeypatch.delenv("PCA_CONFIG", raising=False)
    cfg = c.load_config()
    assert cfg.demo and cfg.cloud.type == "none"
    assert cfg.vault_path == c.PKG_ROOT / "demo" / "模拟人生" and (cfg.vault_path / "关于我.md").exists()
    notes, private = scan_vault(cfg.vault_path, cfg.vault)
    assert sum(n.is_profile for n in notes) == 5 and len(private) == 1
    (tmp_path / "config.toml").write_text('[cloud]\npreset = "none"\n[vault]\npath = "v"\n', encoding="utf-8")
    assert not c.load_config().demo                                       # a real config wins


def test_forced_demo_ignores_personal_config(tmp_path, monkeypatch):
    """ZHIJI_DEMO=1 (zhiji --demo): show the demo to others without touching the owner's notes."""
    import zhiji.config as c
    (tmp_path / "config.toml").write_text('[cloud]\npreset = "none"\n[vault]\npath = "/my/private/notes"\n', encoding="utf-8")
    machine = tmp_path / "machine.toml"
    machine.write_text(f'data_dir = "{tmp_path / "mine"}"\n[vault]\npath = "/my/other/notes"\n[local]\nchat_model = "qwen3:4b"\n', encoding="utf-8")
    monkeypatch.setattr(c, "CONFIG_FILE", tmp_path / "config.toml")
    monkeypatch.setattr(c, "ROOT", tmp_path)
    monkeypatch.setattr(c, "MACHINE_FILE", machine)
    assert not c.load_config().demo                                       # normally: the personal config
    monkeypatch.setenv("ZHIJI_DEMO", "1")
    cfg = c.load_config()
    assert cfg.demo and cfg.cloud.type == "none"
    assert cfg.vault_path == c.PKG_ROOT / "demo" / "模拟人生"              # not the config, not the machine file
    assert cfg.data_dir == tmp_path / "data" / "demo"                     # demo data kept apart from mine
    assert cfg.local.chat_model == "qwen3:4b"                             # this computer's model choice still applies
