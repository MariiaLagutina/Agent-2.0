# Shared interfaces

The contracts that let both developers work in parallel. They become
`src/agent_smith/interfaces.py` in the first application Pull Request. After that the
code is the reference, and a change needs both developers' agreement.

All interfaces are synchronous. A `deadline` is a `time.monotonic()` value.

## External data models

The project requirements fix the exact fields of these Pydantic models. Implement them
in `models.py` from the local requirements, without renaming or removing fields.

| Model | Direction | Purpose |
|---|---|---|
| `MBPPTaskInput`, `SWEBenchTaskInput` | Input | Task file given to the agent |
| `SandboxConfig` | Input | Allowed imports and directories, time and memory limits |
| `StepMetrics` | Output | One entry per iteration, including failed ones |
| `SolutionOutput` | Output | Final answer, totals and all steps |

The types below are internal. They never appear in the output file.

## LLM client

```python
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class Message:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class LLMReply:
    text: str
    input_tokens: int
    output_tokens: int  # includes reasoning tokens
    request_time_ms: float
    retries: int  # failed requests before this reply
    api_url: str
    model_name: str


class LLMError(Exception):
    """No reply could be obtained. `requests` counts every request made."""

    def __init__(self, message: str, requests: int) -> None:
        super().__init__(message)
        self.requests = requests


class LLMClient(Protocol):
    def complete(
        self,
        messages: Sequence[Message],
        *,
        max_output_tokens: int,
        stop: Sequence[str],
        deadline: float,
    ) -> LLMReply: ...
```

- Retries, key rotation and fallback happen inside `complete`. The loop sees one reply
  or one `LLMError`.
- If a provider does not report usage, the client estimates it on the high side and logs
  a warning.

## Code extraction

```python
@dataclass(frozen=True)
class Extraction:
    code: str | None  # None: no code was found
    notes: tuple[str, ...] = ()  # repairs, in words the model understands


class Extractor(Protocol):
    def __call__(self, reply: str) -> Extraction: ...
```

- A pure function: the same reply always gives the same result, and it never raises.
- Other tool-call formats become ordinary Python calls, so the sandbox sees only Python.

## Sandbox

```python
from enum import Enum


class Status(Enum):
    OK = "ok"
    ERROR = "error"  # exception, including blocked imports and paths
    TIMEOUT = "timeout"
    MEMORY = "memory"


@dataclass(frozen=True)
class ExecutionResult:
    status: Status
    output: str  # printed text and the error, possibly partial
    notes: tuple[str, ...] = ()  # output cut, variables lost, and so on
    final_answer: str | None = None


class SandboxFailure(Exception):
    """The infrastructure failed. Restore the last checkpoint (D2)."""


class Sandbox(Protocol):
    @property
    def manual(self) -> str: ...

    def execute(self, code: str, *, deadline: float) -> ExecutionResult: ...

    def close(self) -> None: ...
```

- Anything the agent's code does wrong is an `ExecutionResult`. Only infrastructure
  problems raise `SandboxFailure`.
- `KeyboardInterrupt` and `SystemExit` from the code are raised again by `execute`.
- Variables persist between calls until a result has status `TIMEOUT` or `MEMORY`.
- `final_answer` is `None` until the code calls it. An empty string is an answer.

## MCP client

Used only by the sandbox.

```python
from collections.abc import Mapping


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: Mapping[str, object]  # JSON Schema


@dataclass(frozen=True)
class ToolResult:
    text: str
    is_error: bool


class ToolServer(Protocol):
    def list_tools(self) -> Sequence[ToolSpec]: ...

    def call_tool(
        self, name: str, arguments: Mapping[str, object], *, deadline: float
    ) -> ToolResult: ...

    def close(self) -> None: ...
```

- A lost connection raises `SandboxFailure`. A tool that reports an error returns
  `is_error=True`.
- A tool call that reaches its deadline also returns `is_error=True`, with a clear message.
- Resources and prompts are added in step 6 of the plan, with the same pattern.

## Worker messages

The host and the worker exchange one JSON object per line over the worker's standard
input and output. Text printed by generated code is captured and sent inside `result`,
so it never mixes with the messages.

| Direction | `type` | Other fields |
|---|---|---|
| Host to worker | `init` | `config`, `tools` |
| Host to worker | `execute` | `code` |
| Worker to host | `tool_call` | `name`, `arguments` |
| Host to worker | `tool_result` | `text`, `is_error` |
| Worker to host | `result` | `status`, `output`, `final_answer`, `raised` |

`raised` names `KeyboardInterrupt` or `SystemExit` when the code raised one. An invalid
or unexpected message is a `SandboxFailure`.

## Task strategy

```python
@dataclass(frozen=True)
class Limits:
    iterations: int
    input_tokens: int
    output_tokens: int
    seconds: float


class TaskStrategy(Protocol):
    @property
    def task_id(self) -> str: ...

    @property
    def benchmark(self) -> str: ...

    @property
    def limits(self) -> Limits: ...

    def open_sandbox(self, workspace: str | None = None) -> Sandbox: ...

    def save_workspace(self) -> str: ...

    def system_prompt(self, manual: str) -> str: ...

    def task_prompt(self) -> str: ...

    def close(self) -> None: ...
```

- `open_sandbox()` starts from the initial task state. With a `workspace`, it starts from
  that saved state. For SWE-bench this includes the task container.
- `save_workspace` saves the files of the sandbox opened last and returns an identifier
  that only the strategy understands. It replaces the previous saved state.
- Both raise `SandboxFailure` if the infrastructure fails.
- `close` removes everything the strategy started, and is safe to call twice.
- Default limits come from the project requirements. The iteration limit is configurable.

## Checkpoint

Proposed in [D2](adr/decisions.md#d2-recovery). Created and used only by the loop.

```python
@dataclass(frozen=True)
class Usage:
    iterations: int
    input_tokens: int
    output_tokens: int
    seconds: float


@dataclass(frozen=True)
class Checkpoint:
    messages: tuple[Message, ...]  # includes tool results, as observations
    usage: Usage  # totals when saved, never used to reset the budget
    workspace: str | None  # from save_workspace; None: initial task state
```

To recover, the loop closes the old sandbox, calls `open_sandbox(checkpoint.workspace)`,
goes back to the saved messages and runs the code of the failed iteration again. It adds
a note that variables were lost.

## Tools

Tool names, parameters and output formats are fixed by the project requirements. The
logic lives in `agent_smith.tools` as plain functions that return text. The MCP servers
only register them.

| Server | Tools |
|---|---|
| MBPP | `run_tests` |
| SWE-bench | `read_file`, `edit_file`, `list_files`, `search_code`, `search_function_or_class_definition_in_code`, `find_references`, `run_tests`, `get_patch`, `run_command` |
