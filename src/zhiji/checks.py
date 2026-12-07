"""Health checks shared by `zhiji doctor` and the workbench."""
from __future__ import annotations

import time

from .config import CONFIG_FILE, Config


def run_checks(cfg: Config, cloud: bool = True) -> list[dict]:
    """Each check: {"name", "status": ok|warn|fail, "detail", "hint"}."""
    from .knowledge import index_file, index_is_stale
    from .pipeline import call_with_deadline
    from .providers import ProviderError, make_cloud_chat, make_embedder, make_local_chat
    from .vault import scan_vault

    out: list[dict] = []

    def add(name, status, detail, hint=""):
        out.append({"name": name, "status": status, "detail": detail, "hint": hint})

    if cfg.demo:
        add("模式", "warn", "演示模式：还没有 config.toml，正在使用自带的演示数据「模拟人生」（虚构人物）",
            "运行 `uv run zhiji setup` 配置自己的模型和笔记。")
    else:
        add("配置文件", "ok", str(CONFIG_FILE))

    try:
        notes, private = scan_vault(cfg.vault_path, cfg.vault)
        prof = sum(n.is_profile for n in notes)
        add("笔记", "ok" if prof else "warn",
            f"{cfg.vault_path}（{len(notes)} 篇可用，其中画像 {prof} 篇；私密已排除 {len(private)} 篇）",
            "" if prof else f"给描述你自己的笔记加上 `tags: [{cfg.vault.profile_tag}]`，效果会好很多。")
    except FileNotFoundError as e:
        add("笔记", "fail", str(e), "检查 config.toml 中 [vault] path。")

    try:
        emb = make_embedder(cfg.local)
        dim = len(emb.embed(["测试"])[0])
        add("本地向量模型", "ok", f"{emb.label}（{dim} 维）")
    except Exception as e:
        add("本地向量模型", "fail", str(e), "运行 `uv run zhiji install-models` 检查本地模型；确认 Ollama 已打开。")

    local = None
    try:
        local = make_local_chat(cfg.local)
        t0 = time.time()
        reply = local.chat("你是测试助手。", "只回复两个字：正常")
        add("本地对话模型", "ok", f"{local.label}（回复：{reply.strip()[:20]}，{time.time() - t0:.0f}s）")
    except Exception as e:
        local = None
        add("本地对话模型", "fail", str(e), "运行 `uv run zhiji install-models` 检查本地模型；确认 Ollama 已打开。")

    if cfg.cloud.type == "none":
        add("云端", "warn", "未配置（preset = none），由本地模型代替云端。")
    elif not cloud:
        add("云端", "warn", f"已跳过检查（{cfg.cloud.preset} · {cfg.cloud.model}）")
    elif local is not None:
        try:
            model, _ = make_cloud_chat(cfg.cloud, local)
            t0 = time.time()
            reply = call_with_deadline(lambda: model.chat("You are a connectivity test.", "Reply with exactly: OK"), 120)
            secs = time.time() - t0
            add("云端", "ok" if secs <= 30 else "warn", f"{model.label}（回复：{reply.strip()[:20]}，{secs:.0f}s）",
                "" if secs <= 30 else "云端响应很慢，可能是网络 / VPN 导致；超过 timeout 会自动改用本地模型。")
        except (ProviderError, TimeoutError) as e:
            add("云端", "fail", f"调用失败：{e}", "检查 config.toml 中的 preset / model / api_key。")

    if not index_file(cfg).exists():
        add("索引", "warn", "还没有建立索引", "运行 `uv run zhiji index`，或在工作台点「重新索引」。")
    elif index_is_stale(cfg):
        add("索引", "warn", "笔记在建索引之后有修改", "运行 `uv run zhiji index`，或在工作台点「重新索引」。")
    else:
        add("索引", "ok", "最新")
    return out
