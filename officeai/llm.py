"""Minimal OpenAI-compatible chat client (stdlib only).

The user brings their own endpoint: DeepSeek, OpenAI, Ollama, vLLM, LiteLLM,
OpenRouter and most local runtimes speak this shape. No SDK, no telemetry.
"""

from __future__ import annotations

import json
import os
import re
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


class LLMError(RuntimeError):
    """A model request failed or returned something unusable."""


@dataclass(frozen=True)
class Provider:
    base_url: str
    api_key: str
    model: str

    def public_dict(self) -> dict[str, str]:
        return {"base_url": self.base_url, "model": self.model, "api_key": "***" if self.api_key else ""}


ENV_BASE_KEYS = ("OFFICEAI_BASE_URL", "OPENAI_BASE_URL")
ENV_KEY_KEYS = ("OFFICEAI_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY")
ENV_MODEL_KEYS = ("OFFICEAI_MODEL", "OPENAI_MODEL")


def _first_env(names: tuple[str, ...]) -> str:
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


def env_defaults() -> dict[str, str]:
    return {"base_url": _first_env(ENV_BASE_KEYS), "model": _first_env(ENV_MODEL_KEYS)}


def provider_from_payload(payload: Any) -> Provider | None:
    """Resolve a provider from request values, falling back to environment."""

    payload = payload if isinstance(payload, dict) else {}
    base = str(payload.get("base_url") or "").strip() or _first_env(ENV_BASE_KEYS)
    key = str(payload.get("api_key") or "").strip() or _first_env(ENV_KEY_KEYS)
    model = str(payload.get("model") or "").strip() or _first_env(ENV_MODEL_KEYS)
    if not base or not model:
        return None
    return Provider(base.rstrip("/"), key, model)


def _candidate_urls(base_url: str, suffix: str) -> list[str]:
    base = base_url.rstrip("/")
    if base.endswith("/v1"):
        return [base + suffix]
    return [base + "/v1" + suffix, base + suffix]


def _headers(provider: Provider, json_body: bool = True) -> dict[str, str]:
    headers = {"Accept": "application/json", "User-Agent": "OfficeAI-Studio/0.2"}
    if provider.api_key:
        headers["Authorization"] = "Bearer " + provider.api_key
    if json_body:
        headers["Content-Type"] = "application/json"
    return headers


def _error_message(body: bytes) -> str:
    text = body.decode("utf-8", "replace")
    try:
        data = json.loads(text)
        error = data.get("error") if isinstance(data, dict) else None
        if isinstance(error, dict):
            text = str(error.get("message") or error.get("type") or text)
        elif isinstance(error, str):
            text = error
        elif isinstance(data, dict) and data.get("message"):
            text = str(data["message"])
    except json.JSONDecodeError:
        pass
    return " ".join(text.split())[:400]


def _open_json(
    provider: Provider,
    method: str,
    suffix: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 60.0,
) -> Any:
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_error: Exception | None = None
    urls = _candidate_urls(provider.base_url, suffix)
    for index, url in enumerate(urls):
        request = urllib.request.Request(url, data=data, method=method, headers=_headers(provider))
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=ssl.create_default_context()) as response:
                raw = response.read()
            try:
                return json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError as exc:
                raise LLMError(f"模型接口返回的不是 JSON：{raw[:120]!r}") from exc
        except urllib.error.HTTPError as exc:
            body = exc.read()
            last_error = exc
            message = _error_message(body)
            # Some gateways use a different base path. Only retry the alternate
            # URL for routing errors, never for auth/rate-limit/server failures.
            if exc.code in (404, 405) and index + 1 < len(urls):
                continue
            raise LLMError(f"模型接口返回 HTTP {exc.code}：{message}") from exc
        except urllib.error.URLError as exc:
            last_error = exc
            raise LLMError(f"连不上模型接口：{exc.reason}") from exc
        except TimeoutError as exc:
            last_error = exc
            raise LLMError("模型接口超时，请稍后再试或调小输入。") from exc
    raise LLMError(f"模型请求失败：{last_error}")


def chat(
    messages: list[dict[str, str]],
    provider: Provider,
    *,
    temperature: float = 0.4,
    max_tokens: int = 4096,
    timeout: float = 180.0,
) -> str:
    """Send a chat-completions request and return assistant text."""

    payload = {
        "model": provider.model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    data = _open_json(provider, "POST", "/chat/completions", payload, timeout=timeout)
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError("模型返回里没有 choices[0].message.content") from exc
    if isinstance(content, list):
        content = "\n".join(
            str(part.get("text", "")) for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str):
        raise LLMError("模型返回的 content 不是文本")
    return content.strip()


def extract_json(text: str) -> Any:
    """Pull the first valid JSON object/array out of a model reply."""

    text = text.strip().lstrip("\ufeff")
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
    candidates = [fence.group(1)] if fence else []
    candidates.append(text)
    decoder = json.JSONDecoder()
    for candidate in candidates:
        for match in re.finditer(r"[\[{]", candidate):
            try:
                value, _ = decoder.raw_decode(candidate[match.start() :])
                return value
            except json.JSONDecodeError:
                continue
    raise LLMError("模型返回的内容不是合法 JSON。")


def chat_json(
    messages: list[dict[str, str]],
    provider: Provider,
    *,
    temperature: float = 0.3,
    max_tokens: int = 4096,
    timeout: float = 180.0,
) -> Any:
    """Chat and parse the first JSON value in the reply."""

    text = chat(messages, provider, temperature=temperature, max_tokens=max_tokens, timeout=timeout)
    return extract_json(text)


def test_provider(provider: Provider) -> dict[str, Any]:
    """Call GET /models to verify credentials and connectivity."""

    data = _open_json(provider, "GET", "/models", None, timeout=20.0)
    models = data.get("data", []) if isinstance(data, dict) else []
    ids = [str(item.get("id")) for item in models if isinstance(item, dict) and item.get("id")]
    return {
        "ok": True,
        "model_count": len(ids),
        "models": ids[:12],
        "configured_model_visible": provider.model in ids if ids else None,
    }
