"""CLI compatibility with the typed LLM errors, without changing the CLI.

The CLI builds its fake LLM itself, so these tests replace the fake's factory to
script a typed failure, then check the CLI's existing behaviour: exit code 1,
generic progress feedback on stderr, nothing on stdout and no error details.
"""

import io
import json
from pathlib import Path

import pytest

from agent_smith import cli
from agent_smith.fakes import FakeLLMClient
from agent_smith.interfaces import LLMReply, Message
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
from agent_smith.progress import ProgressLLMClient

DETAIL = "sk-cli-error-detail"
TYPES = [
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


def _task_file(tmp_path: Path) -> Path:
    task_file = tmp_path / "task.json"
    task_file.write_text(
        json.dumps(
            {
                "task_id": 7,
                "task_definition": "Add two values.",
                "function_definition": "def add(a, b):",
            }
        ),
        encoding="utf-8",
    )
    return task_file


@pytest.mark.parametrize("kind", TYPES)
def test_cli_handles_every_typed_error(
    kind: type[ClassifiedLLMError],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    error = kind(DETAIL, requests=1, status=503, retry_after=1.0)

    def scripted(script: list[LLMReply]) -> FakeLLMClient:
        return FakeLLMClient([error])

    monkeypatch.setattr(cli, "FakeLLMClient", scripted)

    exit_code = cli.run_cli("mbpp", ["--task-file", str(_task_file(tmp_path))])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert "Model request failed." in captured.err
    assert DETAIL not in captured.err


@pytest.mark.parametrize("kind", TYPES)
def test_progress_wrapper_reraises_the_same_typed_error(
    kind: type[ClassifiedLLMError],
) -> None:
    error = kind("failure", requests=1)
    client = ProgressLLMClient(FakeLLMClient([error]), stream=io.StringIO())

    with pytest.raises(kind) as raised:
        client.complete(
            [Message("user", "task")], max_output_tokens=1, stop=(), deadline=1.0
        )

    assert raised.value is error
