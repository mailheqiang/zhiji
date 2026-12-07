"""Ollama native API (http://localhost:11434). Used by default for the local model and embeddings."""
from __future__ import annotations

from pydantic import BaseModel

from .base import ChatModel, Embedder, ProviderError, normalize_turns, post_json, strip_think


class OllamaChat(ChatModel):
    native_schema = True

    def __init__(self, base_url: str, model: str, num_ctx: int = 16384, timeout: int = 600):
        self.url = base_url.rstrip("/")
        self.model = model
        self.num_ctx = num_ctx
        self.timeout = timeout
        self.label = f"Ollama · {model}"
        self._think_flag = True   # send think=false (faster) unless the server rejects it

    def converse(self, system: str, messages: list[dict]) -> str:
        return self._send([{"role": "system", "content": system}, *normalize_turns(messages)], None)

    def chat(self, system: str, user: str, schema: type[BaseModel] | None = None) -> str:
        return self._send([{"role": "system", "content": system}, {"role": "user", "content": user}], schema)

    def _send(self, messages: list[dict], schema: type[BaseModel] | None) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": 0.3, "num_ctx": self.num_ctx},
        }
        if self._think_flag:
            payload["think"] = False
        if schema is not None:
            payload["format"] = schema.model_json_schema()
        try:
            r = post_json(self.url + "/api/chat", payload, timeout=self.timeout)
        except ProviderError as e:
            if self._think_flag and "think" in str(e).lower():
                self._think_flag = False
                return self._send(messages, schema)
            raise
        return strip_think(r["message"]["content"])


class OllamaEmbed(Embedder):
    def __init__(self, base_url: str, model: str, timeout: int = 600, batch: int = 32):
        self.url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.batch = batch
        self.label = f"Ollama · {model}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.batch):
            r = post_json(self.url + "/api/embed", {"model": self.model, "input": texts[i:i + self.batch]},
                          timeout=self.timeout)
            out.extend(r["embeddings"])
        return out
