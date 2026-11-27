"""Provider interface. The evaluation engine depends only on this contract."""

from __future__ import annotations

import abc
import os
import time

from evalforge.core.models import Completion, CompletionRequest, ProviderSpec, TokenUsage
from evalforge.errors import ConfigurationError


class Provider(abc.ABC):
    """A model backend that turns a :class:`CompletionRequest` into a :class:`Completion`.

    Implementations must raise :class:`evalforge.errors.ProviderError` (or a subclass)
    for failures and set ``retryable`` correctly so the runner can decide whether to retry.
    """

    type: str = "base"

    def __init__(self, spec: ProviderSpec) -> None:
        self.spec = spec

    @abc.abstractmethod
    async def complete(self, request: CompletionRequest) -> Completion: ...

    async def aclose(self) -> None:  # pragma: no cover - default no-op
        return None

    # ------------------------------------------------------------------ helpers

    def api_key(self, *, required: bool = True) -> str | None:
        env = self.spec.api_key_env
        if not env:
            if required:
                raise ConfigurationError(
                    f"Provider '{self.spec.name}' needs api_key_env set to an environment variable"
                )
            return None
        value = os.environ.get(env)
        if not value and required:
            raise ConfigurationError(
                f"Environment variable {env} is not set (needed by provider '{self.spec.name}')"
            )
        return value


def estimate_tokens(text: str) -> int:
    """Rough token estimate (~4 chars/token) used only when a provider reports no usage."""
    return max(1, (len(text) + 3) // 4) if text else 0


def usage_or_estimate(
    request: CompletionRequest, text: str, input_tokens: int | None, output_tokens: int | None
) -> tuple[TokenUsage, bool]:
    if input_tokens is not None and output_tokens is not None:
        return TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens), False
    prompt = "".join(m.content for m in request.messages)
    return (
        TokenUsage(input_tokens=estimate_tokens(prompt), output_tokens=estimate_tokens(text)),
        True,
    )


class Stopwatch:
    def __enter__(self) -> Stopwatch:
        self._start = time.perf_counter()
        self.ms = 0.0
        return self

    def __exit__(self, *exc: object) -> None:
        self.ms = (time.perf_counter() - self._start) * 1000
