"""Tests for the shared quality checks and the tool configuration."""

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
CHECK = ROOT / "scripts" / "check.sh"
TOOLS = Path(sys.executable).parent

GOOD_CODE = '"""Example."""\n\n\ndef double(value: int) -> int:\n    return value * 2\n'


def run_tool(tool: str, *args: str | Path) -> int:
    """Run an installed tool with the project configuration."""
    return subprocess.run([TOOLS / tool, *args], cwd=ROOT).returncode


@pytest.fixture
def fake_uv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Replace uv with a program that logs its arguments and fails on demand."""
    log = tmp_path / "calls.log"
    program = tmp_path / "uv"
    program.write_text(
        f'#!/bin/sh\necho "$*" >> "{log}"\n'
        'case "$*" in *"${FAIL_ON:-nothing}"*) exit 1 ;; esac\n'
    )
    program.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path), prepend=os.pathsep)
    return log


def test_every_check_runs_by_default(fake_uv: Path) -> None:
    assert subprocess.run([CHECK]).returncode == 0
    assert fake_uv.read_text().splitlines() == [
        "run --locked python scripts/check_confidentiality.py",
        "run --locked ruff check .",
        "run --locked ruff format --check .",
        "run --locked mypy",
        "run --locked pytest",
    ]


@pytest.mark.parametrize(
    "check", ["check_confidentiality", "ruff check", "ruff format", "mypy", "pytest"]
)
def test_one_failure_fails_the_run_without_hiding_other_checks(
    check: str, fake_uv: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAIL_ON", check)
    assert subprocess.run([CHECK]).returncode == 1
    assert len(fake_uv.read_text().splitlines()) == 5


def test_selected_and_unknown_checks(fake_uv: Path) -> None:
    assert subprocess.run([CHECK, "lint"]).returncode == 0
    assert fake_uv.read_text().splitlines() == ["run --locked ruff check ."]
    assert subprocess.run([CHECK, "unknown"]).returncode == 1


@pytest.mark.parametrize(
    ("tool", "args", "bad_code"),
    [
        ("ruff", ["check", "--no-cache"], "import os\n"),
        ("ruff", ["format", "--check", "--no-cache"], "value = {'a':1}\n"),
        ("mypy", ["--cache-dir", os.devnull], 'value: int = "text"\n'),
    ],
)
def test_tools_accept_good_code_and_reject_bad_code(
    tool: str, args: list[str], bad_code: str, tmp_path: Path
) -> None:
    config = ["--config-file" if tool == "mypy" else "--config", "pyproject.toml"]
    example = tmp_path / "example.py"
    example.write_text(GOOD_CODE)
    assert run_tool(tool, *args, *config, example) == 0
    example.write_text(bad_code)
    assert run_tool(tool, *args, *config, example) == 1


def test_failing_test_fails_the_test_run(tmp_path: Path) -> None:
    example = tmp_path / "test_example.py"
    arguments = ["-c", os.devnull, "-p", "no:cacheprovider", str(example)]
    example.write_text("def test_example() -> None:\n    assert True\n")
    assert run_tool("pytest", *arguments) == 0
    example.write_text("def test_example() -> None:\n    assert False\n")
    assert run_tool("pytest", *arguments) == 1


@pytest.fixture(scope="module")
def exported_credentials() -> Iterator[list[str]]:
    """Export fake credentials before the per-test environment cleanup runs."""
    names = ["EXAMPLE_API_KEY", "EXAMPLE_TOKEN"]
    with pytest.MonkeyPatch.context() as patch:
        for name in names:
            patch.setenv(name, "fake")
        yield names


def test_credentials_are_not_visible_to_tests(exported_credentials: list[str]) -> None:
    assert not [name for name in exported_credentials if name in os.environ]
