"""Shared HTTP plumbing for remote providers: one client, consistent error mapping."""

from __future__ import annotations

from typing import Any

import httpx

from evalforge.errors import ProviderError, ProviderTimeoutError, RateLimitError
from evalforge.providers.netguard import check_url
from evalforge.utils.redact import redact_text

_MAX_ERROR_BODY = 500


def _retry_after(response: httpx.Response) -> float | None:
    raw = response.headers.get("retry-after")
    if not raw:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        return None


async def post_json(
    client: httpx.AsyncClient,
    url: str,
    *,
    json: dict[str, Any],
    headers: dict[str, str] | None = None,
    timeout: float,
    provider_name: str,
) -> dict[str, Any]:
    """POST and decode JSON, mapping transport/HTTP failures to EvalForge errors.

    Error messages are redacted and truncated so secrets in echoed bodies never surface.
    """
    check_url(url)  # SSRF guard: blocks metadata/link-local (and private, if configured)
    try:
        response = await client.post(url, json=json, headers=headers, timeout=timeout)
    except httpx.TimeoutException as exc:
        raise ProviderTimeoutError(f"{provider_name}: request timed out after {timeout}s") from exc
    except httpx.TransportError as exc:
        raise ProviderError(
            f"{provider_name}: connection error ({type(exc).__name__})", retryable=True
        ) from exc

    if response.status_code == 429:
        raise RateLimitError(f"{provider_name}: rate limited", retry_after=_retry_after(response))
    if response.status_code >= 400:
        body = redact_text(response.text[:_MAX_ERROR_BODY])
        raise ProviderError(
            f"{provider_name}: HTTP {response.status_code}: {body}",
            retryable=response.status_code >= 500 or response.status_code == 408,
            status_code=response.status_code,
            retry_after=_retry_after(response),
        )
    try:
        data = response.json()
    except ValueError as exc:
        raise ProviderError(f"{provider_name}: response was not valid JSON") from exc
    if not isinstance(data, dict):
        raise ProviderError(f"{provider_name}: unexpected response shape")
    return data


class HttpProviderMixin:
    """Lazily creates and reuses a single AsyncClient per provider instance."""

    _client: httpx.AsyncClient | None = None

    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(follow_redirects=False)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
