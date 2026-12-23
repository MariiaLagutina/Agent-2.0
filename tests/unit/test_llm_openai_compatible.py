"""Unit tests for the OpenAI-compatible adapter: client lifecycle and requests.

No test uses the network or a real key: requests go to ``httpx.MockTransport``.
"""

import dataclasses
import json

import httpx
import pytest
from pydantic import SecretStr

from agent_smith.config import LLMConfig
from agent_smith.interfaces import Message
from agent_smith.llm.openai_compatible import OpenAICompatibleAdapter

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
        MESSAGES, max_output_tokens=256, stop=stop, api_key=api_key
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
