"""Deterministic test fakes for the shared LLM and sandbox contracts."""

from collections import deque
from collections.abc import Iterable

from agent_smith.interfaces import (
    ExecutionResult,
    LLMError,
    LLMReply,
    Message,
    SandboxFailure,
)


class FakeLLMClient:
    """Return scripted replies or raise scripted LLM errors."""

    def __init__(self, script: Iterable[LLMReply | LLMError]) -> None:
        self._script = deque(script)
        self.calls: list[tuple[tuple[Message, ...], int, tuple[str, ...], float]] = []

    def complete(
        self,
        messages: Iterable[Message],
        *,
        max_output_tokens: int,
        stop: Iterable[str],
        deadline: float,
    ) -> LLMReply:
        call = (tuple(messages), max_output_tokens, tuple(stop), deadline)
        self.calls.append(call)

        if not self._script:
            raise AssertionError("FakeLLMClient has no scripted outcome left")

        outcome = self._script.popleft()
        if isinstance(outcome, LLMError):
            raise outcome
        return outcome


class FakeSandbox:
    """Return scripted execution results or raise scripted sandbox failures."""

    def __init__(
        self,
        script: Iterable[ExecutionResult | SandboxFailure],
        *,
        manual: str,
    ) -> None:
        self._script = deque(script)
        self._manual = manual
        self.calls: list[tuple[str, float]] = []
        self.closed = False
        self.close_calls = 0

    @property
    def manual(self) -> str:
        return self._manual

    def execute(self, code: str, *, deadline: float) -> ExecutionResult:
        self.calls.append((code, deadline))

        if not self._script:
            raise AssertionError("FakeSandbox has no scripted outcome left")

        outcome = self._script.popleft()
        if isinstance(outcome, SandboxFailure):
            raise outcome
        return outcome

    def close(self) -> None:
        self.closed = True
        self.close_calls += 1
