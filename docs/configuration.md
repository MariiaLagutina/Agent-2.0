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
