"""Any OpenAI-compatible Chat Completions / Embeddings endpoint.

Covers most hosted providers (OpenAI, Gemini, DeepSeek, Qwen, Kimi, GLM, OpenRouter ...) and local
servers (LM Studio, llama.cpp server, vLLM, Ollama's /v1). Plain HTTP, no vendor SDK required."""
from __future__ import annotations

from pydantic import BaseModel

from .base import ChatModel, Embedder, ProviderError, normalize_turns, post_json, strip_think


def _headers(api_key: str) -> dict:
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


class OpenAICompatChat(ChatModel):
    native_schema = False

    def __init__(self, base_url: str, model: str, api_key: str = "", json_mode: bool = True,
                 timeout: int = 300, label: str | None = None):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.api_key = api_key
        self.json_mode = json_mode
        self.timeout = timeout
        self.label = label or model

    def converse(self, system: str, messages: list[dict]) -> str:
        turns = normalize_turns(messages)
        payload = {"model": self.model, "messages": [{"role": "system", "content": system}, *turns]}
        r = post_json(self.url, payload, headers=_headers(self.api_key), timeout=self.timeout)
        try:
            return strip_think(r["choices"][0]["message"].get("content") or "")
        except (KeyError, IndexError, TypeError):
            raise ProviderError(f"无法识别的响应格式：{str(r)[:300]}") from None

    def chat(self, system: str, user: str, schema: type[BaseModel] | None = None) -> str:
        payload: dict = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        use_json = schema is not None and self.json_mode
        if use_json:
            payload["response_format"] = {"type": "json_object"}
        try:
            r = post_json(self.url, payload, headers=_headers(self.api_key), timeout=self.timeout)
        except ProviderError as e:
            # Some providers/models reject response_format: fall back to prompt-only JSON.
            if use_json and "HTTP 400" in str(e):
                self.json_mode = False
                return self.chat(system, user, schema)
            raise
        try:
            content = r["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError):
            raise ProviderError(f"无法识别的响应格式：{str(r)[:300]}") from None
        return strip_think(content)


class OpenAICompatEmbed(Embedder):
    def __init__(self, base_url: str, model: str, api_key: str = "", timeout: int = 600, batch: int = 32):
        self.url = base_url.rstrip("/") + "/embeddings"
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.batch = batch
        self.label = model

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch):
            r = post_json(self.url, {"model": self.model, "input": texts[i:i + self.batch]},
                          headers=_headers(self.api_key), timeout=self.timeout)
            out.extend(d["embedding"] for d in sorted(r["data"], key=lambda d: d.get("index", 0)))
        return out
