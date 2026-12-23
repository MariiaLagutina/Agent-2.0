"""HTTP adapter for providers that offer the OpenAI-compatible chat format.

It builds chat completion requests, sends them over a pooled HTTP client within the
caller's deadline, and returns the raw response with its duration. Response parsing,
error classification, retries and key rotation belong to later tasks.

The API key is revealed only when the ``Authorization`` header is built. ``httpx``
masks that header in ``repr``, and the adapter never logs headers.

For its requests, the adapter disables the HTTP client's own authentication, so it
cannot replace the API key, and automatic redirects, so a redirect cannot carry the
key to another host. It does not check an injected client for other credentials,
such as default headers, event hooks or a custom transport: whoever injects a client
is responsible for what that client adds.

Deadlines are not strict. Each request gets the configured request timeout,
shortened to the time left before the deadline, and the deadline is checked before
and after the request. ``httpx`` applies that timeout to each phase separately
(connecting, writing, each read, waiting for a pooled connection), not to the
request as a whole, so a server that keeps sending data slowly can hold a request
past the deadline. The check after the request then rejects the late response, but
the time is already spent.
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from types import TracebackType

import httpx
from pydantic import SecretStr

from agent_smith.config import LLMConfig
from agent_smith.interfaces import LLMError, Message

CHAT_COMPLETIONS_PATH = "/chat/completions"


@dataclass(frozen=True)
class ProviderResponse:
    """A provider's HTTP response, whatever its status, with the request duration."""

    response: httpx.Response
    request_time_ms: float


class OpenAICompatibleAdapter:
    """Chat completion requests for one provider, over one pooled HTTP client.

    Client ownership: an injected ``http_client`` belongs to the caller, who must
    close it; the adapter never closes it. Without one, the adapter creates its own
    client and closes it in ``close``. ``close`` is safe to call twice, and the
    adapter is a context manager that calls it on exit.

    ``clock`` must be the clock of the deadlines, ``time.monotonic`` by default.
    """

    def __init__(
        self,
        config: LLMConfig,
        *,
        http_client: httpx.Client | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if config.adapter != "openai_compatible" or config.base_url is None:
            raise ValueError(
                f"Provider '{config.provider}' does not use the OpenAI-compatible "
                "adapter"
            )
        if not config.api_keys:
            raise ValueError(f"Provider '{config.provider}' has no API key")
        self._config = config
        self._url = config.base_url.rstrip("/") + CHAT_COMPLETIONS_PATH
        self._clock = clock
        self._owns_client = http_client is None
        self._client = httpx.Client() if http_client is None else http_client

    def send(
        self,
        messages: Sequence[Message],
        *,
        max_output_tokens: int,
        stop: Sequence[str],
        deadline: float,
        api_key: SecretStr | None = None,
    ) -> ProviderResponse:
        """Send one request and return the response, whatever its status.

        ``api_key`` defaults to the first configured key. Raises ``LLMError`` if
        the deadline is reached before the request (no request made) or before the
        response is complete (one request made). Transport errors and timeouts
        from ``httpx`` are raised unchanged.
        """
        remaining = deadline - self._clock()
        if remaining <= 0:
            raise LLMError(
                f"Deadline reached before the request to provider "
                f"'{self._config.provider}'",
                requests=0,
            )
        request = self.build_request(
            messages,
            max_output_tokens=max_output_tokens,
            stop=stop,
            api_key=self._config.api_keys[0] if api_key is None else api_key,
            timeout=min(self._config.request_timeout, remaining),
        )
        started = self._clock()
        # An injected client's own authentication could replace the API key, and a
        # redirect could carry the request to another host: disable both.
        response = self._client.send(request, auth=None, follow_redirects=False)
        finished = self._clock()
        if finished >= deadline:
            raise LLMError(
                f"Deadline reached during the request to provider "
                f"'{self._config.provider}'",
                requests=1,
            )
        return ProviderResponse(
            response=response, request_time_ms=(finished - started) * 1000
        )

    def build_request(
        self,
        messages: Sequence[Message],
        *,
        max_output_tokens: int,
        stop: Sequence[str],
        api_key: SecretStr,
        timeout: float,
    ) -> httpx.Request:
        """Build one chat completion request, authenticated with ``api_key``.

        ``timeout`` in seconds applies to each phase of the request separately.
        """
        if max_output_tokens < 1:
            raise ValueError("max_output_tokens must be at least 1")
        payload: dict[str, object] = {
            "model": self._config.model,
            "messages": [
                {"role": message.role, "content": message.content}
                for message in messages
            ],
            "max_tokens": max_output_tokens,
        }
        if stop:
            payload["stop"] = list(stop)
        return self._client.build_request(
            "POST",
            self._url,
            json=payload,
            headers={"Authorization": f"Bearer {api_key.get_secret_value()}"},
            timeout=httpx.Timeout(timeout),
        )

    def close(self) -> None:
        """Close the HTTP client if the adapter created it."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "OpenAICompatibleAdapter":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
