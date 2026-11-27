"""Public exception hierarchy.

Every error raised intentionally by EvalForge derives from :class:`EvalForgeError`
so SDK users can catch a single base class.
"""

from __future__ import annotations


class EvalForgeError(Exception):
    """Base class for all EvalForge errors."""


class ConfigurationError(EvalForgeError):
    """Invalid or missing configuration."""


class NotFoundError(EvalForgeError):
    """A requested resource does not exist (or is not visible to the caller)."""


class ConflictError(EvalForgeError):
    """A resource already exists or the request conflicts with current state."""


class AuthorizationError(EvalForgeError):
    """The caller is not allowed to perform the action."""


class DatasetValidationError(EvalForgeError):
    """A dataset or test case failed validation.

    ``errors`` holds human-readable messages, each pointing at the offending
    line or field where possible.
    """

    def __init__(self, message: str, errors: list[str] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or []

    def __str__(self) -> str:
        base = super().__str__()
        if not self.errors:
            return base
        shown = "\n".join(f"  - {e}" for e in self.errors[:20])
        more = f"\n  ... and {len(self.errors) - 20} more" if len(self.errors) > 20 else ""
        return f"{base}\n{shown}{more}"


class ProviderError(EvalForgeError):
    """A model provider call failed.

    ``retryable`` tells the runner whether retrying can reasonably succeed
    (rate limits, timeouts, 5xx) or not (bad request, auth failure).
    """

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        status_code: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code
        self.retry_after = retry_after


class ProviderTimeoutError(ProviderError):
    def __init__(self, message: str = "Provider request timed out") -> None:
        super().__init__(message, retryable=True)


class RateLimitError(ProviderError):
    def __init__(self, message: str = "Provider rate limit hit", retry_after: float | None = None):
        super().__init__(message, retryable=True, status_code=429, retry_after=retry_after)


class EvaluatorError(EvalForgeError):
    """An evaluator could not produce a score."""


class SecurityScanNotAuthorizedError(AuthorizationError):
    """Active security testing was requested without explicit authorization."""
