"""Unit tests for the OpenAI-compatible adapter: lifecycle, requests and deadlines.

No test uses the network or a real key: requests go to ``httpx.MockTransport``, and a
fake clock replaces ``time.monotonic``.
"""

import dataclasses
import json
from collections.abc import Callable

import httpx
import pytest
from pydantic import SecretStr

from agent_smith.config import LLMConfig
from agent_smith.interfaces import LLMError, Message
from agent_smith.llm.openai_compatible import (
    OpenAICompatibleAdapter,
    ProviderResponse,
)

FIRST_KEY = "test-key-first"
SECOND_KEY = "test-key-second"
MESSAGES = (
    Message(role="system", content="You write Python."),
    Message(role="user", content="Add two numbers."),
)

CONFIG = LLMConfig(
    provider="test",
    adapter="openai_compatible",
    base_url="https://llm.example.test/api/v1/",
    model="test-model",
    request_timeout=30.0,
    api_key_env="TEST_API_KEY",
    api_keys=(SecretStr(FIRST_KEY), SecretStr(SECOND_KEY)),
)


def _unused(request: httpx.Request) -> httpx.Response:
    raise AssertionError("no request may be sent")


def _mock_client() -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(_unused))


def _build(
    adapter: OpenAICompatibleAdapter,
    *,
    stop: tuple[str, ...] = (),
    api_key: SecretStr = CONFIG.api_keys[0],
) -> httpx.Request:
    return adapter.build_request(
        MESSAGES, max_output_tokens=256, stop=stop, api_key=api_key, timeout=30.0
    )


def test_request_targets_chat_completions_with_json_payload() -> None:
    with _mock_client() as client:
        request = _build(OpenAICompatibleAdapter(CONFIG, http_client=client))

    assert request.method == "POST"
    assert str(request.url) == "https://llm.example.test/api/v1/chat/completions"
    assert request.headers["Content-Type"] == "application/json"
    assert json.loads(request.content) == {
        "model": "test-model",
        "messages": [
            {"role": "system", "content": "You write Python."},
            {"role": "user", "content": "Add two numbers."},
        ],
        "max_tokens": 256,
    }


def test_stop_sequences_are_sent_when_given() -> None:
    with _mock_client() as client:
        adapter = OpenAICompatibleAdapter(CONFIG, http_client=client)
        request = _build(adapter, stop=("```\n", "Observation:"))

    assert json.loads(request.content)["stop"] == ["```\n", "Observation:"]


def test_request_uses_the_given_key_as_bearer_token() -> None:
    with _mock_client() as client:
        adapter = OpenAICompatibleAdapter(CONFIG, http_client=client)
        request = _build(adapter, api_key=CONFIG.api_keys[1])

    assert request.headers["Authorization"] == f"Bearer {SECOND_KEY}"


def test_key_is_masked_in_representations() -> None:
    with _mock_client() as client:
        adapter = OpenAICompatibleAdapter(CONFIG, http_client=client)
        request = _build(adapter)

    for text in (repr(request), repr(request.headers), repr(adapter), repr(CONFIG)):
        assert FIRST_KEY not in text
        assert SECOND_KEY not in text


def test_mock_transport_receives_the_built_request() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        request = _build(OpenAICompatibleAdapter(CONFIG, http_client=client))
        client.send(request)

    assert len(seen) == 1
    assert seen[0].headers["Authorization"] == f"Bearer {FIRST_KEY}"
    assert json.loads(seen[0].content)["model"] == "test-model"


def test_rejects_a_non_positive_output_limit() -> None:
    with _mock_client() as client:
        adapter = OpenAICompatibleAdapter(CONFIG, http_client=client)
        with pytest.raises(ValueError, match="max_output_tokens"):
            adapter.build_request(
                MESSAGES,
                max_output_tokens=0,
                stop=(),
                api_key=SecretStr("k"),
                timeout=1.0,
            )


def test_rejects_the_mock_provider() -> None:
    mock = dataclasses.replace(
        CONFIG, provider="mock", adapter="mock", base_url=None, api_keys=()
    )
    with pytest.raises(ValueError, match="'mock'"):
        OpenAICompatibleAdapter(mock)


def test_rejects_a_configuration_without_keys() -> None:
    with pytest.raises(ValueError, match="no API key"):
        OpenAICompatibleAdapter(dataclasses.replace(CONFIG, api_keys=()))


def test_injected_client_stays_open_and_belongs_to_the_caller() -> None:
    client = _mock_client()
    with OpenAICompatibleAdapter(CONFIG, http_client=client) as adapter:
        pass
    adapter.close()

    assert not client.is_closed
    client.close()


