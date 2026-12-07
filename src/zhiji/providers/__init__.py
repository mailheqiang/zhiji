"""Factories that turn config into model clients."""
from __future__ import annotations

from ..config import PRESETS, CloudConfig, LocalConfig
from .base import ChatModel, Embedder, ProviderError
from .ollama import OllamaChat, OllamaEmbed
from .openai_compat import OpenAICompatChat, OpenAICompatEmbed

__all__ = ["ChatModel", "Embedder", "ProviderError", "make_local_chat", "make_embedder", "make_cloud_chat"]


def make_local_chat(c: LocalConfig) -> ChatModel:
    if c.type == "ollama":
        return OllamaChat(c.base_url, c.chat_model, num_ctx=c.num_ctx, timeout=c.timeout)
    if c.type == "openai_compatible":
        return OpenAICompatChat(c.base_url, c.chat_model, api_key=c.api_key, timeout=c.timeout,
                                label=f"本地 · {c.chat_model}")
    raise ProviderError(f"未知的 local.type：{c.type}")


def make_embedder(c: LocalConfig) -> Embedder:
    if c.type == "ollama":
        return OllamaEmbed(c.base_url, c.embed_model, timeout=c.timeout)
    if c.type == "openai_compatible":
        return OpenAICompatEmbed(c.base_url, c.embed_model, api_key=c.api_key, timeout=c.timeout)
    raise ProviderError(f"未知的 local.type：{c.type}")


def make_cloud_chat(c: CloudConfig, local: ChatModel) -> tuple[ChatModel, bool]:
    """Returns (model, is_remote). With preset "none" the local model stands in for the cloud."""
    if c.type == "none":
        return local, False
    preset_label = PRESETS.get(c.preset, {}).get("label", c.preset)
    if c.type == "anthropic":
        from .anthropic_sdk import AnthropicChat
        m = AnthropicChat(c.model, api_key=c.api_key, timeout=c.timeout)
    elif c.type == "openai_compatible":
        m = OpenAICompatChat(c.base_url, c.model, api_key=c.api_key, json_mode=c.json_mode, timeout=c.timeout)
    else:
        raise ProviderError(f"未知的 cloud.type：{c.type}")
    m.label = f"{preset_label} · {c.model}"
    return m, True
