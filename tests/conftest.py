"""Shared fixtures."""

import os
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

Git = Callable[..., str]


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate tests from credentials and from the repository that runs the hooks."""
    for name in os.environ:
        if re.search(r"^GIT_|^PRE_COMMIT|API_?KEY|TOKEN|SECRET", name, re.IGNORECASE):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")


@pytest.fixture
def git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Git:
    """Enter an empty temporary repository and return a Git command runner."""
    monkeypatch.chdir(tmp_path)

    def run(*args: str) -> str:
        result = subprocess.run(
            ["git", *args], check=True, capture_output=True, text=True
        )
        return result.stdout.strip()

    run("init", "--initial-branch=main")
    return run
