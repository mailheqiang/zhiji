"""Anthropic Claude via the official SDK (optional dependency: `uv sync --extra anthropic`)."""
from __future__ import annotations

from pydantic import BaseModel

from .base import ChatModel, ProviderError, T, normalize_turns

# Models that accept the server-side refusal fallback (`fallbacks="default"`).
_FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicChat(ChatModel):
    native_schema = True

    def __init__(self, model: str, api_key: str = "", timeout: int = 300):
        try:
            import anthropic
        except ImportError:
            raise ProviderError("缺少 anthropic 依赖，请运行：uv sync --extra anthropic") from None
        self._anthropic = anthropic
        # Empty key -> the SDK resolves ANTHROPIC_API_KEY / other credentials itself.
        self.client = anthropic.Anthropic(api_key=api_key or None, timeout=timeout)
        self.model = model
        self.label = model
        self.fallback = model in _FALLBACK_MODELS

    def _check(self, resp) -> None:
        if resp.stop_reason == "refusal":
            raise ProviderError("模型拒绝回答（stop_reason=refusal）")

    def chat(self, system: str, user: str, schema: type[BaseModel] | None = None) -> str:
        return self._create(system, [{"role": "user", "content": user}])

    def converse(self, system: str, messages: list[dict]) -> str:
        turns = normalize_turns(messages)
        if not turns:
            raise ProviderError("没有可发送的消息")
        return self._create(system, turns)

    def _create(self, system: str, messages: list[dict]) -> str:
        kw = dict(model=self.model, max_tokens=16000, system=system, messages=messages)
        try:
            if self.fallback:
                resp = self.client.beta.messages.create(**kw, betas=[_FALLBACK_BETA], fallbacks="default")
            else:
                resp = self.client.messages.create(**kw)
        except self._anthropic.APIError as e:
            raise ProviderError(f"Anthropic API 错误：{e}") from None
        self._check(resp)
        return "".join(b.text for b in resp.content if b.type == "text")

    def chat_json(self, system: str, user: str, schema: type[T]) -> T:
        kw = dict(model=self.model, max_tokens=16000, system=system,
                  messages=[{"role": "user", "content": user}], output_format=schema)
        try:
            if self.fallback:
                resp = self.client.beta.messages.parse(**kw, betas=[_FALLBACK_BETA], fallbacks="default")
            else:
                resp = self.client.messages.parse(**kw)
        except self._anthropic.BadRequestError:
            # Older models without structured outputs: fall back to prompt-based JSON.
            self.native_schema = False
            return ChatModel.chat_json(self, system, user, schema)
        except self._anthropic.APIError as e:
            raise ProviderError(f"Anthropic API 错误：{e}") from None
        self._check(resp)
        if resp.parsed_output is None:
            raise ProviderError(f"模型没有返回可解析的结果（stop_reason={resp.stop_reason}）")
        return resp.parsed_output
