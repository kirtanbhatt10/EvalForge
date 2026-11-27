"""OpenAI-compatible Chat Completions adapter.

Works with OpenAI and any server exposing ``POST {base_url}/chat/completions``
(vLLM, LM Studio, LiteLLM proxy, Together, Groq, etc.).
"""

from __future__ import annotations

from typing import Any

from evalforge.core.models import Completion, CompletionRequest
from evalforge.errors import ProviderError
from evalforge.providers._http import HttpProviderMixin, post_json
from evalforge.providers.base import Provider, Stopwatch, usage_or_estimate

DEFAULT_BASE_URL = "https://api.openai.com/v1"


class OpenAICompatibleProvider(HttpProviderMixin, Provider):
    type = "openai"

    def _payload(self, request: CompletionRequest) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
        }
        for key in ("temperature", "max_tokens", "top_p", "seed", "stop"):
            value = getattr(request, key)
            if value is not None:
                payload[key] = value
        payload.update({k: v for k, v in request.extra.items() if k not in payload})
        return payload

    async def complete(self, request: CompletionRequest) -> Completion:
        base = (self.spec.base_url or DEFAULT_BASE_URL).rstrip("/")
        key = self.api_key(required=self.spec.base_url is None)
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        with Stopwatch() as sw:
            data = await post_json(
                self.client(),
                f"{base}/chat/completions",
                json=self._payload(request),
                headers=headers,
                timeout=self.spec.timeout_s,
                provider_name=self.spec.name,
            )
        try:
            choice = data["choices"][0]
            text = choice["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise ProviderError(f"{self.spec.name}: response missing choices[0].message") from exc
        usage = data.get("usage") or {}
        token_usage, estimated = usage_or_estimate(
            request, text, usage.get("prompt_tokens"), usage.get("completion_tokens")
        )
        return Completion(
            text=text,
            usage=token_usage,
            usage_estimated=estimated,
            latency_ms=sw.ms,
            model=data.get("model", request.model),
            finish_reason=choice.get("finish_reason"),
        )
