"""Google Gemini (Generative Language API) adapter."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from evalforge.core.models import Completion, CompletionRequest
from evalforge.errors import ProviderError
from evalforge.providers._http import HttpProviderMixin, post_json
from evalforge.providers.base import Provider, Stopwatch, usage_or_estimate

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com"


class GeminiProvider(HttpProviderMixin, Provider):
    type = "gemini"

    def _payload(self, request: CompletionRequest) -> dict[str, Any]:
        system = "\n\n".join(m.content for m in request.messages if m.role == "system")
        contents = [
            {"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
            for m in request.messages
            if m.role != "system"
        ]
        generation: dict[str, Any] = {}
        if request.temperature is not None:
            generation["temperature"] = request.temperature
        if request.max_tokens is not None:
            generation["maxOutputTokens"] = request.max_tokens
        if request.top_p is not None:
            generation["topP"] = request.top_p
        if request.seed is not None:
            generation["seed"] = request.seed
        if request.stop:
            generation["stopSequences"] = request.stop
        payload: dict[str, Any] = {"contents": contents}
        if generation:
            payload["generationConfig"] = generation
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        payload.update({k: v for k, v in request.extra.items() if k not in payload})
        return payload

    async def complete(self, request: CompletionRequest) -> Completion:
        base = (self.spec.base_url or DEFAULT_BASE_URL).rstrip("/")
        url = f"{base}/v1beta/models/{quote(request.model, safe='')}:generateContent"
        # Key goes in a header, never in the URL, so it cannot leak into access logs.
        headers = {"x-goog-api-key": self.api_key() or ""}
        with Stopwatch() as sw:
            data = await post_json(
                self.client(),
                url,
                json=self._payload(request),
                headers=headers,
                timeout=self.spec.timeout_s,
                provider_name=self.spec.name,
            )
        try:
            candidate = data["candidates"][0]
            parts = candidate.get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts)
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise ProviderError(f"{self.spec.name}: response missing candidates") from exc
        usage = data.get("usageMetadata") or {}
        token_usage, estimated = usage_or_estimate(
            request, text, usage.get("promptTokenCount"), usage.get("candidatesTokenCount")
        )
        return Completion(
            text=text,
            usage=token_usage,
            usage_estimated=estimated,
            latency_ms=sw.ms,
            model=request.model,
            finish_reason=candidate.get("finishReason"),
        )
