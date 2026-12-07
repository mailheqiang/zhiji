"""Local chat web app: `zhiji web`.

A tiny standard-library HTTP server bound to 127.0.0.1. Every API call must carry a per-session
token (injected into the page), and the Host / Origin headers are checked, so other websites and
other machines cannot use it. Long answers run as background jobs that the page polls."""
from __future__ import annotations

import json
import os
import platform
import secrets
import shutil
import socket
import subprocess
import threading
import time
import traceback
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .chatlog import ChatStore
from .config import Config

WEB = Path(__file__).parent / "web"
PAGE = WEB / "index.html"
WORKBENCH = WEB / "workbench.html"
STATIC = {"/static/md.js": (WEB / "md.js", "text/javascript; charset=utf-8")}


# ---------------------------------------------------------------------- helpers
def pick_folder_dialog(prompt: str = "选择保存聊天记录的文件夹") -> str | None:
    """Native folder picker. Returns a path, or None if cancelled / unavailable."""
    system = platform.system()
    try:
        if system == "Darwin":
            script = ('tell application "System Events"\nactivate\n'
                      f'set f to choose folder with prompt "{prompt}"\nend tell\nPOSIX path of f')
            r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=600)
            return r.stdout.strip() or None if r.returncode == 0 else None
        if system == "Windows":
            ps = ("Add-Type -AssemblyName System.Windows.Forms;"
                  "$f=New-Object System.Windows.Forms.FolderBrowserDialog;"
                  f"$f.Description='{prompt}';"
                  "if($f.ShowDialog() -eq 'OK'){[Console]::OutputEncoding=[Text.Encoding]::UTF8;$f.SelectedPath}")
            r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps],
                               capture_output=True, text=True, encoding="utf-8", timeout=600)
            return r.stdout.strip() or None
        if shutil.which("zenity"):
            r = subprocess.run(["zenity", "--file-selection", "--directory", f"--title={prompt}"],
                               capture_output=True, text=True, timeout=600)
            return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def open_in_file_manager(path: Path) -> None:
    system = platform.system()
    if system == "Darwin":
        subprocess.Popen(["open", str(path)])
    elif system == "Windows":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", str(path)])


def find_app_browser() -> str | None:
    """A Chromium-based browser that supports --app (a window without tabs / address bar)."""
    system = platform.system()
    if system == "Darwin":
        names = ["Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser", "Arc"]
        for base in ("/Applications", os.path.expanduser("~/Applications")):
            for n in names:
                exe = Path(base) / f"{n}.app" / "Contents" / "MacOS" / n
                if exe.is_file():
                    return str(exe)
        return None
    if system == "Windows":
        roots = [os.environ.get(k, "") for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        rels = [r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe",
                r"BraveSoftware\Brave-Browser\Application\brave.exe"]
        for r in roots:
            for rel in rels:
                exe = Path(r) / rel
                if r and exe.is_file():
                    return str(exe)
        return None
    for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"):
        if shutil.which(n):
            return shutil.which(n)
    return None


def open_app_window(url: str, profile_dir: Path) -> bool:
    """Open `url` as a standalone app window. Falls back to the default browser (returns False)."""
    exe = find_app_browser()
    if exe:
        try:
            profile_dir.mkdir(parents=True, exist_ok=True)
            subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile_dir}", "--window-size=1440,960",
                              "--no-first-run", "--no-default-browser-check"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError:
            pass
    webbrowser.open(url)
    return False


