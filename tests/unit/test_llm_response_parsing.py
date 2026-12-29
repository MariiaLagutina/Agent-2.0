"""Unit tests for parsing OpenAI-compatible chat completion bodies and usage."""

import pytest

from agent_smith.interfaces import Message
from agent_smith.llm.openai_compatible import (
    MESSAGE_OVERHEAD_TOKENS,
    MalformedResponseError,
    ParsedCompletion,
    ProviderReportedError,
    estimate_input_tokens,
    parse_chat_completion,
)

MESSAGES = (
    Message(role="system", content="You write Python."),
    Message(role="user", content="Add two numbers."),
)
MAX_OUTPUT = 256


def _body(content: object = "def add(a, b): ...", usage: object = None) -> object:
    body: dict[str, object] = {
        "model": "provider/model-v2",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
    }
    if usage is not None:
        body["usage"] = usage
    return body


def _parse(body: object) -> ParsedCompletion:
    return parse_chat_completion(body, MESSAGES, max_output_tokens=MAX_OUTPUT)


def test_reported_usage_and_model_are_used_unchanged() -> None:
    body = _body(usage={"prompt_tokens": 12, "completion_tokens": 7})

    assert _parse(body) == ParsedCompletion(
        text="def add(a, b): ...",
        input_tokens=12,
        output_tokens=7,
        usage_estimated=False,
        model="provider/model-v2",
    )


def test_reasoning_tokens_are_not_added_to_completion_tokens() -> None:
    usage = {
        "prompt_tokens": 12,
        "completion_tokens": 107,
        "completion_tokens_details": {"reasoning_tokens": 100},
    }

    assert _parse(_body(usage=usage)).output_tokens == 107


def test_zero_token_counts_are_valid() -> None:
    parsed = _parse(
        _body(content="", usage={"prompt_tokens": 0, "completion_tokens": 0})
    )

    assert (parsed.input_tokens, parsed.output_tokens) == (0, 0)
    assert not parsed.usage_estimated


@pytest.mark.parametrize("content", [None, ""])
def test_null_or_empty_content_gives_empty_text(content: object) -> None:
    parsed = _parse(
        _body(content=content, usage={"prompt_tokens": 3, "completion_tokens": 50})
    )

    assert parsed.text == ""
    assert parsed.output_tokens == 50


def test_only_the_first_choice_is_used() -> None:
    body = _body(content="first")
    body["choices"].append({"message": {"content": "second"}})  # type: ignore[index]

    assert _parse(body).text == "first"


@pytest.mark.parametrize("model", [None, "", "  ", 42])
def test_missing_or_invalid_model_is_none(model: object) -> None:
    body = _body()
    body["model"] = model  # type: ignore[index]

    assert _parse(body).model is None


MISSING = object()  # marks a field left out of the body
INVALID_COUNTS = [-1, 1.5, "12", True, False, [], {}]


@pytest.mark.parametrize("usage", [MISSING, None, {}])
def test_missing_or_null_usage_is_estimated(usage: object) -> None:
    body = _body(content="héllo")
    if usage is not MISSING:
        body["usage"] = usage  # type: ignore[index]

    parsed = _parse(body)

    assert parsed.usage_estimated
    assert parsed.input_tokens == estimate_input_tokens(MESSAGES)
    assert parsed.output_tokens == MAX_OUTPUT


@pytest.mark.parametrize("usage", ["n/a", [], 0, False])
def test_usage_of_an_invalid_type_is_malformed(usage: object) -> None:
    body = _body()
    body["usage"] = usage  # type: ignore[index]

    with pytest.raises(MalformedResponseError, match=r"^Usage is not an object$"):
        _parse(body)


@pytest.mark.parametrize("count", [MISSING, None])
def test_a_missing_or_null_input_count_is_estimated_alone(count: object) -> None:
    usage: dict[str, object] = {"completion_tokens": 7}
    if count is not MISSING:
        usage["prompt_tokens"] = count

    parsed = _parse(_body(usage=usage))

    assert parsed.usage_estimated
    assert parsed.input_tokens == estimate_input_tokens(MESSAGES)
    assert parsed.output_tokens == 7


