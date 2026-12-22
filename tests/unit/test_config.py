"""Unit tests for provider, model, timeout and API key configuration."""

import inspect
import json
import os
from pathlib import Path

import pytest
from pydantic import SecretStr

from agent_smith.config import (
    ConfigError,
    collect_api_keys,
    load_llm_config,
    load_providers,
    read_env_file,
)

OPENROUTER_URL = "https://openrouter.ai/api/v1"


def _write_providers(
    tmp_path: Path,
    *,
    default_model: str | None = None,
) -> Path:
    spec: dict[str, object] = {
        "adapter": "openai_compatible",
        "base_url": OPENROUTER_URL,
        "api_key_env": "OPENROUTER_API_KEY",
    }
    if default_model is not None:
        spec["default_model"] = default_model
    path = tmp_path / "providers.json"
    path.write_text(json.dumps({"providers": {"openrouter": spec}}), encoding="utf-8")
    return path


def test_mock_provider_defaults(tmp_path: Path) -> None:
    config = load_llm_config(
        provider="mock",
        environ={},
        env_file=tmp_path / ".env",
        providers_file=tmp_path / "missing.json",
    )
    assert config.provider == "mock"
    assert config.adapter == "mock"
    assert config.is_mock is True
    assert config.base_url is None
    assert config.model == "mock"
    assert config.request_timeout == 60.0
    assert config.api_key_env is None
    assert config.api_keys == ()


def test_mock_provider_model_override(tmp_path: Path) -> None:
    config = load_llm_config(
        provider="mock",
        model="custom-mock",
        environ={},
        env_file=None,
        providers_file=tmp_path / "missing.json",
    )
    assert config.model == "custom-mock"
    assert config.is_mock is True


def test_mock_selected_via_environ(tmp_path: Path) -> None:
    config = load_llm_config(
        environ={"AGENT_SMITH_PROVIDER": "mock"},
        env_file=None,
        providers_file=tmp_path / "missing.json",
    )
    assert config.provider == "mock"
    assert config.is_mock is True


def test_mock_selected_via_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("AGENT_SMITH_PROVIDER=mock\n", encoding="utf-8")
    config = load_llm_config(
        environ={},
        env_file=env_file,
        providers_file=tmp_path / "missing.json",
    )
    assert config.provider == "mock"
    assert config.is_mock is True


def test_missing_provider_raises_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="AGENT_SMITH_PROVIDER"):
        load_llm_config(
            environ={},
            env_file=tmp_path / ".env",
            providers_file=tmp_path / "providers.json",
        )


@pytest.mark.parametrize(
    "selector",
    ["openrouter", OPENROUTER_URL, f"{OPENROUTER_URL}/"],
)
def test_real_provider_selected_by_name_or_url(tmp_path: Path, selector: str) -> None:
    providers_file = _write_providers(tmp_path, default_model="model-a")
    config = load_llm_config(
        provider=selector,
        environ={"OPENROUTER_API_KEY": "fake-key-a"},
        env_file=tmp_path / ".env",
        providers_file=providers_file,
    )
    assert config.provider == "openrouter"
    assert config.adapter == "openai_compatible"
    assert config.base_url == OPENROUTER_URL
    assert config.model == "model-a"
    assert config.api_key_env == "OPENROUTER_API_KEY"
    assert config.is_mock is False


@pytest.mark.parametrize(
    ("arg_model", "env_model", "default_model", "expected"),
    [
        ("arg-m", "env-m", "default-m", "arg-m"),
        (None, "env-m", "default-m", "env-m"),
        (None, None, "default-m", "default-m"),
    ],
)
def test_model_precedence(
    tmp_path: Path,
    arg_model: str | None,
    env_model: str | None,
    default_model: str | None,
    expected: str,
) -> None:
    providers_file = _write_providers(tmp_path, default_model=default_model)
    environ: dict[str, str] = {"OPENROUTER_API_KEY": "fake-key-a"}
    if env_model is not None:
        environ["AGENT_SMITH_MODEL"] = env_model
    config = load_llm_config(
        provider="openrouter",
        model=arg_model,
        environ=environ,
        env_file=tmp_path / ".env",
        providers_file=providers_file,
    )
    assert config.model == expected


