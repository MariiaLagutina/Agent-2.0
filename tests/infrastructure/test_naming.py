"""Tests for scripts/check_naming.py."""

from collections.abc import Callable
from pathlib import Path

import check_naming
import pytest
from check_naming import main

LINK = "[AGENT-1](https://mlsp.atlassian.net/browse/AGENT-1)"
DESCRIPTION = f"""\
## Task

- Jira: {LINK}
- Squash subject: `Fix CLI`
- Squash body: `Jira: AGENT-1`

## Acceptance criteria

- [ ] The CLI reports errors

## Implementation

- [x] Handle errors
"""


@pytest.mark.parametrize(
    "branch",
    [
        "docs/architecture-decisions",
        "feature/llm-client",
        "fix/provider-timeout",
        "refactor/agent-loop",
        "test/sandbox-isolation",
        "chore/python3-tools",
    ],
)
def test_valid_branches(branch: str) -> None:
    assert main(["--branch", branch]) == 0


@pytest.mark.parametrize(
    "branch",
    [
        "main",
        "",
        "llm-client",
        "hotfix/llm-client",
        "fix/",
        "fix/Provider-timeout",
        "fix/provider_timeout",
        "fix/provider--timeout",
        "fix/AGENT-12-cli",
        "fix/agent-12-cli",
        "fix/cli-agent12",
    ],
)
def test_invalid_branches(branch: str) -> None:
    assert main(["--branch", branch]) == 1


@pytest.mark.parametrize("title", ["Add sandbox CLI", "a" * 72])
def test_valid_titles(title: str) -> None:
    assert main(["--title", title]) == 0


@pytest.mark.parametrize(
    "title",
    ["", " ", "AGENT-12: Add CLI", "Add CLI (agent-12)", "Add CLI.", "a" * 73],
)
def test_invalid_titles(title: str) -> None:
    assert main(["--title", title]) == 1


@pytest.mark.parametrize(
    "message",
    [
        "Add sandbox CLI\n\nJira: AGENT-12",
        "a" * 72 + "\n\nJira: AGENT-1\n",
        "Add CLI\n\nReads a JSON file.\n\nJira: AGENT-12\n",
        "# Comment\n\nAdd CLI\n\n# Comment about AGENT-2\nJira: AGENT-12\n",
        f"Add CLI\n\nJira: AGENT-12\n{check_naming.SCISSORS}\ndiff\n\n+AGENT-2",
    ],
)
def test_valid_commit_messages(message: str, tmp_path: Path) -> None:
    path = tmp_path / "message"
    path.write_text(message)
    assert main(["--message-file", str(path)]) == 0


@pytest.mark.parametrize(
    "message",
    [
        "",
        "Jira: AGENT-12",
        "Add CLI",
        "Add CLI\nJira: AGENT-12",
        "AGENT-12: Add CLI",
        "AGENT-12: Add CLI\n\nJira: AGENT-12",
        "Add CLI for agent-12\n\nJira: AGENT-12",
        "Add CLI.\n\nJira: AGENT-12",
        "a" * 73 + "\n\nJira: AGENT-12",
        "Add CLI\n\nAGENT-12",
        "Add CLI\n\nJira: AGENT-0",
        "Add CLI\n\njira: AGENT-12",
        "Add CLI\n\nJira: AGENT-12.",
        "Add CLI\n\nJira: AGENT-12, AGENT-13",
        "Add CLI\n\nJira: AGENT-12\nJira: AGENT-12",
        "Add CLI\n\nJira: AGENT-13\n\nJira: AGENT-12",
        "Add CLI\n\nFollows AGENT-13.\n\nJira: AGENT-12",
        "Add CLI\n\nJira: AGENT-12\n\nReads a JSON file.",
        "Add CLI\n\nReads a JSON file.\nJira: AGENT-12",
    ],
)
def test_invalid_commit_messages(message: str, tmp_path: Path) -> None:
    path = tmp_path / "message"
    path.write_text(message)
    assert main(["--message-file", str(path)]) == 1


@pytest.mark.parametrize(
    "description",
    [
        DESCRIPTION,
        DESCRIPTION.replace("\n", "\r\n"),
        DESCRIPTION.replace("- [ ]", "- [x]"),
        DESCRIPTION + "\nFollows AGENT-2.\n",
    ],
)
def test_valid_descriptions(description: str) -> None:
    assert main([f"--description={description}"]) == 0


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (DESCRIPTION, ""),
        (LINK, "AGENT-1"),
        ("- Squash subject: `Fix CLI`\n", ""),
        ("- Squash body: `Jira: AGENT-1`\n", ""),
        ("`Fix CLI`", "`AGENT-1: Fix CLI`"),
        ("`Jira: AGENT-1`", "`AGENT-1`"),
        ("`Jira: AGENT-1`", "`Jira: AGENT-2`"),
        ("- [ ] The CLI reports errors", ""),
        ("- [ ] The CLI reports errors", "- The CLI reports errors"),
        ("The CLI reports errors", "<!-- criterion -->"),
    ],
)
def test_invalid_descriptions(old: str, new: str) -> None:
    assert old in DESCRIPTION
    assert main([f"--description={DESCRIPTION.replace(old, new)}"]) == 1