@pytest.mark.parametrize("count", [MISSING, None])
def test_a_missing_or_null_output_count_is_the_output_limit(count: object) -> None:
    usage: dict[str, object] = {"prompt_tokens": 12}
    if count is not MISSING:
        usage["completion_tokens"] = count

    parsed = _parse(_body(content="x" * 1000, usage=usage))

    assert parsed.usage_estimated
    assert parsed.input_tokens == 12
    assert parsed.output_tokens == MAX_OUTPUT


@pytest.mark.parametrize("field", ["prompt_tokens", "completion_tokens"])
@pytest.mark.parametrize("invalid", INVALID_COUNTS)
def test_an_invalid_count_is_malformed_not_estimated(
    field: str, invalid: object
) -> None:
    usage: dict[str, object] = {"prompt_tokens": 12, "completion_tokens": 7}
    usage[field] = invalid

    with pytest.raises(MalformedResponseError) as raised:
        _parse(_body(usage=usage))

    assert str(raised.value) == (f"Usage field {field} is not a non-negative integer")


def test_usage_error_does_not_repeat_the_value() -> None:
    usage = {"prompt_tokens": "sk-usage-value", "completion_tokens": 7}

    with pytest.raises(MalformedResponseError) as raised:
        _parse(_body(usage=usage))

    assert "sk-usage-value" not in str(raised.value)


def test_input_estimate_counts_utf8_bytes_and_message_overhead() -> None:
    messages = (Message(role="user", content="€"),)  # 3 bytes in UTF-8

    assert estimate_input_tokens(messages) == 4 + 3 + MESSAGE_OVERHEAD_TOKENS
    assert estimate_input_tokens(()) == 0


def test_input_estimate_accepts_lone_surrogates() -> None:
    messages = (Message(role="user", content="\ud800"),)

    assert estimate_input_tokens(messages) == 4 + 3 + MESSAGE_OVERHEAD_TOKENS


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ([], "not a JSON object"),
        ({}, "no choices"),
        ({"choices": []}, "no choices"),
        ({"choices": "text"}, "no choices"),
        ({"choices": ["text"]}, "no message"),
        ({"choices": [{"text": "legacy"}]}, "no message"),
        ({"choices": [{"message": {"role": "assistant"}}]}, "no content field"),
        ({"choices": [{"message": {"content": ["part"]}}]}, "neither a string"),
    ],
)
def test_malformed_bodies_are_rejected(body: object, reason: str) -> None:
    with pytest.raises(MalformedResponseError, match=reason):
        _parse(body)


def test_error_message_does_not_repeat_the_body() -> None:
    body = {"choices": [{"message": {"content": {"secret": "sk-body-value"}}}]}

    with pytest.raises(MalformedResponseError) as raised:
        _parse(body)

    assert "sk-body-value" not in str(raised.value)


PROVIDER_ERROR = {"code": 502, "message": "provider-body-detail"}
VALID_CHOICE = {"message": {"role": "assistant", "content": "answer"}}


@pytest.mark.parametrize(
    "body",
    [
        {"error": PROVIDER_ERROR},
        {"error": PROVIDER_ERROR, "choices": [VALID_CHOICE]},
        {"error": "provider-body-detail", "choices": [VALID_CHOICE]},
        {"error": {}, "choices": [VALID_CHOICE]},
    ],
)
def test_an_envelope_error_is_never_a_completion(body: object) -> None:
    with pytest.raises(ProviderReportedError, match=r"^Response envelope") as raised:
        _parse(body)

    assert "provider-body-detail" not in str(raised.value)


@pytest.mark.parametrize(
    "choice",
    [
        {**VALID_CHOICE, "error": PROVIDER_ERROR},
        {"error": PROVIDER_ERROR, "finish_reason": "error"},
        {"message": {"content": ""}, "finish_reason": "error"},
    ],
)
def test_a_first_choice_error_is_never_a_completion(choice: object) -> None:
    with pytest.raises(ProviderReportedError, match=r"^First choice") as raised:
        _parse({"choices": [choice]})

    assert "provider-body-detail" not in str(raised.value)


def test_null_errors_and_errors_after_the_first_choice_are_ignored() -> None:
    body = {
        "error": None,
        "choices": [
            {**VALID_CHOICE, "error": None, "finish_reason": "stop"},
            {"error": PROVIDER_ERROR, "finish_reason": "error"},
        ],
    }

    assert _parse(body).text == "answer"