def free_port(preferred: int) -> int:
    for port in (preferred, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("找不到可用端口")


# ---------------------------------------------------------------------- jobs
class BusyError(LookupError):
    """Reported to the page as HTTP 409."""


class Job:
    def __init__(self, conv_id: str):
        self.id = uuid.uuid4().hex[:12]
        self.conv_id = conv_id
        self.status = "queued"
        self.logs: list[str] = []
        self.started = time.time()

    def log(self, msg: str) -> None:
        self.logs.append(msg.strip())

    def as_dict(self) -> dict:
        return {"id": self.id, "conversation_id": self.conv_id, "status": self.status,
                "logs": self.logs[-40:], "elapsed": round(time.time() - self.started)}


# ---------------------------------------------------------------------- app
class App:
    def __init__(self, cfg: Config, port: int):
        self.cfg = cfg
        self.port = port
        self.token = secrets.token_urlsafe(24)
        self.state_file = cfg.data_dir / "web.json"
        self.state = json.loads(self.state_file.read_text(encoding="utf-8")) if self.state_file.exists() else {}
        self.jobs: dict[str, Job] = {}
        self.model_lock = threading.Lock()     # one answer at a time (local models are single-user)
        self.store_lock = threading.Lock()     # serialize conversation file updates
        self._agent = None
        self._agent_error: str | None = None

    # -- state
    @property
    def chat_dir(self) -> Path:
        from .chatlog import default_chat_dir
        d = self.state.get("chat_dir")
        return Path(d) if d else default_chat_dir(self.cfg)   # own knowledge base, or the demo environment

    def set_chat_dir(self, raw: str) -> Path:
        p = Path(os.path.expanduser(raw.strip())).resolve()
        p.mkdir(parents=True, exist_ok=True)
        if not os.access(p, os.W_OK):
            raise PermissionError(f"没有写入权限：{p}")
        self.state["chat_dir"] = str(p)
        self.state_file.write_text(json.dumps(self.state, ensure_ascii=False, indent=1), encoding="utf-8")
        return p

    def store(self) -> ChatStore:
        if not self.chat_dir:
            raise LookupError("还没有选择保存聊天记录的文件夹")
        return ChatStore(self.chat_dir)

    def agent(self):
        if self._agent is None:
            from .pipeline import Agent
            self._agent = Agent(self.cfg, log=lambda m: None)
        return self._agent

    def info(self) -> dict:
        from .knowledge import index_file
        out = {"chat_dir": str(self.chat_dir), "demo": self.cfg.demo,
               "vault": str(self.cfg.vault_path), "index_ready": index_file(self.cfg).exists(),
               "cloud": None, "cloud_remote": False, "local": None, "error": None}
        try:
            a = self.agent()
            out.update(cloud=a.cloud.label, cloud_remote=a.cloud_is_remote, local=a.local.label)
        except Exception as e:
            out["error"] = str(e)
        return out

    def preview(self, question: str) -> dict:
        """What each mode would send / read for this question. Nothing is sent anywhere."""
        from . import prompts
        from .knowledge import IndexMissing, load_index, select_context
        question = question.strip()
        if not question:
            raise ValueError("请输入一个问题")
        try:
            chunks = load_index(self.cfg)
        except IndexMissing as e:
            raise LookupError(str(e)) from None
        agent = self.agent()
        used, warnings = select_context(self.cfg, chunks, agent.embedder, question)
        p = self.cfg.pipeline
        return {
            "cloud_label": agent.cloud.label if agent.cloud_is_remote else None,
            "cloud_payload": {"system": prompts.CLOUD_SYSTEM,
                              "user": f"用户问题：{question}\n\n请给出 {p.n_candidates} 个候选方案。"},
            "local_chunks": [{"source": c["source"], "heading": c["heading"], "text": c["text"],
                              "profile": c["profile"]} for c in used],
            "warnings": warnings,
        }

    # -- jobs
    def start_message(self, conv_id: str | None, mode: str, text: str) -> Job:
        store = self.store()
        if conv_id and any(j.conv_id == conv_id and j.status in ("queued", "running") for j in self.jobs.values()):
            raise BusyError("这个对话的上一条消息还在处理中，请稍等")
        with self.store_lock:
            conv = store.load(conv_id) if conv_id else store.create(text)
            store.append(conv, "user", text, mode)
        job = Job(conv["id"])
        self.jobs[job.id] = job
        threading.Thread(target=self._run, args=(job, store, conv["id"], mode, text), daemon=True).start()
        return job

    def start_reindex(self) -> Job:
        job = Job("")
        self.jobs[job.id] = job

        def run():
            with self.model_lock:
                job.status = "running"
                try:
                    from .knowledge import build_index
                    s = build_index(self.cfg, self.agent().embedder)
                    job.log(f"已索引 {s['notes']} 篇笔记（画像 {s['profile_notes']} 篇），私密笔记 {len(s['private_skipped'])} 篇未读取")
                    job.status = "done"
                except Exception as e:
                    job.log(f"索引失败：{e}")
                    job.status = "error"
        threading.Thread(target=run, daemon=True).start()
        return job

    def _run(self, job: Job, store: ChatStore, conv_id: str, mode: str, text: str) -> None:
        job.log("排队中……" if self.model_lock.locked() else "开始处理……")
        with self.model_lock:
            job.status = "running"
            conv = store.load(conv_id)
            meta: dict = {}
            try:
                agent = self.agent()
                agent.log = job.log
                self._ensure_index(agent, job)
                prior = conv["messages"][:-1]          # everything before the new user message
                if mode == "personal":
                    from .report import write_hybrid
                    r = agent.hybrid(text)
                    report = write_hybrid(self.cfg, r, out_dir=store.report_dir)
                    content = r.summary
                    meta = {"cloud": r.cloud_label, "sources": r.context_sources,
                            "report": report.relative_to(store.root).as_posix(), "warnings": r.warnings}
                elif mode == "notes":
                    job.log("在本地检索你的笔记并回答（不联网）")
                    history = [{"role": m["role"], "content": m["content"]} for m in prior]
                    content, sources = agent.offline(text, history)
                    meta = {"cloud": f"{agent.local.label}（本地）", "sources": sources}
                elif mode == "chat":
                    job.log(f"发送给 {agent.cloud.label}（只包含普通对话模式的消息，不含你的笔记）")
                    # Privacy: only plain-chat turns are sent. Answers from the other modes may
                    # contain personal details and must never be forwarded to the cloud.
                    history = [{"role": m["role"], "content": m["content"]} for m in prior if m.get("mode") == "chat"]
                    content = agent.plain_chat(history + [{"role": "user", "content": text}])
                    meta = {"cloud": agent.cloud.label}
                else:
                    raise ValueError(f"未知模式：{mode}")
                job.status = "done"
            except Exception as e:
                content = f"⚠️ 出错了：{e}"
                meta = {"error": True}
                job.log(f"出错：{e}")
                traceback.print_exc()
                job.status = "error"
            with self.store_lock:
                store.append(store.load(conv_id), "assistant", content, mode, meta)

    def _ensure_index(self, agent, job: Job) -> None:
        from .knowledge import build_index, index_is_stale
        if index_is_stale(self.cfg):
            job.log("笔记有更新，正在重新索引……")
            build_index(self.cfg, agent.embedder)


# ---------------------------------------------------------------------- HTTP
def make_handler(app: App):
    allowed_hosts = {f"127.0.0.1:{app.port}", f"localhost:{app.port}"}
    allowed_origins = {f"http://{h}" for h in allowed_hosts}

    class Handler(BaseHTTPRequestHandler):
        server_version = "zhiji"

        def log_message(self, *args):   # keep the terminal quiet
            pass

        # -- plumbing
        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data, code: int = 200) -> None:
            self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _err(self, code: int, msg: str) -> None:
            self._json({"error": msg}, code)

        def _guard(self, api: bool) -> bool:
            if self.headers.get("Host", "") not in allowed_hosts:          # DNS-rebinding protection
                self._err(403, "forbidden host")
                return False
            origin = self.headers.get("Origin")
            if origin and origin not in allowed_origins:                     # other websites
                self._err(403, "forbidden origin")
                return False
            if api and not secrets.compare_digest(self.headers.get("X-Zhiji-Token", ""), app.token):
                self._err(403, "bad token")
                return False
            return True

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 1_000_000:
                raise ValueError("请求太大")
            return json.loads(self.rfile.read(n) or b"{}")

        # -- routes
        def do_GET(self):
            url = urlparse(self.path)
            if url.path in ("/", "/index.html", "/workbench"):
                if not self._guard(api=False):
                    return
                page = WORKBENCH if url.path == "/workbench" else PAGE
                html = page.read_text(encoding="utf-8").replace("__ZHIJI_TOKEN__", app.token)
                return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            if url.path in STATIC:
                if not self._guard(api=False):
                    return
                f, ctype = STATIC[url.path]
                return self._send(200, f.read_bytes(), ctype)
            if not url.path.startswith("/api/") or not self._guard(api=True):
                return None if url.path.startswith("/api/") else self._err(404, "not found")
            q = parse_qs(url.query)
            try:
                if url.path == "/api/info":
                    return self._json(app.info())
                if url.path == "/api/conversations":
                    return self._json(app.store().list() if app.chat_dir else [])
                if url.path.startswith("/api/conversations/"):
                    return self._json(app.store().load(url.path.rsplit("/", 1)[-1]))
                if url.path.startswith("/api/jobs/"):
                    job = app.jobs.get(url.path.rsplit("/", 1)[-1])
                    return self._json(job.as_dict()) if job else self._err(404, "no such job")
                if url.path == "/api/report":
                    p = app.store().report_path(q.get("path", [""])[0])
                    return self._json({"markdown": p.read_text(encoding="utf-8")})
                # ---- workbench (read-only)
                from . import workbench as wb
                arg = lambda k: q.get(k, [""])[0]
                if url.path == "/api/wb/overview":
                    return self._json(wb.overview(app.cfg, app.chat_dir))
                if url.path == "/api/wb/notes":
                    return self._json(wb.notes(app.cfg))
                if url.path == "/api/wb/note":
                    return self._json({"markdown": wb.note_content(app.cfg, arg("path"))})
                if url.path == "/api/wb/reports":
                    return self._json(wb.reports(app.cfg, app.chat_dir))
                if url.path == "/api/wb/report":
                    return self._json({"markdown": wb.report_content(app.cfg, app.chat_dir, arg("src"), arg("name"))})
                if url.path == "/api/wb/audit":
                    return self._json(wb.read_audit(app.cfg))
                if url.path == "/api/wb/settings":
                    return self._json(wb.settings(app.cfg, app.chat_dir))
            except KeyError:
                return self._err(404, "找不到")
            except PermissionError as e:
                return self._err(403, str(e))
            except LookupError as e:
                return self._err(409, str(e))
            return self._err(404, "not found")

        def do_POST(self):
            url = urlparse(self.path)
            if not self._guard(api=True):
                return
            try:
                body = self._body()
                if url.path == "/api/send":
                    text = (body.get("text") or "").strip()
                    if not text:
                        return self._err(400, "消息为空")
                    job = app.start_message(body.get("conversation_id"), body.get("mode", "personal"), text)
                    return self._json(job.as_dict())
                if url.path == "/api/chat-dir":
                    return self._json({"chat_dir": str(app.set_chat_dir(body.get("path", "")))})
                if url.path == "/api/pick-folder":
                    path = pick_folder_dialog()
                    return self._json({"path": path})
                if url.path == "/api/open-folder":
                    target = {"chat": app.chat_dir, "vault": app.cfg.vault_path,
                              "data": app.cfg.data_dir}.get(body.get("target", "chat"))
                    if target and Path(target).is_dir():
                        open_in_file_manager(Path(target))
                    return self._json({"ok": True})
                if url.path == "/api/wb/preview":
                    return self._json(app.preview(body.get("question", "")))
                if url.path == "/api/wb/checks":
                    from .checks import run_checks
                    with app.model_lock:
                        return self._json(run_checks(app.cfg, cloud=bool(body.get("cloud"))))
                if url.path == "/api/reindex":
                    return self._json(app.start_reindex().as_dict())
            except KeyError:
                return self._err(404, "找不到对话")
            except LookupError as e:
                return self._err(409, str(e))
            except (ValueError, OSError) as e:
                return self._err(400, str(e))
            return self._err(404, "not found")

    return Handler


def serve(cfg: Config, port: int = 8765, open_page: str = "chat", app_window: bool = False) -> None:
    """open_page: chat | workbench | none. app_window: open as a standalone window."""
    port = free_port(port)
    app = App(cfg, port)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    base = f"http://127.0.0.1:{port}"
    print(f"\n知己 Zhiji")
    print(f"  聊天页面：{base}/")
    print(f"  工作台：  {base}/workbench")
    print("只有本机可以访问。关闭此窗口（或按 Ctrl+C）即停止。\n")
    if open_page in ("chat", "workbench"):
        url = base + ("/workbench" if open_page == "workbench" else "/")

        def launch():
            if app_window and not open_app_window(url, cfg.data_dir / "app-window"):
                print("没有找到 Chrome / Edge，已改用默认浏览器打开。")
            elif not app_window:
                webbrowser.open(url)
        threading.Timer(0.8, launch).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
