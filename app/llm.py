"""Minimal OpenAI-compatible chat completion client.

Default provider is TokenHarbor (https://tokenharbor.ai/v1, free model
deepseek-v4.1-flash:free). The key comes from LLM_API_KEY in the environment
— the user enters their own TokenHarbor key; nothing is stored in the repo.
Any other OpenAI-compatible base URL works the same way.
"""
from __future__ import annotations

import httpx

from .settings import egress_proxy, ssl_verify


class LLMError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def complete(
    base_url: str,
    model: str,
    messages: list[dict],
    api_key: str,
    max_tokens: int = 400,
    temperature: float = 0.3,
    timeout: float = 120.0,
) -> dict:
    """POST {base_url}/chat/completions. Returns {"content", "usage", "model"}."""
    if not api_key:
        raise LLMError("LLM_API_KEY is not set", status=None)
    url = base_url.rstrip("/") + "/chat/completions"
    try:
        with httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
            proxy=egress_proxy(),
            verify=ssl_verify(),
        ) as client:
            resp = client.post(
                url,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
                json={
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                },
            )
    except httpx.HTTPError as exc:
        raise LLMError(f"LLM request failed: {exc}") from exc
    if resp.status_code != 200:
        raise LLMError(
            f"LLM returned HTTP {resp.status_code}: {resp.text[:300]}",
            status=resp.status_code,
        )
    data = resp.json()
    choices = data.get("choices") or [{}]
    content = ((choices[0].get("message") or {}).get("content") or "").strip()
    return {"content": content, "usage": data.get("usage"), "model": data.get("model")}
