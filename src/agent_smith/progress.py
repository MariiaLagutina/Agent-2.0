"""Secret-safe progress feedback for synchronous LLM requests."""

import sys
from collections.abc import Sequence
from typing import TextIO

from agent_smith.interfaces import LLMClient, LLMReply, Message


class ProgressLLMClient:
    """Report generic request progress while preserving the wrapped client contract."""

    def __init__(self, client: LLMClient, *, stream: TextIO | None = None) -> None:
        self._client = client
        self._stream = stream

    def complete(
        self,
        messages: Sequence[Message],
        *,
        max_output_tokens: int,
        stop: Sequence[str],
        deadline: float,
    ) -> LLMReply:
        stream = sys.stderr if self._stream is None else self._stream
        print("Waiting for model response...", file=stream, flush=True)
        try:
            reply = self._client.complete(
                messages,
                max_output_tokens=max_output_tokens,
                stop=stop,
                deadline=deadline,
            )
        except Exception:
            print("Model request failed.", file=stream, flush=True)
            raise

        print("Model request completed.", file=stream, flush=True)
        return reply
