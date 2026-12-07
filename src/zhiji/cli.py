"""Command line: zhiji setup | install-models | doctor | index | ask | chat"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__
from .config import CONFIG_FILE, PRESETS, ROOT, ConfigError, load_config

GREEN, YELLOW, RED, CYAN, RESET = "\033[32m", "\033[33m", "\033[31m", "\033[36m", "\033[0m"
if os.name == "nt" or not sys.stdout.isatty():
    GREEN = YELLOW = RED = CYAN = RESET = ""


def ok(msg: str) -> None: print(f"  {GREEN}✔{RESET} {msg}")
def warn(msg: str) -> None: print(f"  {YELLOW}!{RESET} {msg}")
def bad(msg: str) -> None: print(f"  {RED}✘{RESET} {msg}")


def _toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)   # JSON string escapes are valid TOML basic strings


def _ask(prompt: str, default: str = "") -> str:
    v = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip()
    return v or default


def _yes(prompt: str, default: bool = True) -> bool:
    v = input(f"{prompt} {'[Y/n]' if default else '[y/N]'}: ").strip().lower()
    return default if not v else v.startswith("y")


# ---------------------------------------------------------------------- setup
def cmd_setup(_args) -> int:
    print(f"\n{CYAN}知己 Zhiji · 配置向导{RESET}")
    print("只需要回答 3 个问题：用哪个大模型、它的 key、你的笔记在哪。\n")
    if CONFIG_FILE.exists():
        if not _yes(f"已存在 {CONFIG_FILE.name}，要重新配置吗？（旧文件会备份为 config.toml.bak）", False):
            return 0
        shutil.copy2(CONFIG_FILE, CONFIG_FILE.with_suffix(".toml.bak"))

    names = list(PRESETS)
    print("1) 选择云端大模型（负责广泛地出主意，只会收到你的问题本身）：")
    for i, n in enumerate(names, 1):
        print(f"   {i:>2}. {PRESETS[n]['label']}")
    while True:
        choice = _ask("   输入编号", str(names.index("none") + 1))
        if choice.isdigit() and 1 <= int(choice) <= len(names):
            preset = names[int(choice) - 1]
            break
        print("   请输入列表中的编号。")

    base_url = model = api_key = ""
    if preset != "none":
        if preset == "custom":
            base_url = _ask("   接口地址 base_url（例如 https://your-gateway/v1）")
        model = ""
        while not model:
            model = _ask("   模型名（在服务商控制台的模型列表里可以找到）")
        print("\n2) API key（输入时不会显示；也可以留空，改用环境变量 ZHIJI_CLOUD_API_KEY）")
        api_key = getpass.getpass("   API key: ").strip()
    else:
        print("\n2) 已选择不使用云端，跳过 API key。")

    print("\n3) 你的笔记文件夹（Markdown / Obsidian 仓库）。直接回车先用自带的演示数据「模拟人生」。")
    while True:
        vault = _ask("   路径", "demo/模拟人生")
        p = Path(os.path.expanduser(vault))
        p = p if p.is_absolute() else ROOT / p
        if p.is_dir():
            n = len(list(p.rglob("*.md")))
            print(f"   找到 {n} 个 Markdown 文件（私密笔记会自动排除，不会被读取）。")
            break
        print(f"   找不到文件夹：{p}")

    lines = [
        "# 知己 Zhiji 配置文件（由 `zhiji setup` 生成，可手动修改）",
        "# API key 不写在这里，而是单独存放在 secrets/cloud_api_key（已被 .gitignore 排除）。",
        "",
        "[cloud]",
        f"preset = {_toml_str(preset)}",
    ]
    if base_url:
        lines.append(f"base_url = {_toml_str(base_url)}")
    if preset != "none":
        lines.append(f"model = {_toml_str(model)}")
        if api_key:
            secrets = ROOT / "secrets"
            secrets.mkdir(exist_ok=True)
            key_file = secrets / "cloud_api_key"
            key_file.write_text(api_key + "\n", encoding="utf-8")
            try:
                os.chmod(secrets, 0o700)
                os.chmod(key_file, 0o600)
            except OSError:
                pass
            lines.append('api_key_file = "secrets/cloud_api_key"   # key 单独存放，secrets/ 不会被提交')
    lines += ["", "[vault]", f"path = {_toml_str(vault)}", "",
              "# 本地模型、检索和流程参数都有默认值，需要时参考 config.example.toml 添加。", ""]
    CONFIG_FILE.write_text("\n".join(lines), encoding="utf-8")
    try:
        os.chmod(CONFIG_FILE, 0o600)
    except OSError:
        pass
    print(f"\n{GREEN}已保存 {CONFIG_FILE}{RESET}")
    _offer_chat_migration()
    return 0


def _offer_chat_migration() -> None:
    """After leaving demo mode: offer to move the demo personal records into the knowledge base."""
    from .chatlog import ChatStore, chosen_chat_dir
    from .config import DEMO_CONFIG
    from .records import CHATS_FOLDER, legacy_chat_dirs, migrate_records, prefs_path, records_root
    try:
        demo, cfg = load_config(DEMO_CONFIG), load_config()
    except ConfigError:
        return
    dst = records_root(cfg)
    sources = [chosen_chat_dir(demo) or records_root(demo) / CHATS_FOLDER, *legacy_chat_dirs(demo)]
    n = sum(len(ChatStore(d).list()) for d in sources
            if (d / ".zhiji").is_dir() and d.resolve() != (dst / CHATS_FOLDER).resolve())
    has_prefs = prefs_path(demo).is_file() and prefs_path(demo).resolve() != prefs_path(cfg).resolve()
    if (n or has_prefs) and _yes(f"\n演示环境里有 {n} 段对话{'和决策偏好' if has_prefs else ''}。要迁移到你的知识库 {dst} 吗？"):
        m = migrate_records(sources, [prefs_path(demo)], dst)
        ok(f"已迁移 {m['conversations']} 段对话、{m['reports']} 份报告" + ("、决策偏好" if m["prefs"] else "")
           + (f"，跳过 {m['skipped']} 个重名项" if m["skipped"] else ""))


# ------------------------------------------------------------- install-models
def cmd_install_models(_args) -> int:
    cfg = load_config()
    c = cfg.local
    print(f"\n{CYAN}本地模型{RESET}：对话 {c.chat_model}，向量 {c.embed_model}")
    if c.type != "ollama":
        warn(f"local.type = {c.type}：请确认你的本地服务（{c.base_url}）已经加载了这两个模型。")
        return 0

    from .providers.base import ProviderError, get_json
    while True:
        if shutil.which("ollama") is None and not _ollama_up(get_json, c.base_url):
            warn("没有找到 Ollama（本地运行模型的工具，免费）。")
            print("    下载地址：https://ollama.com/download  安装后它会在后台自动运行。")
            if input("    装好后按回车继续，输入 s 跳过：").strip().lower() == "s":
                warn("已跳过。没有本地模型时无法建立索引和使用个性化功能。")
                return 0
            continue
        if not _ollama_up(get_json, c.base_url):
            warn(f"Ollama 已安装但没有运行（{c.base_url} 无法连接）。请打开 Ollama 应用。")
            if input("    打开后按回车继续，输入 s 跳过：").strip().lower() == "s":
                return 0
            continue
        break

    have = {m["name"] for m in get_json(c.base_url.rstrip("/") + "/api/tags").get("models", [])}
    have |= {n.removesuffix(":latest") for n in have}
    missing = [m for m in (c.chat_model, c.embed_model) if m not in have]
    if not missing:
        ok("本地模型已就绪。")
        return 0
    print(f"  需要下载：{', '.join(missing)}（qwen3:8b 约 5.2GB，bge-m3 约 1.2GB）")
    if not _yes("  现在下载？"):
        return 0
    if shutil.which("ollama") is None:
        bad("找不到 ollama 命令，请在终端执行：ollama pull " + " ".join(missing))
        return 1
    for m in missing:
        rc = subprocess.run(["ollama", "pull", m]).returncode
        if rc != 0:
            bad(f"下载 {m} 失败（退出码 {rc}）。")
            print("    如果报错包含 'non-public 198.18.x.x'，说明 VPN/代理开着 TUN（增强）模式，"
                  "请临时关闭后重试。")
            return 1
    ok("本地模型下载完成。")
    return 0


def _ollama_up(get_json, base_url: str) -> bool:
    try:
        get_json(base_url.rstrip("/") + "/api/version", timeout=3)
        return True
    except Exception:
        return False


# --------------------------------------------------------------------- doctor
def cmd_doctor(args) -> int:
    print(f"\n{CYAN}知己 Zhiji 自检{RESET}（v{__version__}）")
    try:
        cfg = load_config()
    except ConfigError as e:
        bad(str(e))
        return 1
    from .checks import run_checks
    results = run_checks(cfg, cloud=not args.skip_cloud)
    for c in results:
        {"ok": ok, "warn": warn, "fail": bad}[c["status"]](f"{c['name']}：{c['detail']}")
        if c["hint"]:
            print(f"      → {c['hint']}")
    failed = any(c["status"] == "fail" for c in results)
    print(f"\n{'❌ 有问题需要处理。' if failed else '✅ 一切正常。双击 chat.command（聊天）或 workbench.command（工作台）开始使用。'}")
    return 1 if failed else 0


# ---------------------------------------------------------------------- index
def cmd_index(_args) -> int:
    cfg = load_config()
    from .knowledge import build_index
    from .providers import make_embedder
    print(f"正在索引：{cfg.vault_path}")
    s = build_index(cfg, make_embedder(cfg.local))
    ok(f"{s['notes']} 篇笔记（画像 {s['profile_notes']} 篇）→ {s['chunks']} 个片段，用时 {s['seconds']:.1f}s")
    ok(f"私密笔记未被索引：{len(s['private_skipped'])} 篇")
    if s["profile_notes"] == 0:
        warn(f"没有画像笔记。给描述你自己的笔记加上 `tags: [{cfg.vault.profile_tag}]` 效果会更好。")
    return 0


# ---------------------------------------------------------------------- chats
def cmd_chats_where(_args) -> int:
    cfg = load_config()
    from .chatlog import chosen_chat_dir, resolve_chat_dir
    from .records import prefs_path, uses_demo_vault
    where = resolve_chat_dir(cfg)
    if chosen_chat_dir(cfg):
        why = "你在聊天页面里选择的文件夹"
    elif uses_demo_vault(cfg):
        why = "演示环境（还没有指定自己的知识库）"
    else:
        why = "你的知识库里的「个人记录」（默认）"
    print(f"对话记录保存在：{where}\n原因：{why}\n决策偏好：{prefs_path(cfg)}{'' if prefs_path(cfg).exists() else '（还没有，运行 zhiji prefs 提炼）'}")
    return 0


def cmd_chats_migrate(args) -> int:
    cfg = load_config()
    from .chatlog import ChatStore, migrate_chats, resolve_chat_dir
    from .config import DEMO_CONFIG
    src = Path(os.path.expanduser(args.source)) if args.source else resolve_chat_dir(load_config(DEMO_CONFIG))
    dst = Path(os.path.expanduser(args.target)) if args.target else resolve_chat_dir(cfg)
    if src.resolve() == dst.resolve():
        warn("来源和目标是同一个文件夹，不需要迁移。")
        return 0
    n = len(ChatStore(src).list()) if (src / ".zhiji").is_dir() or (src / ".pca").is_dir() else 0
    if not n:
        warn(f"{src} 里没有对话。")
        return 0
    if not _yes(f"把 {src} 里的 {n} 段对话迁移到 {dst}？"):
        return 0
    m = migrate_chats(src, dst)
    ok(f"已迁移 {m['conversations']} 段对话、{m['reports']} 份报告" + (f"，跳过 {m['skipped']} 个重名项" if m["skipped"] else ""))
    return 0


# ---------------------------------------------------------------------- connect / prefs
def cmd_connect(args) -> int:
    """Use my own knowledge base from now on, and bring the personal records along."""
    from .records import connect_vault
    vault = Path(os.path.expanduser(args.vault))
    if not args.yes and not _yes(f"以后使用 {vault} 作为你的知识库，并把演示环境里的个人记录（对话、决策偏好）迁移过去？"):
        return 0
    m = connect_vault(vault)
    ok(f"已接入知识库：{m['vault']}")
    ok(f"个人记录：{m['records']}（迁入 {m['conversations']} 段对话、{m['reports']} 份报告"
       + ("、决策偏好" if m["prefs"] else "") + (f"，跳过 {m['skipped']} 个重名项" if m["skipped"] else "") + "）")
    if m["chat_dir_chosen"]:
        warn(f"注意：你在聊天页面里选过对话文件夹 {m['chat_dir_chosen']}，新对话仍会存到那里。")
    print("更新索引……")
    cmd_index(None)
    return 0


def cmd_prefs(args) -> int:
    """Distil decision preferences from past conversations; save the ones the user confirms."""
    cfg = load_config()
    from .providers import make_local_chat
    from .records import conversations_to_review, extract_preferences, mark_reviewed, prefs_path, save_preferences
    convs = conversations_to_review(cfg, all_history=args.all)
    if not convs:
        ok("没有新的对话需要提炼。" + ("" if args.all else "（加 --all 可以重新看全部对话）"))
        return 0
    print(f"用本地模型阅读 {len(convs)} 段对话，提炼你的决策偏好（不联网）……")
    prefs = extract_preferences(cfg, make_local_chat(cfg.local), convs)
    if not prefs:
        ok("这些对话里还看不出稳定的偏好。")
        mark_reviewed(cfg, convs)
        return 0
    for n, p in enumerate(prefs, 1):
        print(f"  {n}. 【{p.domain}】{p.preference}\n     依据：{p.evidence}（把握：{p.confidence}）")
    if args.yes:
        chosen = prefs
    else:
        v = input("写入哪些？回车 = 全部，输入编号如 1 3，n = 都不要：").strip().lower()
        if v == "n":
            mark_reviewed(cfg, convs)
            return 0
        chosen = prefs if not v else [prefs[int(x) - 1] for x in re.split(r"[,\s，]+", v) if x.isdigit() and 0 < int(x) <= len(prefs)]
    path = save_preferences(cfg, chosen, convs)
    ok(f"已写入 {len(chosen)} 条：{path}（带画像标签，以后每次提问都会参考）")
    cmd_index(None)
    return 0


# ------------------------------------------------------------------ ask / chat
def _run(agent, cfg, question: str, offline: bool) -> None:
    from .chatlog import resolve_chat_dir
    from .report import write_hybrid, write_offline
    out = resolve_chat_dir(cfg) / "报告"          # same place as the chat page's reports
    if offline:
        answer, sources = agent.offline(question)
        print(f"\n{answer}\n")
        print(f"（离线回答，使用笔记：{', '.join(sources)}）")
        print(f"报告：{write_offline(cfg, question, answer, sources, out_dir=out)}")
    else:
        r = agent.hybrid(question)
        print(f"\n{r.summary}\n")
        print(f"完整报告（含对照和隐私审计）：{write_hybrid(cfg, r, out_dir=out)}")


def cmd_ask(args) -> int:
    cfg = load_config()
    from .pipeline import Agent
    _run(Agent(cfg), cfg, args.question, args.offline)
    return 0


def cmd_chat(_args) -> int:
    cfg = load_config()
    from .knowledge import index_file, index_is_stale
    from .pipeline import Agent
    agent = Agent(cfg)
    if not index_file(cfg).exists() or index_is_stale(cfg):
        print("笔记有更新，先建立索引……")
        cmd_index(None)
    print(f"\n{CYAN}知己 Zhiji{RESET}  云端：{agent.cloud.label if agent.cloud_is_remote else '未配置（本地代替）'}")
    print("直接输入问题 = 混合模式（云端出主意 + 本地结合你的笔记）")
    print("/offline 问题 = 离线模式（完全不联网）   /index = 重新索引   /quit = 退出\n")
    while True:
        try:
            line = input(f"{CYAN}你>{RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue
        if line in ("/quit", "/exit", "/q"):
            return 0
        if line == "/index":
            cmd_index(None)
            continue
        offline = line.startswith("/offline")
        question = line.removeprefix("/offline").strip()
        if not question:
            continue
        try:
            _run(agent, cfg, question, offline)
        except Exception as e:   # keep the session alive
            bad(f"出错了：{e}")


def cmd_web(args) -> int:
    cfg = load_config()
    from .webapp import serve
    serve(cfg, port=args.port, open_page="none" if args.no_browser else args.open, app_window=args.window)
    return 0


def cmd_workbench(args) -> int:
    cfg = load_config()
    from .webapp import serve
    serve(cfg, port=args.port, open_page="workbench", app_window=not args.browser)
    return 0


# ----------------------------------------------------------------------- main
def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="zhiji", description="知己 Zhiji")
    ap.add_argument("--version", action="version", version=f"zhiji {__version__}")
    ap.add_argument("--demo", action="store_true",
                    help="只用自带的演示数据「模拟人生」，不读你的配置和笔记（给别人演示时用），例如 zhiji --demo web")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup", help="配置向导：大模型 + key + 笔记文件夹").set_defaults(fn=cmd_setup)
    sub.add_parser("install-models", help="检查并下载本地模型").set_defaults(fn=cmd_install_models)
    d = sub.add_parser("doctor", help="自检")
    d.add_argument("--skip-cloud", action="store_true", help="不调用云端（不产生费用）")
    d.set_defaults(fn=cmd_doctor)
    sub.add_parser("index", help="为笔记建立索引").set_defaults(fn=cmd_index)
    a = sub.add_parser("ask", help="提一个问题")
    a.add_argument("question")
    a.add_argument("--offline", action="store_true", help="离线模式：不联网")
    a.set_defaults(fn=cmd_ask)
    sub.add_parser("chat", help="交互模式（终端）").set_defaults(fn=cmd_chat)
    cn = sub.add_parser("connect", help="接入自己的知识库，并把演示环境里的个人记录迁移过去")
    cn.add_argument("vault", help="你的知识库（笔记文件夹 / Obsidian 仓库）路径")
    cn.add_argument("--yes", action="store_true", help="不再询问（给 AI 助手代为执行时用）")
    cn.set_defaults(fn=cmd_connect)
    pf = sub.add_parser("prefs", help="从对话记录里提炼决策偏好（确认后写入画像）")
    pf.add_argument("--all", action="store_true", help="重新看全部对话，而不只是上次之后的新对话")
    pf.add_argument("--yes", action="store_true", help="全部写入，不再询问")
    pf.set_defaults(fn=cmd_prefs)
    ch = sub.add_parser("chats", help="对话记录：查看保存位置、迁移")
    chs = ch.add_subparsers(dest="ccmd", required=True)
    chs.add_parser("where", help="对话记录保存在哪里").set_defaults(fn=cmd_chats_where)
    cm = chs.add_parser("migrate", help="迁移对话记录（默认：演示环境 → 当前位置）")
    cm.add_argument("--from", dest="source", help="来源文件夹（默认：演示环境）")
    cm.add_argument("--to", dest="target", help="目标文件夹（默认：当前保存位置）")
    cm.set_defaults(fn=cmd_chats_migrate)
    w = sub.add_parser("web", help="聊天页面 / 工作台（浏览器）")
    w.add_argument("--port", type=int, default=8765)
    w.add_argument("--open", choices=["chat", "workbench", "none"], default="chat", help="启动后打开哪个页面")
    w.add_argument("--window", action="store_true", help="用独立窗口打开（需要 Chrome / Edge）")
    w.add_argument("--no-browser", action="store_true", help="不自动打开（等同 --open none）")
    w.set_defaults(fn=cmd_web)
    wb = sub.add_parser("workbench", help="工作台（独立窗口）")
    wb.add_argument("--port", type=int, default=8765)
    wb.add_argument("--browser", action="store_true", help="在普通浏览器标签页中打开，而不是独立窗口")
    wb.set_defaults(fn=cmd_workbench)
    args = ap.parse_args()
    if args.demo:
        os.environ["ZHIJI_DEMO"] = "1"
    try:
        sys.exit(args.fn(args))
    except ConfigError as e:
        bad(str(e))
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as e:
        from .knowledge import IndexMissing
        from .providers import ProviderError
        if isinstance(e, (IndexMissing, ProviderError, FileNotFoundError)):
            bad(str(e))
            sys.exit(1)
        raise


if __name__ == "__main__":
    main()
