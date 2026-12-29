"""Classify failed provider requests into the typed errors of ``llm.errors``.

Pure functions: they read an ``httpx`` exception or an unsuccessful response and
return an error to raise, without retrying, waiting or logging. Only the status,
the ``Retry-After`` header and an allowlisted error code are read; the code only
selects the error type and never appears in it.
"""

import math
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

from agent_smith.llm.errors import (
    ClassifiedLLMError,
    LLMAuthenticationError,
    LLMForbiddenError,
    LLMInvalidRequestError,
    LLMProviderError,
    LLMQuotaError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMTransportError,
)

# Structured error codes that mark exhausted quota rather than a temporary rate
# limit on HTTP 429, as documented by OpenAI for ``error.code`` and ``error.type``.
QUOTA_ERROR_CODES = frozenset({"insufficient_quota"})

# RFC 9110 delay-seconds is an integer; a decimal fraction is tolerated. No sign,
# exponent, "inf" or "nan": float() would accept those.
_DELAY_SECONDS = re.compile(r"\d+(\.\d+)?")


def classify_transport_error(
    error: httpx.HTTPError, *, provider: str
) -> ClassifiedLLMError:
    """Classify an exception raised by ``httpx`` while sending one request."""
    name = type(error).__name__
    # TimeoutException and the protocol errors below are TransportError subclasses:
    # check them first.
    if isinstance(error, httpx.TimeoutException):
        return LLMTimeoutError(
            f"Request to provider '{provider}' timed out: {name}", requests=1
        )
    if isinstance(error, httpx.UnsupportedProtocol | httpx.LocalProtocolError):
        return LLMInvalidRequestError(
            f"Request to provider '{provider}' cannot be sent: {name}", requests=1
        )
    return LLMTransportError(
        f"Request to provider '{provider}' failed: {name}", requests=1
    )


def classify_response(
    response: httpx.Response, *, provider: str, now: datetime | None = None
) -> ClassifiedLLMError:
    """Classify an unsuccessful response (any status outside 2xx).

    ``now`` is the wall-clock time for a ``Retry-After`` HTTP date; it defaults to
    the current UTC time. The retry hint is kept for rate limits, quota errors and
    provider failures, the statuses for which it means "try again later".
    """
    status = response.status_code

    def error(
        kind: type[ClassifiedLLMError], reason: str, *, hint: bool = False
    ) -> ClassifiedLLMError:
        retry_after = (
            parse_retry_after(response.headers.get("Retry-After"), now=now)
            if hint
            else None
        )
        return kind(
            f"Provider '{provider}' returned HTTP {status}: {reason}",
            requests=1,
            status=status,
            retry_after=retry_after,
        )

    if 300 <= status < 400:
        return error(
            LLMInvalidRequestError, "unexpected redirect, not followed; check the URL"
        )
    if status == 401:
        return error(LLMAuthenticationError, "credentials rejected")
    if status == 402:
        return error(LLMQuotaError, "quota or budget exhausted", hint=True)
    if status == 403:
        return error(LLMForbiddenError, "access forbidden")
    if status == 404:
        return error(LLMInvalidRequestError, "endpoint or model not found")
    if status == 408:
        return error(LLMTimeoutError, "request timeout")
    if status == 429:
        if _error_code(response) in QUOTA_ERROR_CODES:
            return error(LLMQuotaError, "quota or budget exhausted", hint=True)
        return error(LLMRateLimitError, "rate limit reached", hint=True)
    if 400 <= status < 500:
        return error(LLMInvalidRequestError, "request rejected")
    return error(LLMProviderError, "provider failure", hint=True)


def parse_retry_after(
    value: str | None, *, now: datetime | None = None
) -> float | None:
    """Return the ``Retry-After`` delay in seconds, or ``None`` if it is not valid.

    Accepts non-negative delay-seconds and HTTP dates. A date in the past gives
    0.0. Negative, non-finite and malformed values give ``None``.
    """
    if value is None:
        return None
    value = value.strip()
    if _DELAY_SECONDS.fullmatch(value):
        seconds = float(value)
        return seconds if math.isfinite(seconds) else None
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if when.tzinfo is None:  # "-0000": UTC, by RFC 5322
        when = when.replace(tzinfo=timezone.utc)
    current = datetime.now(timezone.utc) if now is None else now
    return max(0.0, (when - current).total_seconds())


def _error_code(response: httpx.Response) -> str | None:
    """Return ``error.code`` or ``error.type`` if it is an allowlisted code."""
    try:
        body = response.json()
    except ValueError:
        return None
    detail = body.get("error") if isinstance(body, dict) else None
    if not isinstance(detail, dict):
        return None
    for field in ("code", "type"):
        code = detail.get(field)
        if isinstance(code, str) and code in QUOTA_ERROR_CODES:
            return code
    return None