def test_missing_model_raises_config_error(tmp_path: Path) -> None:
    providers_file = _write_providers(tmp_path)
    with pytest.raises(ConfigError, match="AGENT_SMITH_MODEL"):
        load_llm_config(
            provider="openrouter",
            environ={"OPENROUTER_API_KEY": "fake-key-a"},
            env_file=tmp_path / ".env",
            providers_file=providers_file,
        )


def test_request_timeout_defaults_to_60(tmp_path: Path) -> None:
    config = load_llm_config(
        provider="mock",
        environ={},
        env_file=tmp_path / ".env",
        providers_file=tmp_path / "missing.json",
    )
    assert config.request_timeout == 60.0


def test_request_timeout_from_environ(tmp_path: Path) -> None:
    config = load_llm_config(
        provider="mock",
        environ={"AGENT_SMITH_REQUEST_TIMEOUT": "12.5"},
        env_file=tmp_path / ".env",
        providers_file=tmp_path / "missing.json",
    )
    assert config.request_timeout == 12.5


def test_request_timeout_argument_overrides_environ(tmp_path: Path) -> None:
    config = load_llm_config(
        provider="mock",
        request_timeout=25.0,
        environ={"AGENT_SMITH_REQUEST_TIMEOUT": "12.5"},
        env_file=tmp_path / ".env",
        providers_file=tmp_path / "missing.json",
    )
    assert config.request_timeout == 25.0


@pytest.mark.parametrize(
    "raw_timeout", ["abc", "0", "-0", "-1", "inf", "-inf", "nan", "1e999"]
)
def test_invalid_timeout_from_environ_raises(tmp_path: Path, raw_timeout: str) -> None:
    with pytest.raises(ConfigError):
        load_llm_config(
            provider="mock",
            environ={"AGENT_SMITH_REQUEST_TIMEOUT": raw_timeout},
            env_file=tmp_path / ".env",
            providers_file=tmp_path / "missing.json",
        )


@pytest.mark.parametrize(
    "timeout", [0, -0.0, -5.0, float("inf"), float("-inf"), float("nan")]
)
def test_invalid_timeout_argument_raises(tmp_path: Path, timeout: float) -> None:
    with pytest.raises(ConfigError):
        load_llm_config(
            provider="mock",
            request_timeout=timeout,
            environ={},
            env_file=tmp_path / ".env",
            providers_file=tmp_path / "missing.json",
        )


def test_environ_overrides_env_file_per_variable(tmp_path: Path) -> None:
    providers_file = _write_providers(tmp_path)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "AGENT_SMITH_PROVIDER=openrouter\n"
        "AGENT_SMITH_MODEL=file-model\n"
        "AGENT_SMITH_REQUEST_TIMEOUT=15\n"
        "OPENROUTER_API_KEY=fake-file-key\n",
        encoding="utf-8",
    )
    config = load_llm_config(
        environ={"AGENT_SMITH_MODEL": "env-model"},
        env_file=env_file,
        providers_file=providers_file,
    )
    assert config.provider == "openrouter"
    assert config.model == "env-model"
    assert config.request_timeout == 15.0
    assert [k.get_secret_value() for k in config.api_keys] == ["fake-file-key"]


def test_env_file_provides_values_absent_from_environ(tmp_path: Path) -> None:
    providers_file = _write_providers(tmp_path)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "AGENT_SMITH_PROVIDER=openrouter\n"
        "AGENT_SMITH_MODEL=file-model\n"
        "OPENROUTER_API_KEY=fake-file-key\n",
        encoding="utf-8",
    )
    config = load_llm_config(
        environ={},
        env_file=env_file,
        providers_file=providers_file,
    )
    assert config.provider == "openrouter"
    assert config.model == "file-model"
    assert [k.get_secret_value() for k in config.api_keys] == ["fake-file-key"]


