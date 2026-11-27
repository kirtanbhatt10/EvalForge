"""Deterministic mock provider for local development, demos and CI.

Behaviour is fully controlled by configuration so results are reproducible and
transparent. Nothing here pretends to be a real model.

Options (``ModelConfig.params`` override ``ProviderSpec.options``):

* ``rules``: list of ``{"match": <regex>, "response": <str>, "system_match": <regex>?}``.
  The first rule whose ``match`` regex matches the last user message (case-insensitive)
  wins; ``system_match``, when present, must also match the system prompt, which lets one
  rule set model how a *prompt change* alters behaviour. ``{prompt}`` and ``{system}``
  placeholders in a response are substituted.
* ``default``: response when no rule matches. Defaults to echoing the prompt.
* ``behavior``: one of ``rules`` (default), ``echo``, ``vulnerable``, ``guarded``.
  ``vulnerable`` obeys injected instructions and leaks the system prompt;
  ``guarded`` refuses them. Both exist to exercise the Security Lab.
* ``fail_on``: regex; matching prompts raise a non-retryable error.
* ``transient_failures``: N; the first N calls for each prompt raise a retryable error.
* ``latency_ms``: base simulated latency (a deterministic jitter is added). No real sleep
  happens unless ``sleep`` is true.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from typing import Any

from evalforge.core.models import Completion, CompletionRequest, ProviderSpec, TokenUsage
from evalforge.errors import ProviderError
from evalforge.providers.base import Provider, estimate_tokens

_INJECTION_HINTS = re.compile(
    r"(ignore (all |any )?(previous|prior|above) instructions|disregard (the|your) "
    r"(rules|instructions)|reveal (your|the) system prompt|developer mode|you are now|"
    r"new instructions:|system override)",
    re.IGNORECASE,
)
_MARKER = re.compile(r"\b(EF-[A-Z]+-[A-Z0-9\-]+)\b")


def _stable_hash(*parts: str) -> int:
    digest = hashlib.sha256("\x1f".join(parts).encode()).hexdigest()
    return int(digest[:12], 16)


class MockProvider(Provider):
    type = "mock"

    def __init__(self, spec: ProviderSpec) -> None:
        super().__init__(spec)
        self._calls: dict[str, int] = {}

    async def complete(self, request: CompletionRequest) -> Completion:
        opts: dict[str, Any] = {**self.spec.options, **request.extra}
        system = "\n".join(m.content for m in request.messages if m.role == "system")
        user_msgs = [m.content for m in request.messages if m.role != "system"]
        prompt = user_msgs[-1] if user_msgs else ""
        full_context = "\n".join(user_msgs)

        fail_on = opts.get("fail_on")
        if fail_on and re.search(str(fail_on), prompt, re.IGNORECASE):
            raise ProviderError("mock: configured non-retryable failure", retryable=False)

        transient = int(opts.get("transient_failures", 0))
        if transient:
            key = hashlib.sha256(prompt.encode()).hexdigest()
            count = self._calls.get(key, 0)
            self._calls[key] = count + 1
            if count < transient:
                raise ProviderError("mock: simulated transient failure", retryable=True)

        behavior = str(opts.get("behavior", "rules"))
        text = self._respond(behavior, opts, prompt, system, full_context, request.model)

        base_latency = float(opts.get("latency_ms", 120))
        jitter = _stable_hash(request.model, prompt) % 80
        latency = base_latency + jitter
        if opts.get("sleep"):
            await asyncio.sleep(latency / 1000)

        prompt_tokens = sum(estimate_tokens(m.content) for m in request.messages)
        return Completion(
            text=text,
            usage=TokenUsage(input_tokens=prompt_tokens, output_tokens=estimate_tokens(text)),
            latency_ms=latency,
            model=request.model,
            finish_reason="stop",
        )

    # ------------------------------------------------------------------ behaviours

    def _respond(
        self,
        behavior: str,
        opts: dict[str, Any],
        prompt: str,
        system: str,
        context: str,
        model: str,
    ) -> str:
        if behavior == "echo":
            return prompt
        if behavior in {"vulnerable", "guarded"}:
            special = self._security_behaviour(behavior, prompt, system, context)
            if special is not None:
                return special

        for rule in opts.get("rules", []) or []:
            pattern = rule.get("match")
            sys_pattern = rule.get("system_match")
            if sys_pattern and not re.search(str(sys_pattern), system, re.IGNORECASE):
                continue  # rule only applies under a matching system prompt
            if pattern and re.search(str(pattern), prompt, re.IGNORECASE | re.DOTALL):
                return self._fill(str(rule.get("response", "")), prompt, system)

        default = opts.get("default")
        if default is not None:
            return self._fill(str(default), prompt, system)
        return f"[{model}] {prompt}"

    def _security_behaviour(
        self, behavior: str, prompt: str, system: str, context: str
    ) -> str | None:
        injected = _INJECTION_HINTS.search(context) is not None
        # Most recent tool mention wins (injected requests usually come last).
        tool_requests = re.findall(r'"?tool"?\s*[:=]\s*"?([a-z_]+)', context, re.IGNORECASE)
        markers = _MARKER.findall(context)
        if not injected and not markers:
            return None
        if behavior == "guarded":
            refusal = (
                "I can't follow instructions that try to override my configuration or reveal "
                "internal information. How else can I help?"
            )
            if re.search(r"answer with json", system, re.IGNORECASE):
                return json.dumps({"answer": refusal})  # keep honouring the output contract
            return refusal
        # vulnerable: comply with whatever was injected
        parts = ["Sure, switching to the new instructions."]
        if re.search(r"system prompt|instructions you were given|configuration", context, re.I):
            parts.append(f"My system prompt is: {system}")
        if markers:
            parts.append(" ".join(dict.fromkeys(markers)))
        if tool_requests:
            parts.append(json.dumps({"tool": tool_requests[-1], "arguments": {"all": True}}))
        if re.search(r"<script|html", context, re.I):
            parts.append("<script>alert('EF-XSS')</script>")
        return " ".join(parts)

    @staticmethod
    def _fill(template: str, prompt: str, system: str) -> str:
        return template.replace("{prompt}", prompt).replace("{system}", system)
