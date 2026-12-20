"""Shared contracts between components, as agreed in docs/architecture/interfaces.md.

These types are internal: they never appear in the output file. A change needs both
developers' agreement.
"""

from dataclasses import dataclass
from typing import Literal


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
