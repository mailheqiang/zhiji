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
    assert code == 200                                           # default folder: data/对话记录
    assert list((tmp_path / "对话记录").glob("*.md"))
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


def test_default_chat_dir_needs_no_setup(tmp_path):
    from zhiji.chatlog import resolve_chat_dir
    cfg = Config(CloudConfig(), LocalConfig(), VaultConfig(path=str(tmp_path)), PipelineConfig(), tmp_path)
    assert resolve_chat_dir(cfg) == tmp_path / "对话记录"
    (tmp_path / "web.json").write_text(json.dumps({"chat_dir": str(tmp_path / "x")}), encoding="utf-8")
    assert resolve_chat_dir(cfg) == tmp_path / "x"
