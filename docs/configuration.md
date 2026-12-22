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

## API keys

Keys come only from the environment or `.env`. Command-line arguments are visible in
process lists and shell history, so no option accepts a key. Each provider names its
key variable in `providers.json`; further keys add a number:

```bash
OPENROUTER_API_KEY=...
OPENROUTER_API_KEY_2=...
OPENROUTER_API_KEY_3=...
```

Keys are used in that numeric order. Empty values are skipped and duplicates count
once. If a real provider has no key, loading stops with a message that names the
variable to set.

Copy [`.env.example`](../.env.example) to `.env` and fill it in locally. `.env` is
ignored by Git and rejected by the confidentiality check.

- `.env` is read, never exported. Keys therefore do not reach `os.environ`, so
  containers and MCP servers started by the agent cannot inherit them.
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
