"""Tests for the deterministic LLM and sandbox fakes."""

import pytest

from agent_smith.fakes import FakeLLMClient, FakeSandbox
from agent_smith.interfaces import (
    ExecutionResult,
    LLMClient,
    LLMError,
    LLMReply,
    Message,
    Sandbox,
    SandboxFailure,
    Status,
)


def test_fake_llm_returns_scripted_reply_and_records_request() -> None:
    reply = LLMReply("answer", 12, 4, 3.5, 0, "fake://llm", "scripted")
    messages = (Message("user", "question"),)
    fake_client = FakeLLMClient([reply])
    client: LLMClient = fake_client

    result = client.complete(
        messages, max_output_tokens=20, stop=["END"], deadline=10.0
    )

    assert result is reply
    assert fake_client.calls == [(messages, 20, ("END",), 10.0)]


def test_fake_llm_raises_scripted_error() -> None:
    error = LLMError("scripted failure", requests=2)
    client = FakeLLMClient([error])

    with pytest.raises(LLMError, match="scripted failure") as raised:
        client.complete([], max_output_tokens=20, stop=[], deadline=10.0)

    assert raised.value is error
    assert raised.value.requests == 2


def test_fake_llm_fails_clearly_when_script_is_exhausted() -> None:
    client = FakeLLMClient([])

    with pytest.raises(AssertionError, match="no scripted outcome left"):
        client.complete([], max_output_tokens=20, stop=[], deadline=10.0)


def test_fake_sandbox_returns_scripted_observations_and_records_calls() -> None:
    error_result = ExecutionResult(Status.ERROR, "NameError")
    success_result = ExecutionResult(Status.OK, "printed", final_answer="42")
    fake_sandbox = FakeSandbox(
        [error_result, success_result],
        manual="sandbox manual",
    )
    sandbox: Sandbox = fake_sandbox

    assert sandbox.manual == "sandbox manual"
    assert sandbox.execute("first()", deadline=5.0) is error_result
    assert sandbox.execute("second()", deadline=6.0) is success_result
    assert fake_sandbox.calls == [("first()", 5.0), ("second()", 6.0)]

    sandbox.close()

    assert fake_sandbox.closed
    assert fake_sandbox.close_calls == 1


def test_fake_sandbox_raises_scripted_infrastructure_failure() -> None:
    failure = SandboxFailure("worker unavailable")
    sandbox = FakeSandbox([failure], manual="")

    with pytest.raises(SandboxFailure, match="worker unavailable") as raised:
        sandbox.execute("code", deadline=5.0)

    assert raised.value is failure


def test_fake_sandbox_fails_clearly_when_script_is_exhausted() -> None:
    sandbox = FakeSandbox([], manual="")

    with pytest.raises(AssertionError, match="no scripted outcome left"):
        sandbox.execute("unexpected", deadline=5.0)
