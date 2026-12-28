"""Unit tests for the typed LLM errors and their classification.

Responses are built by hand; no request is sent.
"""

from datetime import datetime, timezone

import httpx
import pytest

from agent_smith.interfaces import LLMError
from agent_smith.llm.error_classification import (
    QUOTA_ERROR_CODES,
    classify_response,
    classify_transport_error,
    parse_retry_after,
)
from agent_smith.llm.errors import (
    ClassifiedLLMError,
    LLMAuthenticationError,
    LLMDeadlineError,
    LLMForbiddenError,
    LLMInvalidRequestError,
    LLMProviderError,
    LLMQuotaError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMTransportError,
)

NOW = datetime(2026, 12, 28, 12, 0, 0, tzinfo=timezone.utc)
SECRET = "sk-secret-detail"
REQUEST = httpx.Request("POST", "https://llm.example.test/v1/chat/completions")
ALL_TYPES = [
    LLMDeadlineError,
    LLMTimeoutError,
    LLMTransportError,
    LLMRateLimitError,
    LLMQuotaError,
    LLMAuthenticationError,
    LLMForbiddenError,
    LLMInvalidRequestError,
    LLMProviderError,
]


def _response(
    status: int, *, code: str | None = None, field: str = "code", **headers: str
) -> httpx.Response:
    detail: dict[str, object] = {"message": f"provider says {SECRET}"}
    if code is not None:
        detail[field] = code
    return httpx.Response(
        status, headers=headers, json={"error": detail}, request=REQUEST
    )


def _classify(response: httpx.Response) -> ClassifiedLLMError:
    return classify_response(response, provider="test", now=NOW)


# Error types


@pytest.mark.parametrize("kind", ALL_TYPES)
def test_every_type_is_an_llm_error_with_optional_details(
    kind: type[ClassifiedLLMError],
) -> None:
    error = kind("message", requests=1)

    assert isinstance(error, LLMError)
    assert (str(error), error.requests) == ("message", 1)
    assert (error.status, error.retry_after) == (None, None)


# Transport errors


@pytest.mark.parametrize(
    ("exception", "kind", "words"),
    [
        (httpx.ConnectTimeout, LLMTimeoutError, "timed out: ConnectTimeout"),
        (httpx.ReadTimeout, LLMTimeoutError, "timed out: ReadTimeout"),
        (httpx.WriteTimeout, LLMTimeoutError, "timed out: WriteTimeout"),
        (httpx.PoolTimeout, LLMTimeoutError, "timed out: PoolTimeout"),
        (httpx.ConnectError, LLMTransportError, "failed: ConnectError"),
        (httpx.ReadError, LLMTransportError, "failed: ReadError"),
        (httpx.RemoteProtocolError, LLMTransportError, "failed: RemoteProtocolError"),
        (httpx.ProxyError, LLMTransportError, "failed: ProxyError"),
        (httpx.DecodingError, LLMTransportError, "failed: DecodingError"),
        (
            httpx.UnsupportedProtocol,
            LLMInvalidRequestError,
            "cannot be sent: UnsupportedProtocol",
        ),
        (
            httpx.LocalProtocolError,
            LLMInvalidRequestError,
            "cannot be sent: LocalProtocolError",
        ),
    ],
)
def test_transport_errors_are_classified_by_type(
    exception: type[httpx.RequestError],
    kind: type[ClassifiedLLMError],
    words: str,
) -> None:
    error = classify_transport_error(
        exception(f"detail {SECRET}", request=REQUEST), provider="test"
    )

    assert type(error) is kind
    assert str(error) == f"Request to provider 'test' {words}"
    assert (error.requests, error.status, error.retry_after) == (1, None, None)


# Status codes


@pytest.mark.parametrize(
    ("status", "kind", "reason"),
    [
        (301, LLMInvalidRequestError, "unexpected redirect, not followed"),
        (302, LLMInvalidRequestError, "unexpected redirect, not followed"),
        (307, LLMInvalidRequestError, "unexpected redirect, not followed"),
        (308, LLMInvalidRequestError, "unexpected redirect, not followed"),
        (400, LLMInvalidRequestError, "request rejected"),
        (401, LLMAuthenticationError, "credentials rejected"),
        (402, LLMQuotaError, "quota or budget exhausted"),
        (403, LLMForbiddenError, "access forbidden"),
        (404, LLMInvalidRequestError, "endpoint or model not found"),
        (408, LLMTimeoutError, "request timeout"),
        (413, LLMInvalidRequestError, "request rejected"),
        (422, LLMInvalidRequestError, "request rejected"),
        (429, LLMRateLimitError, "rate limit reached"),
        (500, LLMProviderError, "provider failure"),
        (502, LLMProviderError, "provider failure"),
        (503, LLMProviderError, "provider failure"),
        (504, LLMProviderError, "provider failure"),
    ],
)
def test_statuses_are_classified(
    status: int, kind: type[ClassifiedLLMError], reason: str
) -> None:
    error = _classify(_response(status))

    assert type(error) is kind
    assert str(error).startswith(f"Provider 'test' returned HTTP {status}: {reason}")
    assert (error.requests, error.status) == (1, status)
    assert SECRET not in str(error)


