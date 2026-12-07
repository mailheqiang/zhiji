"""Provider-neutral interfaces plus small HTTP / JSON helpers (stdlib only)."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class ProviderError(RuntimeError):
    pass


def post_json(url: str, payload: dict, headers: dict | None = None, timeout: int = 600) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:500]
        raise ProviderError(f"HTTP {e.code} ({url}): {body}") from None
    except urllib.error.URLError as e:
        raise ProviderError(f"无法连接 {url}：{e.reason}") from None
    except TimeoutError:
        raise ProviderError(f"请求超时（{timeout}s）：{url}") from None


def get_json(url: str, headers: dict | None = None, timeout: int = 10) -> dict:
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise ProviderError(f"HTTP {e.code} ({url})") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise ProviderError(f"无法连接 {url}：{getattr(e, 'reason', e)}") from None


_THINK = re.compile(r"<think>.*?</think>", re.S)


def strip_think(text: str) -> str:
    """Reasoning models (qwen3, deepseek-r1 ...) may wrap their reasoning in <think> tags."""
    return _THINK.sub("", text or "").strip()


def extract_json(text: str) -> str:
    t = strip_think(text)
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if fence:
        t = fence.group(1)
    starts = [i for i in (t.find("{"), t.find("[")) if i != -1]
    if not starts:
        raise ValueError("输出中没有找到 JSON")
    end = max(t.rfind("}"), t.rfind("]"))
    return t[min(starts):end + 1]


def schema_instruction(schema: type[BaseModel]) -> str:
    return ("\n\n只输出一个 JSON 对象，不要任何解释、前言或 Markdown 代码块。"
            "它必须符合下面的 JSON Schema：\n"
            + json.dumps(schema.model_json_schema(), ensure_ascii=False))


def normalize_turns(messages: list[dict]) -> list[dict]:
    """Keep only user/assistant turns, merge consecutive same-role turns, and make sure the
    conversation starts and ends with a user turn (required by some APIs)."""
    out: list[dict] = []
    for m in messages:
        role = m.get("role")
        content = (m.get("content") or "").strip()
        if role not in ("user", "assistant") or not content:
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n\n" + content
        else:
            out.append({"role": role, "content": content})
    while out and out[0]["role"] != "user":
        out.pop(0)
    while out and out[-1]["role"] != "user":
        out.pop()
    return out


class ChatModel:
    """A chat model. Subclasses implement `chat`; `chat_json` works for any provider:
    providers with native structured output set `native_schema = True`, the rest get the
    schema in the prompt plus lenient parsing and one repair retry.
    `converse` is multi-turn; providers override it, the default flattens the history."""

    label: str = "model"
    native_schema: bool = False

    def chat(self, system: str, user: str, schema: type[BaseModel] | None = None) -> str:
        raise NotImplementedError

    def converse(self, system: str, messages: list[dict]) -> str:
        turns = normalize_turns(messages)
        if not turns:
            raise ValueError("没有可发送的消息")
        history = "\n\n".join(f"{'用户' if m['role'] == 'user' else '助手'}：{m['content']}" for m in turns[:-1])
        last = turns[-1]["content"]
        return self.chat(system, f"【之前的对话】\n{history}\n\n【当前问题】\n{last}" if history else last)

    def chat_json(self, system: str, user: str, schema: type[T]) -> T:
        sys_prompt = system if self.native_schema else system + schema_instruction(schema)
        raw = self.chat(sys_prompt, user, schema=schema)
        try:
            return schema.model_validate_json(extract_json(raw))
        except (ValueError, ValidationError) as e:
            retry = (user + f"\n\n（上一次的输出无法解析：{str(e)[:300]}。"
                     "请只输出符合 Schema 的 JSON。）")
            raw = self.chat(sys_prompt, retry, schema=schema)
            return schema.model_validate_json(extract_json(raw))


class Embedder:
    label: str = "embedder"

    def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError
