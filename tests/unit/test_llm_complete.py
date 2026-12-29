"""Unit tests for ``OpenAICompatibleAdapter.complete``, the ``LLMClient`` contract.

Requests go to ``httpx.MockTransport``; a fake clock replaces ``time.monotonic``.
"""

import json
import logging
from collections.abc import Callable

import httpx
import pytest
from pydantic import SecretStr

from agent_smith.config import LLMConfig
from agent_smith.interfaces import LLMClient, LLMError, LLMReply, Message
from agent_smith.llm.errors import (
    ClassifiedLLMError,
    LLMAuthenticationError,
    LLMDeadlineError,
    LLMProviderError,
    LLMQuotaError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from agent_smith.llm.openai_compatible import (
    OpenAICompatibleAdapter,
    estimate_input_tokens,
)

KEY = "test-key-secret-value"
MESSAGES = (Message(role="user", content="Add two numbers."),)
CONFIG = LLMConfig(
    provider="test",
    adapter="openai_compatible",
    base_url="https://llm.example.test/api/v1/",
    model="test-model",
    request_timeout=30.0,
    api_key_env="TEST_API_KEY",
    api_keys=(SecretStr(KEY),),
)
SECRETS = (KEY, "provider-body-detail", "Add two numbers")


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _complete(
    handler: Callable[[httpx.Request], httpx.Response],
    clock: FakeClock | None = None,
    *,
    deadline_in: float = 100.0,
) -> LLMReply:
    clock = FakeClock() if clock is None else clock
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        adapter = OpenAICompatibleAdapter(CONFIG, http_client=client, clock=clock)
        return adapter.complete(
            MESSAGES,
            max_output_tokens=64,
            stop=("```\n",),
            deadline=clock.now + deadline_in,
        )


def _reply(**body: object) -> Callable[[httpx.Request], httpx.Response]:
    content = {"choices": [{"message": {"content": "answer"}}], **body}
    return lambda request: httpx.Response(200, json=content)


def _assert_sanitized(error: LLMError) -> None:
    message = str(error)
    assert not any(secret in message for secret in SECRETS)
    assert error.__cause__ is None
    assert error.__suppress_context__


def test_adapter_is_an_llm_client() -> None:
    with httpx.Client() as client:
        adapter: LLMClient = OpenAICompatibleAdapter(CONFIG, http_client=client)
    assert callable(adapter.complete)


def test_reply_carries_text_usage_duration_and_identification() -> None:
    clock = FakeClock()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        clock.now += 0.25
        return httpx.Response(
            200,
            json={
                "model": "test-model-2026-01",
                "choices": [{"message": {"content": "answer"}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 5},
            },
        )

    reply = _complete(handler, clock)

    assert reply == LLMReply(
        text="answer",
        input_tokens=11,
        output_tokens=5,
        request_time_ms=250.0,
        retries=0,
        api_url="https://llm.example.test/api/v1",
        model_name="test-model-2026-01",
    )
    payload = json.loads(seen[0].content)
    assert (payload["max_tokens"], payload["stop"]) == (64, ["```\n"])


def test_configured_model_identifies_the_reply_when_none_is_reported() -> None:
    reply = _complete(_reply(usage={"prompt_tokens": 1, "completion_tokens": 1}))

    assert reply.model_name == "test-model"


def test_null_content_is_an_empty_reply() -> None:
    body = {"choices": [{"message": {"content": None}}], "usage": {}}
    reply = _complete(lambda request: httpx.Response(200, json=body))

    assert reply.text == ""


def test_missing_usage_is_estimated_and_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="agent_smith.llm.openai_compatible"):
        reply = _complete(_reply())

    assert reply.input_tokens == estimate_input_tokens(MESSAGES)
    assert reply.output_tokens == 64
    assert "did not report complete token usage" in caplog.text
    assert not any(secret in caplog.text for secret in SECRETS)


def test_reported_usage_logs_no_warning(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        _complete(_reply(usage={"prompt_tokens": 1, "completion_tokens": 1}))

    assert caplog.text == ""


@pytest.mark.parametrize(
    ("status", "code", "kind"),
    [
        (401, None, LLMAuthenticationError),
        (429, None, LLMRateLimitError),
        (429, "insufficient_quota", LLMQuotaError),
        (503, None, LLMProviderError),
    ],
)
def test_error_status_raises_its_typed_error(
    status: int, code: str | None, kind: type[ClassifiedLLMError]
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        detail = {"message": f"provider-body-detail {KEY}", "code": code}
        return httpx.Response(
            status, headers={"Retry-After": "7"}, json={"error": detail}
        )

    with pytest.raises(kind) as raised:
        _complete(handler)

    assert raised.value.requests == 1
    assert raised.value.status == status
    assert str(raised.value).startswith(f"Provider 'test' returned HTTP {status}: ")
    assert "insufficient_quota" not in str(raised.value)
    assert not any(secret in str(raised.value) for secret in SECRETS)


def test_retry_hint_reaches_the_caller() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "7"})

    with pytest.raises(LLMRateLimitError) as raised:
        _complete(handler)

    assert raised.value.retry_after == 7.0


def test_transport_timeout_is_a_typed_sanitized_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout(f"provider-body-detail {KEY}", request=request)

    with pytest.raises(LLMTimeoutError, match="timed out: ConnectTimeout") as raised:
        _complete(handler)

    assert (raised.value.requests, raised.value.status) == (1, None)
    _assert_sanitized(raised.value)


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (b"provider-body-detail", "not JSON"),
        (b"\xff\xfe\xfa", "not JSON"),
        (b'{"choices": []}', "malformed response: Response has no choices"),
        (
            b'{"choices": [{"message": {"refusal": "provider-body-detail"}}]}',
            "malformed response: Message has no content field",
        ),
        (
            b'{"choices": [{"message": {"content": "answer"}}],'
            b' "usage": {"prompt_tokens": "provider-body-detail"}}',
            "malformed response: Usage field prompt_tokens is not",
        ),
        (
            b'{"choices": [{"message": {"content": "answer"}}],'
            b' "usage": "provider-body-detail"}',
            "malformed response: Usage is not an object",
        ),
    ],
)
def test_unusable_body_is_a_provider_error(body: bytes, reason: str) -> None:
    with pytest.raises(LLMProviderError, match=reason) as raised:
        _complete(lambda request: httpx.Response(200, content=body))

    assert (raised.value.requests, raised.value.status) == (1, 200)
    _assert_sanitized(raised.value)


