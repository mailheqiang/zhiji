"""Chat storage + local web server security checks (no model needed)."""
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from zhiji.chatlog import ChatStore, make_title
from zhiji.config import CloudConfig, Config, LocalConfig, PipelineConfig, VaultConfig
from zhiji.providers.base import normalize_turns
from zhiji.vault import scan_vault
from zhiji.webapp import App, make_handler


# ---------------------------------------------------------------- chat storage
def test_chat_store_roundtrip(tmp_path):
    s = ChatStore(tmp_path)
    c = s.create("我想做副业，有什么建议？/../x")
    s.append(c, "user", "我想做副业", "personal")
    s.append(c, "assistant", "建议 **A**", "personal", {"report": "报告/1.md", "sources": ["a.md"]})
    assert s.load(c["id"])["messages"][1]["meta"]["report"] == "报告/1.md"
    md = (tmp_path / c["md_file"]).read_text(encoding="utf-8")
    assert md.startswith("---\ntags: [zhiji-chat]") and "建议 **A**" in md and "[[报告/1.md]]" in md
    assert "/" not in c["md_file"] and [x["id"] for x in s.list()] == [c["id"]]


def test_chat_store_rejects_bad_ids_and_paths(tmp_path):
    s = ChatStore(tmp_path)
    for bad in ["../x", "a/b", "", "x" * 100]:
        with pytest.raises(KeyError):
            s.load(bad)
    (tmp_path / "secret.md").write_text("x", encoding="utf-8")
    for bad in ["secret.md", "报告/../secret.md", "../../etc/passwd"]:
        with pytest.raises(KeyError):
            s.report_path(bad)


def test_chat_logs_are_not_personal_context(tmp_path):
    s = ChatStore(tmp_path / "AI对话")
    c = s.create("问题")
    s.append(c, "assistant", "AI 的建议", "chat")
    (tmp_path / "关于我.md").write_text("---\ntags: [profile]\n---\n我", encoding="utf-8")
    notes, _ = scan_vault(tmp_path, VaultConfig())
    assert [n.rel for n in notes] == ["关于我.md"]


def test_title_and_turns():
    assert make_title('a/b:c*d?"e<f>g|h') == "a b c d e f g h"
    turns = normalize_turns([{"role": "assistant", "content": "x"}, {"role": "user", "content": "1"},
                             {"role": "user", "content": "2"}, {"role": "assistant", "content": "y"}])
    assert turns == [{"role": "user", "content": "1\n\n2"}]


# ---------------------------------------------------------------- server security
@pytest.fixture
def server(tmp_path):
    cfg = Config(CloudConfig(), LocalConfig(), VaultConfig(path=str(tmp_path)), PipelineConfig(), tmp_path)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), None)
    app = App(cfg, httpd.server_address[1])
    httpd.RequestHandlerClass = make_handler(app)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield app, f"http://127.0.0.1:{app.port}"
    httpd.shutdown()