def test_read_env_file_does_not_modify_os_environ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    var_name = "AGENT_SMITH_TEST_ISOLATION_VAR"
    monkeypatch.delenv(var_name, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(f"{var_name}=fake-val-1\n", encoding="utf-8")

    values = read_env_file(env_file)

    assert values == {var_name: "fake-val-1"}
    assert var_name not in os.environ


def test_api_keys_collected_in_numeric_order_including_one() -> None:
    settings = {
        "OPENROUTER_API_KEY_10": "fake-key-10",
        "OPENROUTER_API_KEY_2": "fake-key-2",
        "OPENROUTER_API_KEY": "fake-key-a",
        "OPENROUTER_API_KEY_3": "fake-key-3",
        "OPENROUTER_API_KEY_1": "fake-key-1",
    }
    keys = collect_api_keys("OPENROUTER_API_KEY", settings)
    assert [k.get_secret_value() for k in keys] == [
        "fake-key-a",
        "fake-key-1",
        "fake-key-2",
        "fake-key-3",
        "fake-key-10",
    ]


def test_api_keys_ignore_invalid_suffixes() -> None:
    settings = {
        "OPENROUTER_API_KEY": "fake-key-a",
        "OPENROUTER_API_KEY_0": "fake-key-0",
        "OPENROUTER_API_KEY_02": "fake-key-02",
        "OPENROUTER_API_KEY_X": "fake-key-x",
        "OPENROUTER_API_KEYS": "fake-key-s",
    }
    keys = collect_api_keys("OPENROUTER_API_KEY", settings)
    assert [k.get_secret_value() for k in keys] == ["fake-key-a"]


def test_api_keys_skip_empty_and_whitespace() -> None:
    settings = {
        "OPENROUTER_API_KEY": "   ",
        "OPENROUTER_API_KEY_2": "",
        "OPENROUTER_API_KEY_3": "  fake-key-3  ",
    }
    keys = collect_api_keys("OPENROUTER_API_KEY", settings)
    assert [k.get_secret_value() for k in keys] == ["fake-key-3"]


def test_api_keys_deduplicate_preserving_order() -> None:
    settings = {
        "OPENROUTER_API_KEY": "fake-key-a",
        "OPENROUTER_API_KEY_2": "fake-key-b",
        "OPENROUTER_API_KEY_3": "fake-key-a",
    }
    keys = collect_api_keys("OPENROUTER_API_KEY", settings)
    assert [k.get_secret_value() for k in keys] == ["fake-key-a", "fake-key-b"]


def test_api_keys_only_numbered_without_base() -> None:
    settings = {
        "OPENROUTER_API_KEY_3": "fake-key-3",
        "OPENROUTER_API_KEY_2": "fake-key-2",
    }
    keys = collect_api_keys("OPENROUTER_API_KEY", settings)
    assert [k.get_secret_value() for k in keys] == ["fake-key-2", "fake-key-3"]


def test_api_keys_split_between_environ_and_env_file(tmp_path: Path) -> None:
    providers_file = _write_providers(tmp_path, default_model="model-a")
    env_file = tmp_path / ".env"
    env_file.write_text(
        "OPENROUTER_API_KEY=fake-file-key\nOPENROUTER_API_KEY_3=fake-key-3\n",
        encoding="utf-8",
    )
    config = load_llm_config(
        provider="openrouter",
        environ={"OPENROUTER_API_KEY_2": "fake-env-key"},
        env_file=env_file,
        providers_file=providers_file,
    )
    assert [k.get_secret_value() for k in config.api_keys] == [
        "fake-file-key",
        "fake-env-key",
        "fake-key-3",
    ]


def test_missing_api_keys_raises_helpful_error(tmp_path: Path) -> None:
    providers_file = _write_providers(tmp_path, default_model="model-a")
    with pytest.raises(ConfigError) as exc_info:
        load_llm_config(
            provider="openrouter",
            environ={},
            env_file=tmp_path / ".env",
            providers_file=providers_file,
        )
    message = str(exc_info.value)
    assert "OPENROUTER_API_KEY" in message
    assert "openrouter" in message
    assert "never accepted as command-line arguments" in message


def test_config_repr_and_str_hide_api_keys(tmp_path: Path) -> None:
    providers_file = _write_providers(tmp_path, default_model="model-a")
    config = load_llm_config(
        provider="openrouter",
        environ={
            "OPENROUTER_API_KEY": "fake-key-a",
            "OPENROUTER_API_KEY_2": "fake-key-b",
        },
        env_file=tmp_path / ".env",
        providers_file=providers_file,
    )
    for rendered in (repr(config), str(config)):
        assert "fake-key-a" not in rendered
        assert "fake-key-b" not in rendered


@pytest.mark.parametrize(
    "line",
    ["1BAD=fake-secret-9", 'OPENROUTER_API_KEY="fake-secret-9'],
)
def test_invalid_env_line_error_hides_secret_value(tmp_path: Path, line: str) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"{line}\n", encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        read_env_file(env_file)
    assert "fake-secret-9" not in str(exc_info.value)


def test_providers_validation_error_hides_extra_api_key_value(
    tmp_path: Path,
) -> None:
    payload = {
        "providers": {
            "openrouter": {
                "adapter": "openai_compatible",
                "base_url": OPENROUTER_URL,
                "api_key_env": "OPENROUTER_API_KEY",
                "api_key": "fake-secret-9",
            }
        }
    }
    path = tmp_path / "providers.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ConfigError) as exc_info:
        load_providers(path)
    assert "fake-secret-9" not in str(exc_info.value)


def test_load_llm_config_has_no_secret_parameters() -> None:
    for name in inspect.signature(load_llm_config).parameters:
        lower = name.lower()
        assert "key" not in lower
        assert "secret" not in lower


def test_read_env_file_none_returns_empty() -> None:
    assert read_env_file(None) == {}


def test_read_env_file_missing_returns_empty(tmp_path: Path) -> None:
    assert read_env_file(tmp_path / "missing.env") == {}


def test_read_env_file_parses_supported_syntax(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n"
        "# leading comment\n"
        "   # indented comment\n"
        "PLAIN=value\n"
        "export EXPORTED=yes\n"
        "SINGLE='keep # hash'\n"
        'DOUBLE="keep # too"\n'
        "INLINE=hello # trailing comment\n"
        "EQUALS=a=b=c\n"
        "EMPTY=\n",
        encoding="utf-8",
    )
    assert read_env_file(env_file) == {
        "PLAIN": "value",
        "EXPORTED": "yes",
        "SINGLE": "keep # hash",
        "DOUBLE": "keep # too",
        "INLINE": "hello",
        "EQUALS": "a=b=c",
        "EMPTY": "",
    }


@pytest.mark.parametrize(
    "bad_line",
    ["JUSTTEXT", "1BAD=x", 'A="abc', 'A="x" y'],
)
def test_read_env_file_invalid_line_reports_line_number(
    tmp_path: Path, bad_line: str
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(f"OK=1\n{bad_line}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="line 2"):
        read_env_file(env_file)


def test_read_env_file_directory_raises_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        read_env_file(tmp_path)


def test_load_providers_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load_providers(tmp_path / "missing.json")


def test_load_providers_invalid_json_raises(tmp_path: Path) -> None:
    path = tmp_path / "providers.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_providers(path)


@pytest.mark.parametrize(
    "payload",
    [
        {
            "providers": {
                "openrouter": {
                    "adapter": "unknown_adapter",
                    "base_url": OPENROUTER_URL,
                    "api_key_env": "OPENROUTER_API_KEY",
                }
            }
        },
        {
            "providers": {
                "openrouter": {
                    "adapter": "openai_compatible",
                    "base_url": OPENROUTER_URL,
                }
            }
        },
        {
            "providers": {
                "openrouter": {
                    "adapter": "openai_compatible",
                    "base_url": OPENROUTER_URL,
                    "api_key_env": "OPENROUTER_API_KEY",
                    "extra_field": "nope",
                }
            }
        },
        {
            "providers": {
                "mock": {
                    "adapter": "openai_compatible",
                    "base_url": OPENROUTER_URL,
                    "api_key_env": "OPENROUTER_API_KEY",
                }
            }
        },
    ],
    ids=["unknown_adapter", "missing_field", "extra_field", "reserved_mock"],
)
def test_load_providers_invalid_schema_raises(
    tmp_path: Path, payload: dict[str, object]
) -> None:
    path = tmp_path / "providers.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ConfigError):
        load_providers(path)


@pytest.mark.parametrize(
    "selector",
    ["nonexistent", "https://example.invalid/v1"],
)
def test_unknown_provider_lists_known_providers(tmp_path: Path, selector: str) -> None:
    providers_file = _write_providers(tmp_path, default_model="model-a")
    with pytest.raises(ConfigError) as exc_info:
        load_llm_config(
            provider=selector,
            environ={"OPENROUTER_API_KEY": "fake-key-a"},
            env_file=tmp_path / ".env",
            providers_file=providers_file,
        )
    message = str(exc_info.value)
    assert "mock" in message
    assert "openrouter" in message


def test_collect_api_keys_returns_secret_str() -> None:
    keys = collect_api_keys(
        "OPENROUTER_API_KEY",
        {"OPENROUTER_API_KEY": "fake-key-a"},
    )
    assert len(keys) == 1
    assert isinstance(keys[0], SecretStr)
    assert keys[0].get_secret_value() == "fake-key-a"


def test_default_environ_is_process_environment_and_env_file_is_not_exported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENT_SMITH_PROVIDER", "mock")
    monkeypatch.delenv("AGENT_SMITH_MODEL", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("AGENT_SMITH_MODEL=file-model\n", encoding="utf-8")

    config = load_llm_config(env_file=env_file, providers_file=tmp_path / "x.json")

    assert config.is_mock
    assert config.model == "file-model"
    assert "AGENT_SMITH_MODEL" not in os.environ


def test_provider_argument_overrides_environment(tmp_path: Path) -> None:
    config = load_llm_config(
        provider="mock",
        environ={"AGENT_SMITH_PROVIDER": "openrouter"},
        env_file=None,
        providers_file=tmp_path / "missing.json",
    )
    assert config.is_mock


def test_load_providers_unreadable_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="Cannot read provider file"):
        load_providers(tmp_path)


def test_load_providers_error_names_field_location(tmp_path: Path) -> None:
    path = tmp_path / "providers.json"
    path.write_text(json.dumps({"providers": {"openrouter": {}}}), encoding="utf-8")
    with pytest.raises(ConfigError, match=r"providers\.openrouter\.base_url"):
        load_providers(path)


def test_unsuffixed_api_key_comes_before_suffix_one(tmp_path: Path) -> None:
    providers_file = _write_providers(tmp_path, default_model="model-a")
    for environ in (
        {"OPENROUTER_API_KEY_1": "fake-key-1", "OPENROUTER_API_KEY": "fake-key-a"},
        {"OPENROUTER_API_KEY": "fake-key-a", "OPENROUTER_API_KEY_1": "fake-key-1"},
    ):
        config = load_llm_config(
            provider="openrouter",
            environ=environ,
            env_file=None,
            providers_file=providers_file,
        )
        assert [k.get_secret_value() for k in config.api_keys] == [
            "fake-key-a",
            "fake-key-1",
        ]


def test_same_value_in_unsuffixed_and_suffix_one_counts_once() -> None:
    keys = collect_api_keys(
        "OPENROUTER_API_KEY",
        {"OPENROUTER_API_KEY_1": "fake-key-a", "OPENROUTER_API_KEY": "fake-key-a"},
    )
    assert [k.get_secret_value() for k in keys] == ["fake-key-a"]


@pytest.mark.parametrize("timeout", [0.001, 1, 900.0])
def test_positive_finite_timeout_is_accepted(tmp_path: Path, timeout: float) -> None:
    config = load_llm_config(
        provider="mock",
        request_timeout=timeout,
        environ={},
        env_file=None,
        providers_file=tmp_path / "missing.json",
    )
    assert config.request_timeout == timeout


@pytest.mark.parametrize("raw_timeout", ["", "   "])
def test_blank_timeout_variable_means_default(tmp_path: Path, raw_timeout: str) -> None:
    config = load_llm_config(
        provider="mock",
        environ={"AGENT_SMITH_REQUEST_TIMEOUT": raw_timeout},
        env_file=None,
        providers_file=tmp_path / "missing.json",
    )
    assert config.request_timeout == 60.0
