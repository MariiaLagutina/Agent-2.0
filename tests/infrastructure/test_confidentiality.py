"""Tests for scripts/check_confidentiality.py.

Fake credentials are assembled at run time so that this file passes the check.
"""

import io
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from check_confidentiality import main, scan_content, scan_path

ROOT = Path(__file__).parents[2]
FAKE_KEY = "sk-or-v1-" + "0a1b2c3d" * 4
FAKE_VALUE = "a1b2c3d4" * 4

FORBIDDEN_PATHS = [
    "subject.md",
    "docs/Subject_v1.txt",
    "subject/page.py",
    "Agent-Smith.html",
    "notes.pdf",
    "moulinette/cli.py",
    "exam_sandbox.sh",
    "CLAUDE.md",
    "nested/GEMINI.md",
    ".claude/settings.json",
    ".mcp.json",
    ".env",
    ".env.local",
    "config/prod.env",
    "server.pem",
    "credentials-prod.json",
    "id_ed25519",
]

ALLOWED_PATHS = [
    "AGENTS.md",
    "README.md",
    "BENCHMARK_REPORT.md",
    ".env.example",
    "src/agent_smith/environment.py",
    "config/sandbox_template.json",
    "benchmarks/model-a/task-1/solution.json",
    "benchmarks/model-a/task-1/task.json",
]


@pytest.mark.parametrize("path", FORBIDDEN_PATHS)
def test_forbidden_paths_are_rejected_and_ignored(path: str) -> None:
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT
    )
    assert scan_path(path)
    assert ignored.returncode == 0


@pytest.mark.parametrize("path", ALLOWED_PATHS)
def test_project_files_are_accepted_and_trackable(path: str) -> None:
    ignored = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT
    )
    assert scan_path(path) == []
    assert ignored.returncode == 1


def test_archives_are_rejected() -> None:
    assert scan_path("data/backup.tar.gz")


@pytest.mark.parametrize(
    "text",
    [
        FAKE_KEY,
        "gsk_" + FAKE_VALUE,
        "ghp_" + FAKE_VALUE + "a1b2",
        "AIza" + FAKE_VALUE + "abc",
        "AQ." + FAKE_VALUE,
        "-----BEGIN OPENSSH " + "PRIVATE KEY-----",
        "PROVIDER_API_KEY_2=" + FAKE_VALUE,
        '{"api_key": "' + FAKE_VALUE + '"}',
        '{"llm_output": "{\\"api_key\\": \\"' + FAKE_VALUE + '\\"}"}',
        "Authorization: Bearer " + FAKE_VALUE,
        "Introduction " + ". " * 20 + "3",
    ],
)
def test_confidential_content_is_rejected(text: str) -> None:
    assert scan_content(text.encode(), "file.txt")


@pytest.mark.parametrize(
    "text",
    [
        'api_key = os.environ["PROVIDER_API_KEY"]',
        "PROVIDER_API_KEY=your-key-here",
        "api_key=load_configuration_value_2(name)",
        "api_key = settings.providers.openrouter_key_2",
        "task-identifier-with-many-words-2026",
        '{"total_input_tokens": 12345678901234567890}',
        "Loading... done",
    ],
)
def test_ordinary_content_is_accepted(text: str) -> None:
    assert scan_content(text.encode(), "file.txt") == []


def test_env_example_must_not_contain_values() -> None:
    assert scan_content(b"PROVIDER_API_KEY=\nLOG_LEVEL=info\n", ".env.example") == []
    assert scan_content(b"A=1\nPROVIDER_API_KEY=x\n", ".env.example") == [
        ".env.example:2: value in .env.example"
    ]


def test_index_scan_accepts_a_clean_repository(git: Callable[..., str]) -> None:
    Path("main.py").write_text("print('hello')\n")
    git("add", "main.py")
    assert main([]) == 0


def test_index_scan_finds_force_added_files(
    git: Callable[..., str], capsys: pytest.CaptureFixture[str]
) -> None:
    Path(".gitignore").write_text(".env\n")
    Path(".env").write_text(f"KEY={FAKE_KEY}\n")
    git("add", "--force", ".env")
    assert main([]) == 1

    output = "".join(capsys.readouterr())
    assert ".env: credentials file" in output
    assert FAKE_KEY not in output


def test_index_scan_uses_full_paths_in_subdirectories(
    git: Callable[..., str], monkeypatch: pytest.MonkeyPatch
) -> None:
    Path("subject").mkdir()
    Path("subject/page.py").touch()
    git("add", "--force", "subject/page.py")
    monkeypatch.chdir("subject")
    assert main([]) == 1


def test_index_scan_reads_staged_content(git: Callable[..., str]) -> None:
    Path("notes.txt").write_text(FAKE_KEY)
    git("add", "notes.txt")
    Path("notes.txt").write_text("removed from the working tree only")
    assert main([]) == 1


def test_index_scan_rejects_submodules(git: Callable[..., str]) -> None:
    git("commit", "--allow-empty", "--message=Base")
    commit = git("rev-parse", "HEAD")
    git("update-index", "--add", "--cacheinfo", f"160000,{commit},vendor")
    assert main([]) == 1


def test_range_scan_finds_content_removed_later(git: Callable[..., str]) -> None:
    git("commit", "--allow-empty", "--message=Base")
    Path("notes.txt").write_text(FAKE_KEY)
    git("add", "notes.txt")
    git("commit", "--message=Add notes")
    git("rm", "notes.txt")
    git("commit", "--message=Remove notes")

    assert main([]) == 0
    assert main(["--range", "HEAD~2..HEAD"]) == 1
    assert main(["--range", "HEAD~1..HEAD"]) == 0


def test_range_scan_checks_commit_messages(git: Callable[..., str]) -> None:
    git("commit", "--allow-empty", "--message=Base")
    git("commit", "--allow-empty", f"--message=Use {FAKE_KEY}")
    assert main(["--range", "HEAD~1..HEAD"]) == 1


def test_unknown_range_is_an_error(git: Callable[..., str]) -> None:
    assert main(["--range", "missing..HEAD"]) == 2


def test_text_scan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    message = tmp_path / "message"
    message.write_text("AGENT-1: Add parser\n")
    assert main(["--text", str(message)]) == 0

    stdin = io.TextIOWrapper(io.BytesIO(FAKE_KEY.encode()))
    monkeypatch.setattr(sys, "stdin", stdin)
    assert main(["--text", "-"]) == 1