def _req(url, token=None, method="GET", body=None, headers=None):
    h = dict(headers or {})
    if token:
        h["X-Zhiji-Token"] = token
    data = json.dumps(body).encode() if body is not None else None
    if data:
        h["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h, method=method)) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_page_has_token_and_api_requires_it(server):
    app, base = server
    code, html = _req(base + "/")
    assert code == 200 and app.token in html
    assert _req(base + "/api/conversations")[0] == 403
    assert _req(base + "/api/conversations", token="wrong")[0] == 403
    assert _req(base + "/api/conversations", token=app.token) == (200, "[]")


def test_foreign_origin_and_host_rejected(server):
    app, base = server
    assert _req(base + "/api/conversations", token=app.token, headers={"Origin": "https://evil.example"})[0] == 403
    assert _req(base + "/", headers={"Host": "evil.example"})[0] == 403


def test_send_works_without_choosing_a_folder(server, tmp_path):
    app, base = server
    app._run = lambda *a: None                                   # no model needed for this test
    code, body = _req(base + "/api/send", app.token, "POST", {"text": "hi", "mode": "chat"})
    assert code == 200                                           # default: the user's own knowledge base
    assert list((tmp_path / "个人记录" / "对话记录").glob("*.md"))
    code, body = _req(base + "/api/chat-dir", app.token, "POST", {"path": str(tmp_path / "chats")})
    assert code == 200 and Path(json.loads(body)["chat_dir"]).is_dir()


def test_second_message_rejected_while_first_running(server, tmp_path):
    app, base = server
    _req(base + "/api/chat-dir", app.token, "POST", {"path": str(tmp_path / "chats")})
    gate = threading.Event()
    app._run = lambda job, *a: (setattr(job, "status", "running"), gate.wait())   # simulate a slow answer
    code, body = _req(base + "/api/send", app.token, "POST", {"text": "一", "mode": "chat"})
    cid = json.loads(body)["conversation_id"]
    code2, body2 = _req(base + "/api/send", app.token, "POST", {"conversation_id": cid, "text": "二", "mode": "chat"})
    gate.set()
    assert code == 200 and code2 == 409 and "处理中" in body2


def test_old_hidden_folder_is_migrated(tmp_path):
    (tmp_path / ".pca" / "conversations").mkdir(parents=True)
    (tmp_path / ".pca" / "conversations" / "20261124-174433-7b4050.json").write_text(
        '{"id": "20261124-174433-7b4050", "title": "t", "updated": "x", "messages": []}', encoding="utf-8")
    s = ChatStore(tmp_path)
    assert not (tmp_path / ".pca").exists() and [c["id"] for c in s.list()] == ["20261124-174433-7b4050"]


def test_chat_folder_follows_the_knowledge_base(tmp_path):
    from zhiji.chatlog import resolve_chat_dir
    from zhiji.config import DEMO_DIR
    vault, data = tmp_path / "my_notes", tmp_path / "data"
    vault.mkdir(); data.mkdir()
    mine = Config(CloudConfig(), LocalConfig(), VaultConfig(path=str(vault)), PipelineConfig(), data)
    assert resolve_chat_dir(mine) == vault / "个人记录" / "对话记录"          # own knowledge base by default
    demo = Config(CloudConfig(), LocalConfig(), VaultConfig(path=str(DEMO_DIR / "模拟人生")), PipelineConfig(), data, demo=True)
    assert resolve_chat_dir(demo) == data / "个人记录" / "对话记录"           # demo -> demo environment
    (data / "web.json").write_text(json.dumps({"chat_dir": str(tmp_path / "x")}), encoding="utf-8")
    assert resolve_chat_dir(mine) == tmp_path / "x" == resolve_chat_dir(demo)   # user's choice wins


def test_migrate_chats_from_demo_to_vault(tmp_path):
    from zhiji.chatlog import migrate_chats
    src, dst = ChatStore(tmp_path / "demo"), ChatStore(tmp_path / "vault" / "AI对话")
    a = src.create("我想做副业"); src.append(a, "user", "我想做副业", "personal")
    src.append(a, "assistant", "建议卖资料", "personal", {"report": "报告/1.md"})
    src.report_dir.mkdir(); (src.report_dir / "1.md").write_text("报告", encoding="utf-8")
    clash = dst.create("我想做副业"); (dst.root / a["md_file"]).write_text("已有同名文件", encoding="utf-8")
    m = migrate_chats(src.root, dst.root)
    assert m == {"conversations": 1, "reports": 1, "skipped": 0}
    assert src.list() == [] and len(dst.list()) == 2
    moved = dst.load(a["id"])
    assert moved["md_file"] != a["md_file"] and "建议卖资料" in (dst.root / moved["md_file"]).read_text(encoding="utf-8")
    assert (dst.root / a["md_file"]).read_text(encoding="utf-8") == "已有同名文件"        # nothing overwritten
    assert (dst.report_dir / "1.md").exists()
    assert migrate_chats(src.root, dst.root)["conversations"] == 0                    # idempotent


def test_preferences_are_saved_grouped_and_become_profile(tmp_path):
    from zhiji.records import Preference, prefs_path, save_preferences
    from zhiji.vault import scan_vault
    vault = tmp_path / "v"; vault.mkdir()
    cfg = Config(CloudConfig(), LocalConfig(), VaultConfig(path=str(vault)), PipelineConfig(), tmp_path / "data")
    p1 = Preference(domain="买车", preference="偏实用而不是外观", evidence="2026-11-02「买什么车」：选了空间大的", confidence="高")
    p2 = Preference(domain="买车", preference="看重保值", evidence="同上", confidence="中")
    p3 = Preference(domain="通用决策风格", preference="不愿意借钱做决定", evidence="2026-11-24「买房」", confidence="中")
    save_preferences(cfg, [p1, p2]); save_preferences(cfg, [p3, p1])          # p1 again -> not duplicated
    text = prefs_path(cfg).read_text(encoding="utf-8")
    assert text.count("偏实用而不是外观") == 1 and text.index("看重保值") < text.index("## 通用决策风格")
    notes, _ = scan_vault(vault, cfg.vault)
    assert [n.rel for n in notes if n.is_profile] == ["个人记录/决策偏好.md"]        # part of the profile


def test_connect_vault_moves_demo_records(tmp_path, monkeypatch):
    import zhiji.config as c
    from zhiji.records import Preference, connect_vault, save_preferences
    monkeypatch.setattr(c, "ROOT", tmp_path)
    monkeypatch.setattr(c, "CONFIG_FILE", tmp_path / "config.toml")
    monkeypatch.setattr(c, "MACHINE_FILE", tmp_path / "none.toml")
    demo = c.load_config(c.DEMO_CONFIG)
    from zhiji.chatlog import resolve_chat_dir
    s = ChatStore(resolve_chat_dir(demo)); conv = s.create("买车"); s.append(conv, "user", "我想买车，实用就行", "personal")
    save_preferences(demo, [Preference(domain="买车", preference="偏实用", evidence="「买车」", confidence="高")])
    vault = tmp_path / "我的笔记"; vault.mkdir()
    m = connect_vault(vault)
    assert m["conversations"] == 1 and m["prefs"] == 1
    assert "我的笔记" in (tmp_path / "config.toml").read_text(encoding="utf-8")
    cfg = c.load_config()
    assert not cfg.demo and cfg.vault_path == vault.resolve()
    assert len(ChatStore(vault / "个人记录" / "对话记录").list()) == 1
    assert "偏实用" in (vault / "个人记录" / "决策偏好.md").read_text(encoding="utf-8")
    m2 = connect_vault(vault)                                                   # safe to run again
    assert m2["conversations"] == 0 and m2["prefs"] == 0
