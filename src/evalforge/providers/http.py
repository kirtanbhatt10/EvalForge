"""Custom HTTP provider for evaluating your own AI endpoint.

Configure the request body as a JSON template and the response field as a dotted path.
Templates are filled by plain string substitution of these placeholders only:
``{{prompt}}``, ``{{system}}``, ``{{model}}``, ``{{messages}}`` (JSON array). Nothing is
evaluated as code.

Example options::

    url: http://localhost:8000/chat
    body: {"question": "{{prompt}}", "history": "{{messages}}"}
    response_path: data.answer
    usage_paths: {input: usage.in, output: usage.out}   # optional
    headers: {X-Tenant: demo}                            # non-secret headers only
    auth_header: Authorization                           # secret comes from api_key_env
    auth_scheme: Bearer
"""

from __future__ import annotations

import json
from typing import Any

from evalforge.core.models import Completion, CompletionRequest
from evalforge.errors import ConfigurationError, ProviderError
from evalforge.providers._http import HttpProviderMixin, post_json
from evalforge.providers.base import Provider, Stopwatch, usage_or_estimate


def _fill(node: Any, values: dict[str, Any]) -> Any:
    if isinstance(node, dict):
        return {k: _fill(v, values) for k, v in node.items()}
    if isinstance(node, list):
        return [_fill(v, values) for v in node]
    if isinstance(node, str):
        stripped = node.strip()
        if stripped.startswith("{{") and stripped.endswith("}}"):
            key = stripped[2:-2].strip()
            if key in values:
                return values[key]  # whole-value placeholders keep their JSON type
        out = node
        for key, value in values.items():
            rendered = value if isinstance(value, str) else json.dumps(value)
            out = out.replace("{{" + key + "}}", rendered)
        return out
    return node


def extract_path(data: Any, path: str) -> Any:
    current = data
    for part in path.split("."):
        if isinstance(current, list) and part.isdigit():
            idx = int(part)
            if idx >= len(current):
                return None
            current = current[idx]
        elif isinstance(current, dict):
            current = current.get(part)
        else:
            return None
        if current is None:
            return None
    return current


class CustomHTTPProvider(HttpProviderMixin, Provider):
    type = "http"

    async def complete(self, request: CompletionRequest) -> Completion:
        opts = self.spec.options
        url = opts.get("url") or self.spec.base_url
        if not url:
            raise ConfigurationError(f"Provider '{self.spec.name}' requires options.url")
        template = opts.get("body", {"prompt": "{{prompt}}"})
        response_path = str(opts.get("response_path", "output"))

        system = "\n".join(m.content for m in request.messages if m.role == "system")
        users = [m for m in request.messages if m.role != "system"]
        values = {
            "prompt": users[-1].content if users else "",
            "system": system,
            "model": request.model,
            "messages": [m.model_dump() for m in request.messages],
        }
        body = _fill(template, values)

        headers = {str(k): str(v) for k, v in (opts.get("headers") or {}).items()}
        key = self.api_key(required=False)
        if key:
            scheme = opts.get("auth_scheme", "Bearer")
            headers[str(opts.get("auth_header", "Authorization"))] = (
                f"{scheme} {key}".strip() if scheme else key
            )

        with Stopwatch() as sw:
            data = await post_json(
                self.client(),
                str(url),
                json=body,
                headers=headers,
                timeout=self.spec.timeout_s,
                provider_name=self.spec.name,
            )
        text = extract_path(data, response_path)
        if text is None:
            raise ProviderError(f"{self.spec.name}: response has no field '{response_path}'")
        if not isinstance(text, str):
            text = json.dumps(text)
        usage_paths = opts.get("usage_paths") or {}
        in_tok = extract_path(data, usage_paths["input"]) if "input" in usage_paths else None
        out_tok = extract_path(data, usage_paths["output"]) if "output" in usage_paths else None
        token_usage, estimated = usage_or_estimate(
            request,
            text,
            int(in_tok) if isinstance(in_tok, int | float) else None,
            int(out_tok) if isinstance(out_tok, int | float) else None,
        )
        return Completion(text=text, usage=token_usage, usage_estimated=estimated, latency_ms=sw.ms)