@pytest.mark.parametrize("field", ["code", "type"])
@pytest.mark.parametrize("code", sorted(QUOTA_ERROR_CODES))
def test_allowlisted_code_marks_429_as_exhausted_quota(code: str, field: str) -> None:
    error = _classify(_response(429, code=code, field=field))

    assert type(error) is LLMQuotaError
    assert code not in str(error)


@pytest.mark.parametrize(
    "response",
    [
        _response(429, code="rate_limit_exceeded"),
        _response(429, code="INSUFFICIENT_QUOTA"),
        httpx.Response(429, text="insufficient_quota", request=REQUEST),
        httpx.Response(429, json={"error": "insufficient_quota"}, request=REQUEST),
        httpx.Response(429, json=["insufficient_quota"], request=REQUEST),
        httpx.Response(
            429, json={"error": {"code": ["insufficient_quota"]}}, request=REQUEST
        ),
    ],
)
def test_other_429_bodies_are_temporary_rate_limits(response: httpx.Response) -> None:
    assert type(_classify(response)) is LLMRateLimitError


@pytest.mark.parametrize("status", [401, 403])
def test_quota_code_does_not_change_other_statuses(status: int) -> None:
    error = _classify(_response(status, code="insufficient_quota"))

    assert type(error) is not LLMQuotaError


@pytest.mark.parametrize("status", [402, 429, 500, 503])
def test_retry_hint_is_kept_where_it_applies(status: int) -> None:
    error = _classify(_response(status, **{"Retry-After": "30"}))

    assert error.retry_after == 30.0


def test_retry_hint_is_kept_for_exhausted_quota_on_429() -> None:
    response = _response(429, code="insufficient_quota", **{"Retry-After": "30"})

    assert _classify(response).retry_after == 30.0


@pytest.mark.parametrize("status", [302, 400, 401, 403, 404, 408])
def test_retry_hint_is_ignored_where_it_does_not_apply(status: int) -> None:
    error = _classify(_response(status, **{"Retry-After": "30"}))

    assert error.retry_after is None


def test_missing_or_invalid_hint_is_none() -> None:
    assert _classify(_response(429)).retry_after is None
    assert _classify(_response(503, **{"Retry-After": "-5"})).retry_after is None


def test_messages_never_contain_headers_or_body() -> None:
    response = _response(503, code=SECRET, **{"Retry-After": "30", "X-Detail": SECRET})

    assert SECRET not in str(_classify(response))


# Retry-After


@pytest.mark.parametrize(
    ("value", "seconds"),
    [
        ("0", 0.0),
        ("120", 120.0),
        (" 5 ", 5.0),
        ("1.5", 1.5),
        ("Mon, 28 Dec 2026 12:01:30 GMT", 90.0),
        ("Mon, 28 Dec 2026 12:01:30 -0000", 90.0),
        ("Monday, 28-Dec-26 12:01:30 GMT", 90.0),
        ("Mon, 28 Dec 2026 11:59:00 GMT", 0.0),
    ],
)
def test_valid_retry_after_values(value: str, seconds: float) -> None:
    assert parse_retry_after(value, now=NOW) == seconds


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "-1",
        "+5",
        "1e3",
        "inf",
        "nan",
        "Infinity",
        "5s",
        "1.",
        "1" * 400,
        "abc",
        "Mon, 99 Foo 2026 12:00:00 GMT",
        "Mon, 28 Dec 99999 12:00:00 GMT",
    ],
)
def test_invalid_retry_after_values_are_rejected(value: str | None) -> None:
    assert parse_retry_after(value, now=NOW) is None


def test_retry_after_date_defaults_to_the_current_time() -> None:
    assert parse_retry_after("Mon, 01 Jan 2001 00:00:00 GMT") == 0.0
