"""Workbench data layer + endpoints (no model needed)."""
import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from zhiji import workbench as wb
from zhiji.chatlog import ChatStore
from zhiji.config import CloudConfig, Config, LocalConfig, PipelineConfig, VaultConfig
from zhiji.webapp import App, make_handler

from test_web import _req


@pytest.fixture
def cfg(tmp_path):
    v = tmp_path / "vault"
    (v / "private").mkdir(parents=True)
    (v / "关于我.md").write_text("---\ntags: [profile]\n---\n# 关于我\n内向", encoding="utf-8")
    (v / "日记.md").write_text("普通日记", encoding="utf-8")
    (v / "private" / "钱.md").write_text("银行卡 8832", encoding="utf-8")
    (v / "秘密.md").write_text("---\ntags: [private]\n---\n秘密内容", encoding="utf-8")
    data = tmp_path / "data"
    data.mkdir()
    return Config(CloudConfig(), LocalConfig(), VaultConfig(path=str(v)), PipelineConfig(), data)


def test_notes_never_expose_private_content(cfg):
    ns = {n["path"]: n for n in wb.notes(cfg)}
    assert ns["关于我.md"]["kind"] == "profile" and ns["日记.md"]["kind"] == "normal"
    assert ns["private/钱.md"]["kind"] == "private" and ns["秘密.md"]["kind"] == "private"
    assert ns["秘密.md"]["tags"] == []                                   # not even the tags
    assert "内向" in wb.note_content(cfg, "关于我.md")
    for p in ("private/钱.md", "秘密.md"):
        with pytest.raises(PermissionError):
            wb.note_content(cfg, p)
    for p in ("../data/x.md", "/etc/passwd", "不存在.md"):
        with pytest.raises(KeyError):
            wb.note_content(cfg, p)


def test_audit_activity_and_reports(cfg, tmp_path):
    with (cfg.data_dir / "audit.log").open("w", encoding="utf-8") as f:
        import time
        today = time.strftime("%Y-%m-%dT%H:%M:%S")
        f.write(json.dumps({"ts": today, "mode": "hybrid", "remote": True, "sent": {"user": "q"}}) + "\n")
        f.write(json.dumps({"ts": today, "mode": "offline", "sent": None}) + "\n")
        f.write("not json\n")
    rows = wb.read_audit(cfg)
    assert [r["mode"] for r in rows] == ["offline", "hybrid"] and rows[1]["remote"]

    chat = tmp_path / "chats"
    s = ChatStore(chat)
    c = s.create("问题")
    s.append(c, "user", "问题", "notes")
    a = wb.activity(cfg, chat)
    assert a["days"][-1]["questions"] == 1 and a["days"][-1]["cloud"] == 1 and a["active_days"] == 1

    (chat / "报告").mkdir()
    (chat / "报告" / "20261124-101010.md").write_text("- 问题：**我想做副业**\n内容", encoding="utf-8")
    reps = wb.reports(cfg, chat)
    assert reps[0]["question"] == "我想做副业" and reps[0]["src"] == "chat"
    assert "内容" in wb.report_content(cfg, chat, "chat", "20261124-101010.md")
    for src, name in [("chat", "../../vault/关于我.md"), ("evil", "x.md"), ("chat", "x/../y.md")]:
        with pytest.raises(KeyError):
            wb.report_content(cfg, chat, src, name)


def test_settings_hide_api_key(cfg):
    cfg.cloud.api_key = "sk-secret-123"
    s = wb.settings(cfg, None)
    assert "sk-secret" not in json.dumps(s, ensure_ascii=False) and s["cloud"]["api_key"] == "已设置"


def test_workbench_endpoints(cfg):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), None)
    app = App(cfg, httpd.server_address[1])
    httpd.RequestHandlerClass = make_handler(app)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{app.port}"
    try:
        code, html = _req(base + "/workbench")
        assert code == 200 and app.token in html and "知己" in html
        assert _req(base + "/static/md.js")[0] == 200
        assert _req(base + "/api/wb/notes")[0] == 403                              # token required
        code, body = _req(base + "/api/wb/notes", app.token)
        assert code == 200 and len(json.loads(body)) == 4
        code, body = _req(base + "/api/wb/note?path=private/%E9%92%B1.md", app.token)
        assert code == 403 and "8832" not in body
        code, body = _req(base + "/api/wb/overview", app.token)
        assert code == 200 and json.loads(body)["notes"]["private"] == 2
    finally:
        httpd.shutdown()