@pytest.mark.parametrize(
    ("body", "where"),
    [
        (
            {
                "error": {
                    "code": "insufficient_quota",
                    "message": "provider-body-detail",
                }
            },
            "Response envelope",
        ),
        (
            {"choices": [{"message": {"content": "answer"}, "finish_reason": "error"}]},
            "First choice",
        ),
    ],
)
def test_success_status_with_a_reported_error_is_a_provider_error(
    body: object, where: str
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body, headers={"Retry-After": "7"})

    with pytest.raises(LLMProviderError, match="reported an error") as raised:
        _complete(handler)

    assert where in str(raised.value)
    assert "insufficient_quota" not in str(raised.value)
    assert (raised.value.requests, raised.value.status) == (1, 200)
    assert raised.value.retry_after is None
    _assert_sanitized(raised.value)


def test_deadline_errors_keep_their_request_counts() -> None:
    def unused(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request may be sent")

    with pytest.raises(LLMDeadlineError, match="before the request") as before:
        _complete(unused, deadline_in=0.0)

    clock = FakeClock()

    def slow(request: httpx.Request) -> httpx.Response:
        clock.now += 10.0
        return _reply()(request)

    with pytest.raises(LLMDeadlineError, match="during the request") as during:
        _complete(slow, clock, deadline_in=5.0)

    assert (before.value.requests, during.value.requests) == (0, 1)


def test_invalid_output_limit_is_a_caller_error() -> None:
    clock = FakeClock()
    with httpx.Client() as client:
        adapter = OpenAICompatibleAdapter(CONFIG, http_client=client, clock=clock)
        with pytest.raises(ValueError, match="max_output_tokens"):
            adapter.complete(
                MESSAGES, max_output_tokens=0, stop=(), deadline=clock.now + 10
            )
