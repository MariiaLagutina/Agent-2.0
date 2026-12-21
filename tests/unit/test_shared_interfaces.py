"""Tests of the shared contracts: types, defaults, errors and protocol fakes."""

import dataclasses
import subprocess
import sys
from collections.abc import Mapping, Sequence

import pytest

from agent_smith.interfaces import (
    Checkpoint,
    ExecutionResult,
    Extraction,
    Extractor,
    Limits,
    LLMClient,
    LLMError,
    LLMReply,
    Message,
    Sandbox,
    SandboxFailure,
    Status,
    TaskStrategy,
    ToolResult,
    ToolServer,
    ToolSpec,
    Usage,
)


class FakeLLMClient:
    def __init__(self) -> None:
        self.calls: list[tuple[Sequence[Message], int, Sequence[str], float]] = []

    def complete(
        self,
        messages: Sequence[Message],
        *,
        max_output_tokens: int,
        stop: Sequence[str],
        deadline: float,
    ) -> LLMReply:
        self.calls.append((messages, max_output_tokens, stop, deadline))
        return LLMReply("```python\nfinal_answer('42')\n", 10, 5, 1.0, 0, "fake", "m")


class FakeSandbox:
    def __init__(self) -> None:
        self.closed = 0

    @property
    def manual(self) -> str:
        return "final_answer(answer: str) -> None"

    def execute(self, code: str, *, deadline: float) -> ExecutionResult:
        if code == "crash":
            raise SandboxFailure("worker lost")
        return ExecutionResult(Status.OK, "", final_answer="42")

    def close(self) -> None:
        self.closed += 1


class FakeToolServer:
    def list_tools(self) -> Sequence[ToolSpec]:
        return [ToolSpec("run_tests", "Run the tests.", {"type": "object"})]

    def call_tool(
        self, name: str, arguments: Mapping[str, object], *, deadline: float
    ) -> ToolResult:
        return ToolResult(f"{name} {dict(arguments)}", is_error=False)

    def close(self) -> None:
        pass


class FakeStrategy:
    def __init__(self) -> None:
        self.saved: list[str] = []

    @property
    def task_id(self) -> str:
        return "1"

    @property
    def benchmark(self) -> str:
        return "mbpp"

    @property
    def limits(self) -> Limits:
        return Limits(iterations=10, input_tokens=6000, output_tokens=1500, seconds=120)

    def open_sandbox(self, workspace: str | None = None) -> Sandbox:
        return FakeSandbox()

    def save_workspace(self) -> str:
        self.saved.append(f"snapshot-{len(self.saved)}")
        return self.saved[-1]

    def system_prompt(self, manual: str) -> str:
        return f"Tools:\n{manual}"

    def task_prompt(self) -> str:
        return "Solve the task."

    def close(self) -> None:
        pass


def extract_nothing(reply: str) -> Extraction:
    return Extraction(code=None, notes=("No code block was found.",))


def test_fakes_satisfy_the_protocols() -> None:
    # The annotations are the real check: mypy --strict verifies each fake.
    client: LLMClient = FakeLLMClient()
    strategy: TaskStrategy = FakeStrategy()
    server: ToolServer = FakeToolServer()
    extractor: Extractor = extract_nothing

    reply = client.complete(
        [Message("user", "Hi")], max_output_tokens=100, stop=["```\n"], deadline=1.0
    )
    sandbox = strategy.open_sandbox()
    result = sandbox.execute("final_answer('42')", deadline=1.0)

    assert reply.input_tokens == 10
    assert result.final_answer == "42"
    assert strategy.system_prompt(sandbox.manual).endswith(sandbox.manual)
    assert server.call_tool("run_tests", {"code": "x"}, deadline=1.0).is_error is False
    assert extractor("no code").code is None


def test_llm_error_counts_requests() -> None:
    error = LLMError("all keys exhausted", requests=4)

    assert isinstance(error, Exception)
    assert str(error) == "all keys exhausted"
    assert error.requests == 4


def test_sandbox_failure_is_an_ordinary_exception() -> None:
    sandbox: Sandbox = FakeSandbox()

    with pytest.raises(SandboxFailure, match="worker lost"):
        sandbox.execute("crash", deadline=1.0)
    assert not issubclass(SandboxFailure, (KeyboardInterrupt, SystemExit))


def test_status_values() -> None:
    assert [status.value for status in Status] == ["ok", "error", "timeout", "memory"]
    assert Status("timeout") is Status.TIMEOUT


def test_optional_fields_default_to_empty() -> None:
    assert Extraction(code="x = 1").notes == ()
    result = ExecutionResult(Status.ERROR, "NameError: y")
    assert result.notes == ()
    assert result.final_answer is None


def test_empty_final_answer_is_an_answer() -> None:
    result = ExecutionResult(Status.OK, "", final_answer="")

    assert result.final_answer is not None


@pytest.mark.parametrize(
    "instance",
    [
        Extraction(code=None),
        ExecutionResult(Status.OK, ""),
        ToolSpec("t", "d", {}),
        ToolResult("ok", is_error=False),
        Limits(1, 2, 3, 4.0),
        Usage(1, 2, 3, 4.0),
        Checkpoint((), Usage(0, 0, 0, 0.0), None),
    ],
)
def test_shared_types_are_frozen(instance: object) -> None:
    field = dataclasses.fields(instance)[0].name  # type: ignore[arg-type]

    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(instance, field, None)


def test_checkpoint_keeps_history_usage_and_workspace() -> None:
    messages = (Message("system", "rules"), Message("user", "task"))
    usage = Usage(iterations=2, input_tokens=300, output_tokens=40, seconds=3.5)

    checkpoint = Checkpoint(messages, usage, workspace="snapshot-1")

    assert checkpoint.messages == messages
    assert checkpoint.usage.input_tokens == 300
    assert checkpoint.workspace == "snapshot-1"
    assert Checkpoint(messages, usage, workspace=None) != checkpoint


def test_interfaces_import_only_the_standard_library() -> None:
    script = (
        "import sys\n"
        "before = set(sys.modules)\n"
        "import agent_smith.interfaces\n"
        "roots = {m.split('.')[0] for m in set(sys.modules) - before}\n"
        "print('\\n'.join(sorted(roots - set(sys.stdlib_module_names))))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )

    assert result.stdout.split() == ["agent_smith"]
