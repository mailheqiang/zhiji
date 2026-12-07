"""Configuration: the user only needs to set the cloud model (preset/model/key) and the vault path.
Everything else has sensible defaults and can be overridden in config.toml."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

def _env(name: str, default=None):
    """ZHIJI_<name>, falling back to the old PCA_<name> (renamed in v0.1.0)."""
    return os.environ.get(f"ZHIJI_{name}") or os.environ.get(f"PCA_{name}") or default


PKG_ROOT = Path(__file__).resolve().parents[2]          # the downloaded project folder
ROOT = Path(_env("HOME", PKG_ROOT))                      # the instance folder (config.toml, data/)
CONFIG_FILE = Path(_env("CONFIG", ROOT / "config.toml"))
DEMO_DIR = PKG_ROOT / "demo"
DEMO_CONFIG = DEMO_DIR / "config.demo.toml"

# Base URLs for common providers. Most expose an OpenAI-compatible Chat Completions API.
# Model names change often, so the user always fills in `model` themselves.
PRESETS: dict[str, dict[str, str]] = {
    "openai":     {"type": "openai_compatible", "base_url": "https://api.openai.com/v1",  "label": "OpenAI"},
    "anthropic":  {"type": "anthropic",         "base_url": "",                           "label": "Anthropic Claude（官方 SDK）"},
    "gemini":     {"type": "openai_compatible", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "label": "Google Gemini"},
    "deepseek":   {"type": "openai_compatible", "base_url": "https://api.deepseek.com/v1", "label": "DeepSeek"},
    "qwen":       {"type": "openai_compatible", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "label": "通义千问（阿里云百炼）"},
    "moonshot":   {"type": "openai_compatible", "base_url": "https://api.moonshot.cn/v1",  "label": "Kimi（月之暗面）"},
    "zhipu":      {"type": "openai_compatible", "base_url": "https://open.bigmodel.cn/api/paas/v4", "label": "智谱 GLM"},
    "openrouter": {"type": "openai_compatible", "base_url": "https://openrouter.ai/api/v1", "label": "OpenRouter（聚合多家模型）"},
    "custom":     {"type": "openai_compatible", "base_url": "",                           "label": "其他 OpenAI 兼容接口（自建 / 公司内部网关）"},
    "none":       {"type": "none",              "base_url": "",                           "label": "不用云端，全部在本地运行"},
}


class ConfigError(RuntimeError):
    pass


@dataclass
class CloudConfig:
    preset: str = "none"
    type: str = "none"            # openai_compatible | anthropic | none
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    api_key_file: str = ""        # e.g. "secrets/cloud_api_key" - keeps the key out of config.toml
    json_mode: bool = True        # send response_format=json_object when the provider supports it
    timeout: int = 300


@dataclass
class LocalConfig:
    type: str = "ollama"          # ollama | openai_compatible (LM Studio, llama.cpp server, vLLM ...)
    base_url: str = "http://localhost:11434"
    chat_model: str = "qwen3:8b"
    embed_model: str = "bge-m3"
    api_key: str = ""
    api_key_file: str = ""
    num_ctx: int = 16384
    timeout: int = 600


@dataclass
class VaultConfig:
    path: str = "demo/模拟人生"
    private_dirs: list[str] = field(default_factory=lambda: ["private"])
    private_tag: str = "private"
    profile_tag: str = "profile"
    profile_dirs: list[str] = field(default_factory=lambda: ["_profile"])
    ignore_dirs: list[str] = field(default_factory=lambda: ["node_modules", "_attachments", "attachments"])
    # Notes with these tags are not used as personal context (e.g. saved AI chat logs, so the AI's
    # own suggestions are never mistaken for facts about you).
    exclude_tags: list[str] = field(default_factory=lambda: ["zhiji-chat", "pca-chat"])


@dataclass
class PipelineConfig:
    n_candidates: int = 20        # ideas the cloud model generates
    n_supplement: int = 3         # extra ideas the local model adds from your notes
    min_score: int = 14           # out of 20; below this a candidate is not recommended
    top_n: int = 5
    batch: int = 8                # candidates judged per local call
    retrieve_k: int = 6           # non-profile chunks retrieved per question
    profile_char_budget: int = 12000


@dataclass
class Config:
    cloud: CloudConfig
    local: LocalConfig
    vault: VaultConfig
    pipeline: PipelineConfig
    data_dir: Path
    demo: bool = False            # True when running on the bundled demo data (no config.toml yet)

    @property
    def vault_path(self) -> Path:
        p = Path(os.path.expanduser(self.vault.path))
        return p if p.is_absolute() else (ROOT / p)


def _section(raw: dict, name: str, cls):
    data = raw.get(name, {}) or {}
    known = {f for f in cls.__dataclass_fields__}
    unknown = set(data) - known
    if unknown:
        raise ConfigError(f"config.toml [{name}] 中有未知字段：{sorted(unknown)}")
    return cls(**data)


MACHINE_FILE = Path(_env("MACHINE_CONFIG") or (
    Path.home() / ".zhiji-machine.toml" if (Path.home() / ".zhiji-machine.toml").exists()
    or not (Path.home() / ".pca-machine.toml").exists() else Path.home() / ".pca-machine.toml"))


def _machine_overrides() -> dict:
    """Per-computer settings (e.g. a smaller local model on a laptop with less memory).
    Lives in the home folder, NOT in the project folder, so copying the project between
    computers never carries one machine's settings to the other."""
    if not MACHINE_FILE.is_file():
        return {}
    try:
        return tomllib.loads(MACHINE_FILE.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{MACHINE_FILE} 格式错误：{e}") from None


def _read_key(path: str) -> str:
    """Read an API key from a file (relative paths are relative to the instance folder)."""
    if not path:
        return ""
    p = Path(os.path.expanduser(path))
    p = p if p.is_absolute() else ROOT / p
    if not p.is_file():
        raise ConfigError(f"找不到密钥文件 {p}（config.toml 中的 api_key_file）。请把 key 写进这个文件，一行即可。")
    return p.read_text(encoding="utf-8").strip()


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def demo_forced() -> bool:
    """ZHIJI_DEMO=1 (or `zhiji --demo ...`): run on the bundled demo data only, even when a personal
    config exists -- for showing the tool to other people without showing your own notes."""
    return str(_env("DEMO", "")).strip().lower() in ("1", "true", "yes", "on")


def load_config(path: Path | None = None) -> Config:
    demo = False
    if path is None and demo_forced():
        path, demo = DEMO_CONFIG, True            # forced demo: personal config.toml is not even read
    if path is None and not CONFIG_FILE.exists() and not _env("CONFIG") and DEMO_CONFIG.exists():
        path, demo = DEMO_CONFIG, True            # no personal config yet -> bundled demo, zero setup
    path = path or CONFIG_FILE
    demo = demo or Path(path).resolve() == DEMO_CONFIG.resolve()
    if not path.exists():
        raise ConfigError(f"找不到配置文件 {path}。请先运行安装脚本，或执行：uv run zhiji setup")
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"config.toml 格式错误：{e}") from None
    over = _machine_overrides()
    if demo:
        # In the demo only this computer's local-model choice applies (e.g. a smaller model on 8GB);
        # never a vault path, data folder or cloud key from the per-machine file.
        over = {"local": over["local"]} if isinstance(over.get("local"), dict) else {}
    raw = _merge(raw, over)

    cloud = _section(raw, "cloud", CloudConfig)
    if cloud.preset not in PRESETS:
        raise ConfigError(f"未知的 cloud.preset = {cloud.preset!r}，可选：{', '.join(PRESETS)}")
    preset = PRESETS[cloud.preset]
    if cloud.type == "none" and preset["type"] != "none":
        cloud.type = preset["type"]
    cloud.base_url = cloud.base_url or preset["base_url"]
    cloud.api_key = cloud.api_key or _read_key(cloud.api_key_file) or _env("CLOUD_API_KEY", "")
    if cloud.type != "none":
        if not cloud.model:
            raise ConfigError("请在 config.toml 的 [cloud] 中填写 model（模型名，见服务商控制台）")
        if cloud.type == "openai_compatible" and not cloud.base_url:
            raise ConfigError("preset = custom 时需要填写 [cloud] base_url")

    local = _section(raw, "local", LocalConfig)
    local.api_key = local.api_key or _read_key(local.api_key_file) or _env("LOCAL_API_KEY", "")
    vault = _section(raw, "vault", VaultConfig)
    pipeline = _section(raw, "pipeline", PipelineConfig)
    data_dir = Path(os.path.expanduser(raw.get("data_dir", "data")))
    data_dir = data_dir if data_dir.is_absolute() else ROOT / data_dir
    data_dir.mkdir(parents=True, exist_ok=True)
    if demo and not Path(vault.path).is_absolute():
        vault.path = str(PKG_ROOT / vault.path)   # demo notes always live in the project folder
    return Config(cloud, local, vault, pipeline, data_dir, demo=demo)
