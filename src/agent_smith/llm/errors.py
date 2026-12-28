"""Typed LLM request failures, all subclasses of the shared ``LLMError``.

Callers that only need "no reply" keep catching ``LLMError``; callers that react to
the cause catch a subclass. The types describe what happened, never what to do
about it: retries, key rotation and fallback belong to the recovery policy.

Messages are built only from safe values: the provider name, the HTTP status, an
``httpx`` exception type or a fixed description. They never contain keys, request
contents, response bodies or provider messages. The module uses only the standard
library, so consumers such as the CLI can import it without ``httpx``.
"""

from agent_smith.interfaces import LLMError


class ClassifiedLLMError(LLMError):
    """An ``LLMError`` with its cause known.

    ``status`` is the HTTP status, or ``None`` if no response was received.
    ``retry_after`` is the delay in seconds the provider asked for, if it gave a
    valid one; it is a hint for the recovery policy, not a decision.
    """

    def __init__(
        self,
        message: str,
        requests: int,
        *,
        status: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message, requests)
        self.status = status
        self.retry_after = retry_after


class LLMDeadlineError(ClassifiedLLMError):
    """The task deadline was reached before or during the request."""


class LLMTimeoutError(ClassifiedLLMError):
    """The request timed out, or the provider answered HTTP 408."""


class LLMTransportError(ClassifiedLLMError):
    """The connection failed or broke before a complete response."""


class LLMRateLimitError(ClassifiedLLMError):
    """A temporary rate limit: HTTP 429 without a known quota error code."""


class LLMQuotaError(ClassifiedLLMError):
    """The key's quota, credits or budget are exhausted.

    HTTP 402, or HTTP 429 with an allowlisted quota error code.
    """


class LLMAuthenticationError(ClassifiedLLMError):
    """The provider rejected the credentials: HTTP 401."""


class LLMForbiddenError(ClassifiedLLMError):
    """The credentials are valid but not allowed this request: HTTP 403.

    For example, a model, region or account restriction; not an invalid key.
    """


class LLMInvalidRequestError(ClassifiedLLMError):
    """Repeating the same request cannot succeed.

    A redirect (3xx, never followed), an unknown endpoint or model (404), another
    4xx status, or a request ``httpx`` cannot send.
    """


class LLMProviderError(ClassifiedLLMError):
    """The provider failed: HTTP 5xx, an unexpected status, or a response that is
    not JSON or not a usable chat completion."""
