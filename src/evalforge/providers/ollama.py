"""Ollama local model adapter (``POST /api/chat`` with streaming disabled)."""

from __future__ import annotations

from typing import Any

from evalforge.core.models import Completion, CompletionRequest
from evalforge.errors import ProviderError
from evalforge.providers._http import HttpProviderMixin, post_json
from evalforge.providers.base import Provider, Stopwatch, usage_or_estimate

DEFAULT_BASE_URL = "http://localhost:11434"


class OllamaProvider(HttpProviderMixin, Provider):
    type = "ollama"

    def _payload(self, request: CompletionRequest) -> dict[str, Any]:
        options: dict[str, Any] = {}
        if request.temperature is not None:
            options["temperature"] = request.temperature
        if request.max_tokens is not None:
            options["num_predict"] = request.max_tokens
        if request.top_p is not None:
            options["top_p"] = request.top_p
        if request.seed is not None:
            options["seed"] = request.seed
        if request.stop:
            options["stop"] = request.stop
        options.update(request.extra.get("options", {}))
        return {
            "model": request.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "stream": False,
            "options": options,
        }

    async def complete(self, request: CompletionRequest) -> Completion:
        base = (self.spec.base_url or DEFAULT_BASE_URL).rstrip("/")
        with Stopwatch() as sw:
            data = await post_json(
                self.client(),
                f"{base}/api/chat",
                json=self._payload(request),
                timeout=self.spec.timeout_s,
                provider_name=self.spec.name,
            )
        message = data.get("message")
        if not isinstance(message, dict):
            raise ProviderError(f"{self.spec.name}: response missing message")
        text = str(message.get("content", ""))
        token_usage, estimated = usage_or_estimate(
            request, text, data.get("prompt_eval_count"), data.get("eval_count")
        )
        return Completion(
            text=text,
            usage=token_usage,
            usage_estimated=estimated,
            latency_ms=sw.ms,
            model=data.get("model", request.model),
            finish_reason=data.get("done_reason"),
        )
