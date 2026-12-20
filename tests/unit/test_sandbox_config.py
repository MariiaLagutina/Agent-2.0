"""Tests of the sandbox configuration model."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from agent_smith.models import SandboxConfig

DEFAULT_IMPORTS = [
    "math",
    "math.*",
    "collections",
    "collections.*",
    "itertools",
    "re",
    "json",
    "typing",
    "typing.*",
    "functools",
    "operator",
    "heapq",
    "bisect",
    "copy",
    "string",
    "random",
    "datetime",
    "datetime.*",
    "array",
    "cmath",
]


def test_defaults_match_the_requirements() -> None:
    config = SandboxConfig()

    assert config.authorized_imports == DEFAULT_IMPORTS
    assert config.allowed_directories == ["/testbed", "/tmp/agent"]
    assert config.max_execution_time_seconds == 30
    assert config.max_memory_mb == 512


def test_json_file_overrides_only_the_fields_it_sets(tmp_path: Path) -> None:
    path = tmp_path / "sandbox.json"
    path.write_text('{"authorized_imports": ["math"], "max_memory_mb": 256}')

    config = SandboxConfig.model_validate_json(path.read_text())

    assert config.authorized_imports == ["math"]
    assert config.max_memory_mb == 256
    assert config.allowed_directories == ["/testbed", "/tmp/agent"]
    assert config.max_execution_time_seconds == 30


def test_empty_allowlists_are_kept() -> None:
    config = SandboxConfig.model_validate(
        {"authorized_imports": [], "allowed_directories": []}
    )

    assert config.authorized_imports == []
    assert config.allowed_directories == []


def test_default_lists_are_not_shared() -> None:
    first = SandboxConfig()
    first.authorized_imports.append("os")
    first.allowed_directories.append("/home")

    second = SandboxConfig()

    assert second.authorized_imports == DEFAULT_IMPORTS
    assert second.allowed_directories == ["/testbed", "/tmp/agent"]


def test_unknown_keys_are_ignored() -> None:
    config = SandboxConfig.model_validate({"network": True})

    assert "network" not in config.model_dump()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("authorized_imports", "math"),
        ("authorized_imports", [1]),
        ("authorized_imports", None),
        ("allowed_directories", "/testbed"),
        ("max_execution_time_seconds", "slow"),
        ("max_execution_time_seconds", 1.5),
        ("max_execution_time_seconds", None),
        ("max_memory_mb", "a lot"),
        ("max_memory_mb", None),
    ],
)
def test_invalid_values_raise(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        SandboxConfig.model_validate({field: value})