@pytest.mark.parametrize(
    "jira",
    [
        f"{LINK} {LINK}",
        f"{LINK}\n- Jira: {LINK}",
        f"{LINK} https://mlsp.atlassian.net/browse/AGENT-1",
        "[AGENT-2](https://mlsp.atlassian.net/browse/AGENT-1)",
        "[AGENT-1](https://mlsp.atlassian.net/browse/AGENT-2)",
        "[AGENT-1](https://mlsp.atlassian.net/browse/AGENT-12)",
        "[AGENT-2](https://mlsp.atlassian.net/browse/AGENT-2)",
        "[AGENT-1](https://mlsp.atlassian.net/browse/AGENT-1/extra)",
        "[AGENT-1](https://mlsp.atlassian.net/browse/AGENT-1-extra)",
        "[AGENT-1](https://mlsp.atlassian.net/browse/)",
        "[AGENT-1](https://mlsp.atlassian.net/AGENT-1)",
        "[AGENT-1](http://mlsp.atlassian.net/browse/AGENT-1)",
        "[AGENT-1](https://example.com/browse/AGENT-1)",
        "[AGENT-1](https://mlsp.atlassian.net/browse/AGENT-1",
        "https://mlsp.atlassian.net/browse/AGENT-1",
    ],
)
def test_invalid_jira_links(jira: str) -> None:
    description = DESCRIPTION.replace(LINK, jira)
    assert description != DESCRIPTION
    assert main([f"--description={description}"]) == 1


def test_description_and_commits_must_share_an_issue(tmp_path: Path) -> None:
    message = tmp_path / "message"
    arguments = [f"--description={DESCRIPTION}", "--message-file", str(message)]
    message.write_text("Fix CLI\n\nJira: AGENT-1")
    assert main(arguments) == 0
    message.write_text("Fix CLI\n\nJira: AGENT-2")
    assert main(arguments) == 1


def test_commit_message_on_current_branch(git: Callable[..., str]) -> None:
    git("commit", "--allow-empty", "--message=Base")
    message = Path("message")
    message.write_text("# Comment\n\nFix CLI\n\nDetails.\n\nJira: AGENT-1\n")
    arguments = ["--current-branch", "--range=main..HEAD"]
    arguments += ["--message-file", str(message)]

    assert main(arguments) == 1  # main is never a valid branch for commits

    git("switch", "--create", "fix/cli")
    assert main(arguments) == 0

    git("commit", "--allow-empty", "--message=Fix CLI\n\nJira: AGENT-1")
    assert main(arguments) == 0
    message.write_text("Fix CLI\n\nJira: AGENT-2\n")
    assert main(arguments) == 1


def test_wrapped_subject_is_checked_as_git_reports_it(tmp_path: Path) -> None:
    message = tmp_path / "message"
    message.write_text("Fix CLI\nand the parser.\n\nJira: AGENT-1\n")
    assert main(["--message-file", str(message)]) == 1


def test_detached_head_checks_only_the_message(git: Callable[..., str]) -> None:
    git("commit", "--allow-empty", "--message=Base")
    git("switch", "--detach")
    Path("message").write_text("Fix CLI\n\nJira: AGENT-1\n")
    assert main(["--current-branch", "--message-file", "message"]) == 0


def test_range_checks_every_commit(git: Callable[..., str]) -> None:
    git("commit", "--allow-empty", "--message=Base")
    git("commit", "--allow-empty", "--message=Invalid")
    git("commit", "--allow-empty", "--message=Fix CLI\n\nJira: AGENT-1")
    assert main(["--range", "HEAD~1..HEAD"]) == 0
    assert main(["--range", "HEAD~2..HEAD"]) == 1


def test_range_rejects_different_issues(git: Callable[..., str]) -> None:
    git("commit", "--allow-empty", "--message=Base")
    git("commit", "--allow-empty", "--message=Fix CLI\n\nJira: AGENT-1")
    git("commit", "--allow-empty", "--message=Add CLI\n\nJira: AGENT-2")
    assert main(["--range", "HEAD~2..HEAD"]) == 1


def test_unknown_range_is_an_error(git: Callable[..., str]) -> None:
    assert main(["--range", "missing..HEAD"]) == 2
