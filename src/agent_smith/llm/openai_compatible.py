"""HTTP adapter for providers that offer the OpenAI-compatible chat format.

It builds chat completion requests, sends them over a pooled HTTP client within the
caller's deadline, parses successful responses into text and usage, and raises
the typed errors of ``llm.errors`` for failures. ``complete`` implements
``LLMClient`` with a single request and the first key: retries, key rotation and
fallback belong to the recovery policy.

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

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from types import TracebackType

import httpx
from pydantic import SecretStr

from agent_smith.config import LLMConfig
from agent_smith.interfaces import LLMReply, Message
from agent_smith.llm.error_classification import (
    classify_response,
    classify_transport_error,
)
from agent_smith.llm.errors import LLMDeadlineError, LLMProviderError

CHAT_COMPLETIONS_PATH = "/chat/completions"

logger = logging.getLogger(__name__)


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
        self._api_url = config.base_url.rstrip("/")
        self._url = self._api_url + CHAT_COMPLETIONS_PATH
        self._clock = clock
        self._owns_client = http_client is None
        self._client = httpx.Client() if http_client is None else http_client

    def complete(
        self,
        messages: Sequence[Message],
        *,
        max_output_tokens: int,
        stop: Sequence[str],
        deadline: float,
    ) -> LLMReply:
        """Send one request with the first key and return the parsed reply.

        Every failure raises a subclass of ``LLMError`` from ``llm.errors`` (see
        ``llm.error_classification``), with a message that names the provider and,
        at most, the HTTP status, the ``httpx`` error type or the malformed field:
        never the key, the request or the response body. A successful status whose
        body reports an error is an ``LLMProviderError`` too. ``requests`` is 0 if the
        deadline was reached before the request, and 1 otherwise. The reply's
        ``model_name`` is the model the provider reports, or the configured model
        if it reports none. A ``ValueError`` for an invalid ``max_output_tokens``
        is a caller error and is not wrapped.
        """
        provider = self._config.provider
        try:
            sent = self.send(
                messages,
                max_output_tokens=max_output_tokens,
                stop=stop,
                deadline=deadline,
            )
        except httpx.HTTPError as error:
            raise classify_transport_error(error, provider=provider) from None
        status = sent.response.status_code
        if not sent.response.is_success:
            raise classify_response(sent.response, provider=provider)
        try:
            parsed = parse_chat_completion(
                sent.response.json(), messages, max_output_tokens=max_output_tokens
            )
        except ProviderReportedError as error:
            raise LLMProviderError(
                f"Provider '{provider}' reported an error in a successful "
                f"response: {error}",
                requests=1,
                status=status,
            ) from None
        except MalformedResponseError as error:
            raise LLMProviderError(
                f"Provider '{provider}' returned a malformed response: {error}",
                requests=1,
                status=status,
            ) from None
        except ValueError:
            raise LLMProviderError(
                f"Provider '{provider}' returned a response that is not JSON",
                requests=1,
                status=status,
            ) from None
        if parsed.usage_estimated:
            logger.warning(
                "Provider '%s' did not report complete token usage; "
                "missing counts were estimated",
                provider,
            )
        return LLMReply(
            text=parsed.text,
            input_tokens=parsed.input_tokens,
            output_tokens=parsed.output_tokens,
            request_time_ms=sent.request_time_ms,
            retries=0,
            api_url=self._api_url,
            model_name=parsed.model or self._config.model,
        )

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

        ``api_key`` defaults to the first configured key. Raises
        ``LLMDeadlineError`` if the deadline is reached before the request (no
        request made) or before the response is complete (one request made).
        Transport errors and timeouts from ``httpx`` are raised unchanged.
        """
        remaining = deadline - self._clock()
        if remaining <= 0:
            raise LLMDeadlineError(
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
            raise LLMDeadlineError(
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


# Response parsing

# Estimated tokens added for each message by the provider's chat template (role
# markers and separators). A heuristic, not a measured value.
MESSAGE_OVERHEAD_TOKENS = 8


class MalformedResponseError(ValueError):
    """A response body is not a usable chat completion.

    The message names the missing or invalid field, never the body's content.
    """


class ProviderReportedError(Exception):
    """A successful response reports a provider error instead of a completion.

    The message says where the error was reported, never its content.
    """


@dataclass(frozen=True)
class ParsedCompletion:
    """The text, usage and model of a chat completion.

    ``usage_estimated`` is true when at least one token count was estimated because
    the provider left it out or reported it as ``null``. ``model`` is the model
    the provider reports, or ``None`` if it reports none.
    """

    text: str
    input_tokens: int
    output_tokens: int
    usage_estimated: bool
    model: str | None


def parse_chat_completion(
    body: object, messages: Sequence[Message], *, max_output_tokens: int
) -> ParsedCompletion:
    """Parse a decoded chat completion body for the request it answers.

    The text is the first choice's message content. An explicit ``null`` content,
    returned for example after a content filter or when reasoning uses up the output
    limit, gives an empty text, like an empty string. Raises
    ``MalformedResponseError`` when the body has no first choice with a message,
    the message has no ``content`` field, or the content is neither a string nor
    ``null``. Raises ``ProviderReportedError`` when the body or its first choice
    has a non-null ``error``, or the first choice's ``finish_reason`` is
    ``"error"``, even if a message is also present.

    Reported usage is preferred. A missing or ``null`` ``usage`` object, or a
    missing or ``null`` count, is estimated, each count on its own (see
    ``estimate_input_tokens``); a missing output count is estimated as
    ``max_output_tokens``. A reported count must be a non-negative integer, zero
    included, and a present ``usage`` must be an object: anything else raises
    ``MalformedResponseError``. ``completion_tokens`` already includes reasoning
    tokens, so ``completion_tokens_details.reasoning_tokens`` is never added to it.
    """
    if not isinstance(body, dict):
        raise MalformedResponseError("Response body is not a JSON object")
    if body.get("error") is not None:
        raise ProviderReportedError("Response envelope reports an error")
    choices = body.get("choices")
    if not isinstance(choices, list) or not choices:
        raise MalformedResponseError("Response has no choices")
    choice = choices[0]
    if isinstance(choice, dict) and (
        choice.get("error") is not None or choice.get("finish_reason") == "error"
    ):
        raise ProviderReportedError("First choice reports an error")
    message = choice.get("message") if isinstance(choice, dict) else None
    if not isinstance(message, dict):
        raise MalformedResponseError("First choice has no message")
    if "content" not in message:
        raise MalformedResponseError("Message has no content field")
    content = message["content"]
    if content is None:
        text = ""
    elif isinstance(content, str):
        text = content
    else:
        raise MalformedResponseError("Message content is neither a string nor null")

    usage = body.get("usage")
    if usage is None:
        usage = {}
    elif not isinstance(usage, dict):
        raise MalformedResponseError("Usage is not an object")
    input_tokens = _token_count(usage, "prompt_tokens")
    output_tokens = _token_count(usage, "completion_tokens")
    model = body.get("model")
    return ParsedCompletion(
        text=text,
        input_tokens=(
            estimate_input_tokens(messages) if input_tokens is None else input_tokens
        ),
        output_tokens=max_output_tokens if output_tokens is None else output_tokens,
        usage_estimated=input_tokens is None or output_tokens is None,
        model=model if isinstance(model, str) and model.strip() else None,
    )


def estimate_input_tokens(messages: Sequence[Message]) -> int:
    """Estimate the input tokens of ``messages`` on the high side.

    Counts the UTF-8 bytes of each role and content, plus a fixed overhead per
    message. Common byte-level tokenizers rarely produce more tokens than bytes, but
    this is a heuristic, not a guaranteed upper bound.
    """
    return sum(
        len(message.role.encode()) + _utf8_length(message.content)
        for message in messages
    ) + MESSAGE_OVERHEAD_TOKENS * len(messages)


def _token_count(usage: dict[str, object], field: str) -> int | None:
    """Return a reported count, or ``None`` if it is missing or ``null``."""
    value = usage.get(field)
    if value is None:
        return None
    # bool is a subclass of int: reject it explicitly.
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    raise MalformedResponseError(f"Usage field {field} is not a non-negative integer")


def _utf8_length(text: str) -> int:
    # "surrogatepass" counts lone surrogates, which strict encoding rejects.
    return len(text.encode("utf-8", "surrogatepass"))
