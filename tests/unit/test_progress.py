"""Tests for safe model-request progress feedback."""

from io import StringIO

import pytest

from agent_smith.fakes import FakeLLMClient
from agent_smith.interfaces import LLMError, LLMReply, Message
from agent_smith.progress import ProgressLLMClient


def test_progress_client_reports_waiting_and_completion() -> None:
    stream = StringIO()
    reply = LLMReply("answer", 4, 2, 1.5, 0, "fake://llm", "scripted")
    client = ProgressLLMClient(FakeLLMClient([reply]), stream=stream)

    result = client.complete(
        [Message("user", "question")],
        max_output_tokens=10,
        stop=(),
        deadline=5.0,
    )

    assert result is reply
    assert stream.getvalue().splitlines() == [
        "Waiting for model response...",
        "Model request completed.",
    ]


def test_progress_client_reports_generic_failure_without_error_details() -> None:
    stream = StringIO()
    client = ProgressLLMClient(
        FakeLLMClient([LLMError("private response detail", requests=1)]),
        stream=stream,
    )

    with pytest.raises(LLMError, match="private response detail"):
        client.complete(
            [Message("user", "question")],
            max_output_tokens=10,
            stop=(),
            deadline=5.0,
        )

    output = stream.getvalue()
    assert output.splitlines() == [
        "Waiting for model response...",
        "Model request failed.",
    ]
    assert "private response detail" not in output
