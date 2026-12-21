"""Tests of the shared LLM message and reply types."""

import dataclasses

import pytest

from agent_smith.interfaces import LLMReply, Message


def _make_message() -> Message:
    return Message(role="user", content="Write a function.")


def _make_reply() -> LLMReply:
    return LLMReply(
        text="def f() -> int:\n    return 1",
        input_tokens=120,
        output_tokens=45,
        request_time_ms=310.5,
        retries=1,
        api_url="https://api.example.com/v1",
        model_name="test-model",
    )


def test_message_fields_and_value_equality() -> None:
    msg = _make_message()
    assert msg.role == "user"
    assert msg.content == "Write a function."
    assert msg == _make_message()
    assert msg != Message(role="assistant", content="Write a function.")
    assert msg != Message(role="user", content="Different content.")


def test_llm_reply_fields_and_value_equality() -> None:
    reply = _make_reply()
    assert reply.text == "def f() -> int:\n    return 1"
    assert reply.input_tokens == 120
    assert reply.output_tokens == 45
    assert reply.request_time_ms == 310.5
    assert reply.retries == 1
    assert reply.api_url == "https://api.example.com/v1"
    assert reply.model_name == "test-model"
    assert reply == _make_reply()
    assert reply != dataclasses.replace(reply, retries=2)


@pytest.mark.parametrize(
    ("instance", "field", "value"),
    [
        (_make_message(), "role", "assistant"),
        (_make_message(), "content", "updated"),
        (_make_reply(), "text", "updated"),
        (_make_reply(), "retries", 2),
    ],
)
def test_interfaces_are_frozen(
    instance: Message | LLMReply,
    field: str,
    value: object,
) -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(instance, field, value)


def test_interfaces_are_hashable() -> None:
    msg_a = _make_message()
    msg_b = _make_message()
    msg_c = Message(role="system", content="Be concise.")
    assert hash(msg_a) == hash(msg_b)
    messages = {msg_a, msg_b, msg_c}
    assert len(messages) == 2
    assert msg_a in messages

    reply_a = _make_reply()
    reply_b = _make_reply()
    reply_c = dataclasses.replace(reply_a, model_name="other-model")
    assert hash(reply_a) == hash(reply_b)
    replies = {reply_a, reply_b, reply_c}
    assert len(replies) == 2
    assert reply_a in replies
