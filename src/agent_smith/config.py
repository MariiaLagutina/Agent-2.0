"""LLM provider configuration: provider, model, request timeout and API keys.

Settings come from, in order of precedence: arguments (the entry points pass their
command-line options), process environment variables, a local ``.env`` file, and
``providers.json``. API keys come only from the environment or ``.env``: no argument
accepts a key, because command lines are visible in process lists and shell history.

Provider ``mock`` is built in. It needs no keys and no ``providers.json``.

The ``.env`` file is read, never exported, so its keys stay out of ``os.environ``.
Keys may still be in the process environment itself: whoever starts the sandbox, a
container or an MCP server must pass an explicitly sanitized environment. Error
messages name variables and line numbers, never values.
"""

import json
import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError

MOCK_PROVIDER = "mock"
MOCK_MODEL = "mock"
DEFAULT_REQUEST_TIMEOUT = 60.0

DEFAULT_ENV_FILE = Path(".env")
DEFAULT_PROVIDERS_FILE = Path("providers.json")

PROVIDER_VARIABLE = "AGENT_SMITH_PROVIDER"
MODEL_VARIABLE = "AGENT_SMITH_MODEL"
TIMEOUT_VARIABLE = "AGENT_SMITH_REQUEST_TIMEOUT"

Adapter = Literal["mock", "openai_compatible"]

_ENV_LINE = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")


class ConfigError(Exception):
    """The configuration is missing or invalid. The message never contains secrets."""


class ProviderSpec(BaseModel):
    """One entry of ``providers.json``. It names key variables, never keys."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    adapter: Literal["openai_compatible"]
    base_url: str
    api_key_env: str
    default_model: str | None = None


class _ProvidersFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    providers: dict[str, ProviderSpec]


@dataclass(frozen=True)
class LLMConfig:
    """The resolved settings an LLM client needs. Keys are masked in ``repr``."""

    provider: str
    adapter: Adapter
    base_url: str | None  # None for the mock provider
    model: str
    request_timeout: float  # seconds per request
    api_key_env: str | None  # base variable name; None for the mock provider
    api_keys: tuple[SecretStr, ...]  # in rotation order

    @property
    def is_mock(self) -> bool:
        return self.adapter == "mock"


def load_llm_config(
    *,
    provider: str | None = None,
    model: str | None = None,
    request_timeout: float | None = None,
    environ: Mapping[str, str] | None = None,
    env_file: Path | None = DEFAULT_ENV_FILE,
    providers_file: Path = DEFAULT_PROVIDERS_FILE,
) -> LLMConfig:
    """Resolve the LLM configuration.

    ``provider`` is a provider name or a base URL from ``providers.json``. Arguments
    left as ``None`` fall back to the environment, then to ``.env``. ``environ``
    defaults to ``os.environ``; a missing ``env_file`` is ignored.
    """
    settings = {
        **read_env_file(env_file),
        **(os.environ if environ is None else environ),
    }

    selector = provider or _setting(settings, PROVIDER_VARIABLE)
    if selector is None:
        raise ConfigError(
            f"No LLM provider selected: pass a provider URL or set {PROVIDER_VARIABLE} "
            f"to a provider name or URL from {providers_file}, or to "
            f"'{MOCK_PROVIDER}'."
        )
    timeout = _request_timeout(request_timeout, settings)
    model = model or _setting(settings, MODEL_VARIABLE)

    if selector == MOCK_PROVIDER:
        return LLMConfig(
            provider=MOCK_PROVIDER,
            adapter="mock",
            base_url=None,
            model=model or MOCK_MODEL,
            request_timeout=timeout,
            api_key_env=None,
            api_keys=(),
        )

    name, spec = _find_provider(selector, load_providers(providers_file))
    model = model or spec.default_model
    if model is None:
        raise ConfigError(
            f"No model selected for provider '{name}': pass a model name or set "
            f"{MODEL_VARIABLE}."
        )
    keys = collect_api_keys(spec.api_key_env, settings)
    if not keys:
        raise ConfigError(
            f"No API key for provider '{name}': set {spec.api_key_env} (further keys: "
            f"{spec.api_key_env}_2, {spec.api_key_env}_3, ...) in the environment or "
            "in the .env file. Keys are never accepted as command-line arguments."
        )
    return LLMConfig(
        provider=name,
        adapter=spec.adapter,
        base_url=spec.base_url,
        model=model,
        request_timeout=timeout,
        api_key_env=spec.api_key_env,
        api_keys=keys,
    )


def load_providers(path: Path) -> dict[str, ProviderSpec]:
    """Read and validate ``providers.json``."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"Provider file not found: {path}") from None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ConfigError(f"Cannot read provider file {path}: {error}") from None
    try:
        providers = _ProvidersFile.model_validate(data).providers
    except ValidationError as error:
        # Pydantic's own message repeats input values; report locations only.
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc']) or 'file'}: {e['msg']}"
            for e in error.errors()
        )
        raise ConfigError(f"Invalid provider file {path}: {problems}") from None
    if MOCK_PROVIDER in providers:
        raise ConfigError(f"Provider name '{MOCK_PROVIDER}' is reserved: {path}")
    return providers


