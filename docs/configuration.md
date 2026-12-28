# Configuration

How the agent finds its LLM provider, model, request timeout and API keys.
`agent_smith.config.load_llm_config` implements it, following
[D7](architecture/adr/decisions.md#d7-configuration-and-api-keys).

## Sources

Each setting comes from the first source that has it:

1. a command-line option of the entry point, which passes it to `load_llm_config`
   (the options arrive with the entry points)
2. a process environment variable
3. the `.env` file in the working directory
4. `providers.json`, or the built-in default

| Setting | Command line | Variable | Default |
|---|---|---|---|
| Provider | `--provider-url` | `AGENT_SMITH_PROVIDER` | None: required |
| Model | `--model-name` | `AGENT_SMITH_MODEL` | `default_model` in `providers.json`, if set |
| Request timeout | None | `AGENT_SMITH_REQUEST_TIMEOUT` | 60 seconds per request |
| API keys | **Never** | See below | None |

The provider is a name from `providers.json`, its base URL, or `mock`. A trailing `/`
in the URL is ignored.

## Request timeout and deadline

Each request gets the request timeout, shortened to the time left before the task's
deadline. No request starts once the deadline is reached, and a response that
completes after it is rejected. `httpx` applies the timeout to each phase of a
request separately (connecting, sending, each read), not to the whole request, so it
is not a strict limit on wall-clock time: a server that keeps sending data slowly can
hold a request past the deadline until the response is complete.

## Response usage

Token counts come from the provider's reported usage. Output tokens are the reported
completion tokens, which already include reasoning tokens, so reasoning is never
added a second time. When the provider leaves out the usage or a count, or reports
it as `null`, only the missing count is estimated, and a warning is logged:

- input tokens: the UTF-8 bytes of each message's role and content, plus a fixed
  overhead per message;
- output tokens: the request's output limit, because hidden reasoning can use tokens
  that the visible text does not show.

Both are conservative budget estimates, not guaranteed upper bounds: a tokenizer can
produce more tokens than bytes, and a provider can exceed the requested limit.

A reported count must be a non-negative integer (zero included), and reported usage
must be an object: any other value is never replaced by an estimate.

A reply with `null` or empty content is a valid, empty reply. A response without a
first choice, a message or a `content` field, or with invalid usage, is malformed and
fails the request (see below).

## Request errors

A failed request raises a subclass of `LLMError` from `agent_smith.llm.errors`, so
code that only needs "no reply" keeps catching `LLMError`. Each error carries the
request count, the HTTP status if there was a response, and a `Retry-After` delay in
seconds where the provider gave a valid one.

| Error | Cause | Retry hint kept |
|---|---|---|
| `LLMDeadlineError` | Task deadline reached before or during the request | No |
| `LLMTimeoutError` | Request timeout, HTTP 408 | No |
| `LLMTransportError` | Connection, protocol or proxy failure | No |
| `LLMRateLimitError` | HTTP 429 | Yes |
| `LLMQuotaError` | HTTP 402; HTTP 429 with a known quota error code | Yes |
| `LLMAuthenticationError` | HTTP 401: credentials rejected | No |
| `LLMForbiddenError` | HTTP 403: valid credentials, request not allowed | No |
| `LLMInvalidRequestError` | 3xx (redirects are never followed), 404, other 4xx | No |
| `LLMProviderError` | 5xx, other statuses; a success body that is unusable or reports an error | 5xx only |

- A 429 counts as exhausted quota only when the body's `error.code` or `error.type`
  is an allowlisted code (`insufficient_quota`); otherwise it is a rate limit.
- A successful status is not a completion when the body or its first choice has a
  non-null `error`, or that choice's `finish_reason` is `"error"`. Its content is not
  read: the error is always an `LLMProviderError`, without a retry hint.
- `Retry-After` accepts a non-negative number of seconds or an HTTP date; a past
  date gives 0. Anything else is ignored.
- Messages name only the provider and the HTTP status, `httpx` error type or
  malformed field: never the key, the request, the response body or the provider's
  own message.

Quota classification is best effort:

- Providers do not share a quota signal. `insufficient_quota` is an OpenAI-style code;
  other providers may report an exhausted quota or budget as a plain 429, a 402, a
  403 or a 200 with an embedded error. Those are classified by status alone, so a
  quota problem can surface as `LLMRateLimitError`, `LLMForbiddenError` or
  `LLMProviderError`.
- A provider may also use the same code for a short-term limit. Add a code to the
  allowlist only when that provider documents it as exhausted quota.
- A 402 or an allowlisted 429 says that the key's quota is exhausted, not for how long.
  A `Retry-After` on those is kept as the provider sent it.

The errors only describe the failure. Retries, key rotation and fallback are not
implemented yet.

## API keys

Keys come only from the environment or `.env`. Command-line arguments are visible in
process lists and shell history, so no option accepts a key. Each provider names its
key variable in `providers.json`; further keys add a number:

```bash
OPENROUTER_API_KEY=...
OPENROUTER_API_KEY_2=...
OPENROUTER_API_KEY_3=...
```

Keys are used in a fixed order: the unsuffixed variable first, then `_1`, `_2`, `_3`,
... by number, so `OPENROUTER_API_KEY` comes before `OPENROUTER_API_KEY_1` when both
exist. Empty values are skipped and duplicates count once, at their first position.
If a real provider has no key, loading stops with a message that names the variable
to set.

Copy [`.env.example`](../.env.example) to `.env` and fill it in locally. `.env` is
ignored by Git and rejected by the confidentiality check.

- `.env` is read, never exported, so its keys do not reach `os.environ`.
- Keys may already be in the parent process environment, for example when an
  evaluation script exports them. Child processes inherit that environment by
  default, so the sandbox worker, containers and MCP servers must each be started
  with an explicitly sanitized environment that contains no credentials. That is the
  job of the components that start them, not of this loader.
- Keys are held as `SecretStr`, which masks them in `repr` and logs. Errors name
  variables and line numbers, never values.

## Providers

[`providers.json`](../providers.json) lists each provider's adapter, base URL, key
variable and optional default model. It never contains keys: unknown fields are
rejected.

```json
{
  "providers": {
    "openrouter": {
      "adapter": "openai_compatible",
      "base_url": "https://openrouter.ai/api/v1",
      "api_key_env": "OPENROUTER_API_KEY"
    }
  }
}
```

## Mock mode

`AGENT_SMITH_PROVIDER=mock` selects the built-in mock provider. It needs no keys, no
`providers.json` and no network, and its model defaults to `mock`. Tests and checks use
it, never real keys.

## Request progress

The command-line entry points write generic model-request waiting, completion and
failure messages to standard error. The result JSON remains on standard output (or in
the selected output file). Progress messages do not include request contents, provider
errors, model credentials or other secret values.
