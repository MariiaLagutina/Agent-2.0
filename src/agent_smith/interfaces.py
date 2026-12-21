"""Shared contracts between components, as agreed in docs/architecture/interfaces.md.

These types are internal: they never appear in the output file. A change needs both
developers' agreement. The module uses only the standard library, so every component
can be tested with fakes, without HTTP providers, Docker or MCP.

All interfaces are synchronous. A ``deadline`` is a ``time.monotonic()`` value.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Literal, Protocol

# LLM client


@dataclass(frozen=True)
class Message:
    """One message of the conversation sent to the LLM."""

    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class LLMReply:
    """The reply to one successful LLM request, with its usage."""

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
    """Sends a conversation to a model; retries and fallback happen inside."""

    def complete(
        self,
        messages: Sequence[Message],
        *,
        max_output_tokens: int,
        stop: Sequence[str],
        deadline: float,
    ) -> LLMReply: ...


# Code extraction


@dataclass(frozen=True)
class Extraction:
    """The Python code found in a reply, and any repairs made to it."""

    code: str | None  # None: no code was found
    notes: tuple[str, ...] = ()  # repairs, in words the model understands


class Extractor(Protocol):
    """A pure function from a reply to its code; it never raises."""

    def __call__(self, reply: str) -> Extraction: ...


# Sandbox


class Status(Enum):
    """How a sandbox execution ended."""

    OK = "ok"
    ERROR = "error"  # exception, including blocked imports and paths
    TIMEOUT = "timeout"
    MEMORY = "memory"


@dataclass(frozen=True)
class ExecutionResult:
    """The outcome of running the agent's code once."""

    status: Status
    output: str  # printed text and the error, possibly partial
    notes: tuple[str, ...] = ()  # output cut, variables lost, and so on
    final_answer: str | None = None


class SandboxFailure(Exception):
    """The infrastructure failed. Restore the last checkpoint (D2)."""


class Sandbox(Protocol):
    """Runs the agent's code; only infrastructure problems raise."""

    @property
    def manual(self) -> str: ...

    def execute(self, code: str, *, deadline: float) -> ExecutionResult: ...

    def close(self) -> None: ...


# MCP client, used only by the sandbox


@dataclass(frozen=True)
class ToolSpec:
    """A tool offered by an MCP server."""

    name: str
    description: str
    input_schema: Mapping[str, object]  # JSON Schema


@dataclass(frozen=True)
class ToolResult:
    """The text a tool returned, and whether it reported an error."""

    text: str
    is_error: bool


class ToolServer(Protocol):
    """A connection to one MCP server."""

    def list_tools(self) -> Sequence[ToolSpec]: ...

    def call_tool(
        self, name: str, arguments: Mapping[str, object], *, deadline: float
    ) -> ToolResult: ...

    def close(self) -> None: ...


# Task strategy


@dataclass(frozen=True)
class Limits:
    """The budget of one task."""

    iterations: int
    input_tokens: int
    output_tokens: int
    seconds: float


class TaskStrategy(Protocol):
    """Benchmark-specific prompts, limits, sandbox setup and cleanup."""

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


# Checkpoint, created and used only by the loop (D2)


@dataclass(frozen=True)
class Usage:
    """Budget used so far."""

    iterations: int
    input_tokens: int
    output_tokens: int
    seconds: float


@dataclass(frozen=True)
class Checkpoint:
    """The state the loop returns to after an infrastructure failure."""

    messages: tuple[Message, ...]  # includes tool results, as observations
    usage: Usage  # totals when saved, never used to reset the budget
    workspace: str | None  # from save_workspace; None: initial task state
