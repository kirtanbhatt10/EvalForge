"""Anthropic Messages API adapter."""

from __future__ import annotations

from typing import Any

from evalforge.core.models import Completion, CompletionRequest
from evalforge.errors import ProviderError
from evalforge.providers._http import HttpProviderMixin, post_json
from evalforge.providers.base import Provider, Stopwatch, usage_or_estimate

DEFAULT_BASE_URL = "https://api.anthropic.com"
API_VERSION = "2023-06-01"


class AnthropicProvider(HttpProviderMixin, Provider):
    type = "anthropic"

    def _payload(self, request: CompletionRequest) -> dict[str, Any]:
        system = "\n\n".join(m.content for m in request.messages if m.role == "system")
        messages = [
            {"role": "assistant" if m.role == "assistant" else "user", "content": m.content}
            for m in request.messages
            if m.role != "system"
        ]
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            "max_tokens": request.max_tokens or 1024,
        }
        if system:
            payload["system"] = system
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.top_p is not None:
            payload["top_p"] = request.top_p
        if request.stop:
            payload["stop_sequences"] = request.stop
        payload.update({k: v for k, v in request.extra.items() if k not in payload})
        return payload

    async def complete(self, request: CompletionRequest) -> Completion:
        base = (self.spec.base_url or DEFAULT_BASE_URL).rstrip("/")
        headers = {
            "x-api-key": self.api_key() or "",
            "anthropic-version": str(self.spec.options.get("api_version", API_VERSION)),
        }
        with Stopwatch() as sw:
            data = await post_json(
                self.client(),
                f"{base}/v1/messages",
                json=self._payload(request),
                headers=headers,
                timeout=self.spec.timeout_s,
                provider_name=self.spec.name,
            )
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise ProviderError(f"{self.spec.name}: response missing content blocks")
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        usage = data.get("usage") or {}
        token_usage, estimated = usage_or_estimate(
            request, text, usage.get("input_tokens"), usage.get("output_tokens")
        )
        return Completion(
            text=text,
            usage=token_usage,
            usage_estimated=estimated,
            latency_ms=sw.ms,
            model=data.get("model", request.model),
            finish_reason=data.get("stop_reason"),
        )
