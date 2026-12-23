"""HTTP adapter for providers that offer the OpenAI-compatible chat format.

It builds chat completion requests and manages the pooled HTTP client. Response
parsing, error classification, retries and key rotation belong to later tasks.

The API key is revealed only when the ``Authorization`` header is built. ``httpx``
masks that header in ``repr``, and the adapter never logs headers.
"""

from collections.abc import Sequence
from types import TracebackType

import httpx
from pydantic import SecretStr

from agent_smith.config import LLMConfig
from agent_smith.interfaces import Message

CHAT_COMPLETIONS_PATH = "/chat/completions"


class OpenAICompatibleAdapter:
    """Chat completion requests for one provider, over one pooled HTTP client.

    Client ownership: an injected ``http_client`` belongs to the caller, who must
    close it; the adapter never closes it. Without one, the adapter creates its own
    client and closes it in ``close``. ``close`` is safe to call twice, and the
    adapter is a context manager that calls it on exit.
    """

    def __init__(
        self, config: LLMConfig, *, http_client: httpx.Client | None = None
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
        self._owns_client = http_client is None
        self._client = httpx.Client() if http_client is None else http_client

    def build_request(
        self,
        messages: Sequence[Message],
        *,
        max_output_tokens: int,
        stop: Sequence[str],
        api_key: SecretStr,
    ) -> httpx.Request:
        """Build one chat completion request, authenticated with ``api_key``."""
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