def read_env_file(path: Path | None) -> dict[str, str]:
    """Parse a ``.env`` file into a mapping, without changing ``os.environ``.

    Supports ``KEY=value``, an optional ``export`` prefix, comments, blank lines,
    matching single or double quotes, and `` #`` comments after unquoted values.
    A missing file gives an empty mapping.
    """
    if path is None:
        return {}
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"Cannot read {path}: {type(error).__name__}") from None

    values: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _ENV_LINE.match(stripped)
        if match is None:
            # The line may hold a secret, so only its number is reported.
            raise ConfigError(f"Invalid line {number} in {path}: expected KEY=value")
        name, raw = match.groups()
        values[name] = _env_value(raw, number, path)
    return values


def collect_api_keys(base: str, settings: Mapping[str, str]) -> tuple[SecretStr, ...]:
    """Return the keys in ``base``, ``base_1``, ``base_2``, ... in numeric order.

    The unsuffixed ``base`` always comes first, before ``base_1``. Empty values are
    skipped and duplicates are kept once, at their first position.
    """
    numbered = re.compile(re.escape(base) + r"_([1-9][0-9]*)")
    names = sorted(
        (int(match.group(1)), name)
        for name in settings
        if (match := numbered.fullmatch(name))
    )
    keys: list[str] = []
    for name in [base, *(name for _, name in names)]:
        value = settings.get(name, "").strip()
        if value and value not in keys:
            keys.append(value)
    return tuple(SecretStr(key) for key in keys)


def _find_provider(
    selector: str, providers: Mapping[str, ProviderSpec]
) -> tuple[str, ProviderSpec]:
    if selector in providers:
        return selector, providers[selector]
    url = selector.rstrip("/")
    for name, spec in providers.items():
        if spec.base_url.rstrip("/") == url:
            return name, spec
    known = ", ".join(sorted([MOCK_PROVIDER, *providers]))
    raise ConfigError(
        f"Unknown LLM provider '{selector}': use a name or base URL from the provider "
        f"file. Known providers: {known}."
    )


def _request_timeout(argument: float | None, settings: Mapping[str, str]) -> float:
    if argument is not None:
        value, source = argument, "request timeout"
    else:
        text = _setting(settings, TIMEOUT_VARIABLE)
        if text is None:
            return DEFAULT_REQUEST_TIMEOUT
        source = TIMEOUT_VARIABLE
        try:
            value = float(text)
        except ValueError:
            raise ConfigError(f"{source} must be a number of seconds") from None
    if not math.isfinite(value) or value <= 0:
        raise ConfigError(f"{source} must be a positive number of seconds")
    return value


def _setting(settings: Mapping[str, str], name: str) -> str | None:
    value = settings.get(name, "").strip()
    return value or None


def _env_value(raw: str, number: int, path: Path) -> str:
    if raw[:1] in ("'", '"'):
        quote = raw[0]
        end = raw.find(quote, 1)
        rest = raw[end + 1 :].strip() if end != -1 else ""
        if end == -1 or (rest and not rest.startswith("#")):
            raise ConfigError(f"Invalid line {number} in {path}: unbalanced quotes")
        return raw[1:end]
    return re.split(r"\s+#", raw, maxsplit=1)[0].strip()
