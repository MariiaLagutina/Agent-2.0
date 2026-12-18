"""Check branch names, commit messages and Pull Request titles and descriptions.

The formats are defined in CONTRIBUTING.md section 3. Branches, titles and commit
subjects are descriptive. Commit bodies and the description carry the Jira issue, and
everything checked together must refer to the same one.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

MAX_SUBJECT_LENGTH = 72
ISSUE = r"(?P<issue>AGENT-[1-9]\d*)"
BRANCH = re.compile(r"(feature|fix|refactor|test|docs|chore)/[a-z0-9]+(-[a-z0-9]+)*")
JIRA_TRAILER = re.compile(rf"Jira: {ISSUE}")
ISSUE_MENTION = re.compile(r"\bAGENT-?\d", re.IGNORECASE)

# Git ignores everything below this line, which `git commit --verbose` adds.
SCISSORS = "# ------------------------ >8 ------------------------"
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
JIRA_LINE = re.compile(r"^- Jira:(.*)$", re.MULTILINE)
JIRA_LINK = re.compile(
    rf" *\[{ISSUE}\]\(https://mlsp\.atlassian\.net/browse/(?P=issue)\) *"
)
SQUASH_SUBJECT = re.compile(r"^- Squash subject: *`([^`\n]*)` *$", re.MULTILINE)
SQUASH_BODY = re.compile(r"^- Squash body: *`([^`\n]*)` *$", re.MULTILINE)
CRITERIA = re.compile(r"^## Acceptance criteria *\n(.*?)(?=^## |\Z)", re.M | re.DOTALL)
CHECKBOX = re.compile(r"^- \[[ xX]\] +\S", re.MULTILINE)


def git(*args: str) -> str:
    """Return the output of a Git command."""
    result = subprocess.run(["git", *args], check=True, capture_output=True, text=True)
    return result.stdout


def branch_errors(branch: str) -> list[str]:
    """Return the problems in a branch name."""
    errors = []
    if not BRANCH.fullmatch(branch):
        errors.append("must be <type>/<short-description>")
    if ISSUE_MENTION.search(branch):
        errors.append("must not contain a Jira issue number")
    return [f"branch '{branch}' {error}" for error in errors]


def subject_errors(kind: str, text: str) -> list[str]:
    """Return the problems in a commit subject or a Pull Request title."""
    errors = []
    if not text.strip():
        errors.append("must not be empty")
    if len(text) > MAX_SUBJECT_LENGTH:
        errors.append(f"must fit in {MAX_SUBJECT_LENGTH} characters")
    if text.endswith("."):
        errors.append("must not end with a period")
    if ISSUE_MENTION.search(text):
        errors.append("must not contain a Jira issue number")
    return [f"{kind} '{text}' {error}" for error in errors]


def check_message(message: str) -> tuple[list[str], set[str]]:
    """Return the problems in a commit message and its Jira issue."""
    subject, _, body = message.strip().partition("\n\n")
    # Git joins the lines of the first paragraph into the subject.
    subject = " ".join(subject.split())
    errors = subject_errors("commit", subject)
    trailer = JIRA_TRAILER.fullmatch(body.split("\n\n")[-1].strip())
    if not trailer or len(ISSUE_MENTION.findall(body)) != 1:
        errors.append(
            f"commit '{subject}' needs a body that ends with a separate "
            "'Jira: AGENT-<number>' line and names no other issue"
        )
    return errors, {trailer["issue"]} if trailer else set()


def check_description(description: str) -> tuple[list[str], set[str]]:
    """Return the problems in a Pull Request description and its Jira issues."""
    # GitHub sends CRLF line endings. Comments are template instructions.
    text = COMMENT.sub("", description.replace("\r\n", "\n"))
    errors = []
    issues = set()

    jira_lines = JIRA_LINE.findall(text)
    link = JIRA_LINK.fullmatch(jira_lines[0]) if len(jira_lines) == 1 else None
    if link:
        issues.add(link["issue"])
    else:
        errors.append(
            "description needs one '- Jira: [AGENT-<number>](<its URL>)' line"
        )

    subjects = SQUASH_SUBJECT.findall(text)
    bodies = SQUASH_BODY.findall(text)
    if len(subjects) == len(bodies) == 1:
        squash_errors, squash_issues = check_message(f"{subjects[0]}\n\n{bodies[0]}")
        errors += squash_errors
        issues |= squash_issues
    else:
        errors.append(
            "description needs one '- Squash subject:' and one '- Squash body:' line, "
            "both in backticks"
        )

    criteria = CRITERIA.search(text)
    if not criteria or not CHECKBOX.search(criteria[1]):
        errors.append("description needs a checkbox for each acceptance criterion")
    return errors, issues


def read_message(path: str) -> str:
    """Return the message that Git will store, without comments and the verbose diff."""
    text = Path(path).read_text("utf-8").partition(SCISSORS)[0]
    return "\n".join(
        line.rstrip() for line in text.splitlines() if not line.startswith("#")
    )


def check_range(revisions: str) -> tuple[list[str], set[str]]:
    """Return the problems in each commit of a range and their Jira issues."""
    errors = []
    issues = set()
    for record in git("log", "-z", "--format=%H%n%B", revisions).split("\0"):
        commit, _, message = record.partition("\n")
        if commit:
            message_errors, message_issues = check_message(message)
            errors += message_errors
            issues |= message_issues
    return errors, issues


def main(argv: list[str] | None = None) -> int:
    """Check the given names and return the process exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--branch", help="branch name to check")
    parser.add_argument(
        "--current-branch", action="store_true", help="check the current branch"
    )
    parser.add_argument("--title", help="Pull Request title to check")
    parser.add_argument("--description", help="Pull Request description to check")
    parser.add_argument("--message-file", help="file that contains a commit message")
    parser.add_argument("--range", help="check each commit in a range such as A..B")
    args = parser.parse_args(argv)

    branches = [args.branch] if args.branch is not None else []
    results: list[tuple[list[str], set[str]]] = []
    try:
        if args.current_branch:
            # Empty when HEAD is detached: there is no branch to check.
            branches += git("branch", "--show-current").split()
        if args.message_file:
            results.append(check_message(read_message(args.message_file)))
        if args.range:
            results.append(check_range(args.range))
    except subprocess.CalledProcessError as error:
        print(f"Git failed: {error.stderr.strip()}", file=sys.stderr)
        return 2
    if args.description is not None:
        results.append(check_description(args.description))

    errors = [error for branch in branches for error in branch_errors(branch)]
    if args.title is not None:
        errors += subject_errors("title", args.title)
    errors += [error for problems, _ in results for error in problems]
    issues = set().union(*(found for _, found in results))
    if len(issues) > 1:
        errors.append(f"more than one Jira issue: {', '.join(sorted(issues))}")

    for problem in errors:
        print(problem, file=sys.stderr)
    if errors:
        print("Naming check failed: see CONTRIBUTING.md section 3.")
        return 1
    print("Naming check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
