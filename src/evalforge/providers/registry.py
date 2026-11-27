"""Maps provider type names to adapter classes. Third parties can register their own."""

from __future__ import annotations

from evalforge.core.models import ProviderSpec
from evalforge.errors import ConfigurationError
from evalforge.providers.anthropic import AnthropicProvider
from evalforge.providers.base import Provider
from evalforge.providers.gemini import GeminiProvider
from evalforge.providers.http import CustomHTTPProvider
from evalforge.providers.mock import MockProvider
from evalforge.providers.ollama import OllamaProvider
from evalforge.providers.openai_compat import OpenAICompatibleProvider

_REGISTRY: dict[str, type[Provider]] = {
    "mock": MockProvider,
    "openai": OpenAICompatibleProvider,
    "anthropic": AnthropicProvider,
    "gemini": GeminiProvider,
    "ollama": OllamaProvider,
    "http": CustomHTTPProvider,
}


def register_provider(type_name: str, cls: type[Provider]) -> None:
    if not issubclass(cls, Provider):
        raise TypeError("provider class must subclass evalforge.providers.base.Provider")
    _REGISTRY[type_name] = cls


def available_provider_types() -> list[str]:
    return sorted(_REGISTRY)


def build_provider(spec: ProviderSpec) -> Provider:
    cls = _REGISTRY.get(spec.type)
    if cls is None:
        known = ", ".join(available_provider_types())
        raise ConfigurationError(f"Unknown provider type '{spec.type}'. Available: {known}")
    return cls(spec)