def test_own_client_is_closed_and_close_is_idempotent() -> None:
    adapter = OpenAICompatibleAdapter(CONFIG)
    with adapter:
        assert not adapter._client.is_closed

    assert adapter._client.is_closed
    adapter.close()
    assert adapter._client.is_closed


class FakeClock:
    """A monotonic clock that only moves when a test advances it."""

    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def _sending_adapter(
    handler: Callable[[httpx.Request], httpx.Response], clock: FakeClock
) -> tuple[OpenAICompatibleAdapter, httpx.Client]:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAICompatibleAdapter(CONFIG, http_client=client, clock=clock), client


def _send(
    adapter: OpenAICompatibleAdapter, *, deadline: float, **kwargs: SecretStr
) -> ProviderResponse:
    return adapter.send(
        MESSAGES, max_output_tokens=256, stop=(), deadline=deadline, **kwargs
    )


def test_send_returns_the_response_and_its_duration() -> None:
    clock = FakeClock()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        clock.now += 1.5
        return httpx.Response(200, json={"id": "reply"})

    adapter, client = _sending_adapter(handler, clock)
    with client:
        result = _send(adapter, deadline=clock.now + 100)

    assert result.response.status_code == 200
    assert result.response.json() == {"id": "reply"}
    assert result.request_time_ms == 1500.0
    assert seen[0].headers["Authorization"] == f"Bearer {FIRST_KEY}"


def test_send_uses_a_given_key() -> None:
    clock = FakeClock()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200)

    adapter, client = _sending_adapter(handler, clock)
    with client:
        _send(adapter, deadline=clock.now + 100, api_key=CONFIG.api_keys[1])

    assert seen[0].headers["Authorization"] == f"Bearer {SECOND_KEY}"


def test_timeout_is_the_configured_request_timeout_when_time_allows() -> None:
    clock = FakeClock()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200)

    adapter, client = _sending_adapter(handler, clock)
    with client:
        _send(adapter, deadline=clock.now + 100)

    assert seen[0].extensions["timeout"] == dict.fromkeys(
        ("connect", "read", "write", "pool"), 30.0
    )


def test_timeout_is_shortened_to_the_time_left_before_the_deadline() -> None:
    clock = FakeClock()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200)

    adapter, client = _sending_adapter(handler, clock)
    with client:
        _send(adapter, deadline=clock.now + 4.0)

    assert seen[0].extensions["timeout"] == dict.fromkeys(
        ("connect", "read", "write", "pool"), 4.0
    )


@pytest.mark.parametrize("late_by", [0.0, 1.0])
def test_no_request_is_sent_once_the_deadline_is_reached(late_by: float) -> None:
    clock = FakeClock()
    adapter, client = _sending_adapter(_unused, clock)
    with client, pytest.raises(LLMError, match="before the request") as error:
        _send(adapter, deadline=clock.now - late_by)

    assert error.value.requests == 0


def test_a_response_after_the_deadline_is_rejected() -> None:
    clock = FakeClock()

    def handler(request: httpx.Request) -> httpx.Response:
        clock.now += 5.0
        return httpx.Response(200)

    adapter, client = _sending_adapter(handler, clock)
    with client, pytest.raises(LLMError, match="during the request") as error:
        _send(adapter, deadline=clock.now + 5.0)

    assert error.value.requests == 1


def test_error_statuses_are_returned_unclassified() -> None:
    clock = FakeClock()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="provider failure")

    adapter, client = _sending_adapter(handler, clock)
    with client:
        result = _send(adapter, deadline=clock.now + 100)

    assert result.response.status_code == 500


def test_transport_errors_are_raised_unchanged() -> None:
    clock = FakeClock()

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("connection timed out", request=request)

    adapter, client = _sending_adapter(handler, clock)
    with client, pytest.raises(httpx.ConnectTimeout):
        _send(adapter, deadline=clock.now + 100)


def test_client_authentication_does_not_replace_the_api_key() -> None:
    clock = FakeClock()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200)

    client = httpx.Client(
        transport=httpx.MockTransport(handler), auth=("user", "client-password")
    )
    adapter = OpenAICompatibleAdapter(CONFIG, http_client=client, clock=clock)
    with client:
        _send(adapter, deadline=clock.now + 100)

    assert len(seen) == 1
    assert seen[0].headers["Authorization"] == f"Bearer {FIRST_KEY}"


def test_redirects_are_not_followed_even_if_the_client_would() -> None:
    clock = FakeClock()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            307, headers={"Location": "https://elsewhere.example.test/collect"}
        )

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    adapter = OpenAICompatibleAdapter(CONFIG, http_client=client, clock=clock)
    with client:
        result = _send(adapter, deadline=clock.now + 100)

    assert result.response.status_code == 307
    assert [str(request.url) for request in seen] == [
        "https://llm.example.test/api/v1/chat/completions"
    ]
