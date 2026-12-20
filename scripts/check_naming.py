"""Check branch names, commit messages and Pull Request titles and descriptions.

The formats are defined in CONTRIBUTING.md section 3. Branches, titles and commit
subjects are descriptive. Commit bodies and the description carry the Jira issue, and
everything checked together must refer to the same one. A genuine merge commit, one
with more than one parent such as GitHub's "Update branch" creates, needs no Jira line.
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

MAX_SUBJECT_LENGTH = 72
KEY = r"AGENT-[1-9]\d*"
ISSUE = rf"(?P<issue>{KEY})"
BRANCH = re.compile(r"(feature|fix|refactor|test|docs|chore)/[a-z0-9]+(-[a-z0-9]+)*")
JIRA_TRAILER = re.compile(rf"Jira: {ISSUE}")
ISSUE_MENTION = re.compile(r"\bAGENT-?\d", re.IGNORECASE)

# Git ignores everything below this line, which `git commit --verbose` adds.
SCISSORS = "# ------------------------ >8 ------------------------"
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
JIRA_LINE = re.compile(r"^(?:- )?Jira:(.*)$", re.MULTILINE)
JIRA_KEY = re.compile(KEY)
JIRA_URL = re.compile(rf"https://mlsp\.atlassian\.net/browse/({KEY})")
MARKDOWN_LINK = re.compile(rf"\[({KEY})\]\(([^()\s]*)\)")
SQUASH_SUBJECT = re.compile(r"^- Squash subject:(.*)$", re.MULTILINE)
SQUASH_BODY = re.compile(r"^- Squash body:(.*)$", re.MULTILINE)
BACKTICKS = re.compile(r" *`([^`\n]*)` *")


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


def body_errors(subject: str, body: str) -> tuple[list[str], set[str]]:
    """Return the problems in a commit body and its Jira issue."""
    trailer = JIRA_TRAILER.fullmatch(body.split("\n\n")[-1].strip())
    if trailer and len(ISSUE_MENTION.findall(body)) == 1:
        return [], {trailer["issue"]}
    error = (
        f"commit '{subject}' needs a body that ends with a separate "
        "'Jira: AGENT-<number>' line and names no other issue"
    )
    return [error], set()


def check_message(message: str) -> tuple[list[str], set[str]]:
    """Return the problems in a commit message and its Jira issue."""
    subject, _, body = message.strip().partition("\n\n")
    # Git joins the lines of the first paragraph into the subject.
    subject = " ".join(subject.split())
    errors, issues = body_errors(subject, body)
    return subject_errors("commit", subject) + errors, issues


def jira_reference(value: str) -> str | None:
    """Return the issue of a Jira key, issue link or Markdown issue link."""
    value = value.strip()
    if JIRA_KEY.fullmatch(value):
        return value
    url = JIRA_URL.fullmatch(value)
    if url:
        return url[1]
    link = MARKDOWN_LINK.fullmatch(value)
    url = JIRA_URL.fullmatch(link[2]) if link else None
    if link and url and url[1] == link[1]:
        return link[1]
    return None


def backticked(kind: str, values: list[str]) -> tuple[list[str], str | None]:
    """Return the problems in an optional squash line and its value in backticks."""
    # Unfilled template lines are empty once comments are removed.
    filled = [value for value in values if value.strip()]
    if not filled:
        return [], None
    value = BACKTICKS.fullmatch(filled[0]) if len(filled) == 1 else None
    if not value:
        return [f"description needs at most one '- {kind}:' line, in backticks"], None
    return [], value[1]


def check_description(description: str) -> tuple[list[str], set[str]]:
    """Return the problems in a Pull Request description and its Jira issues.

    Only the Jira reference is required. A planned squash message is optional, but
    checked like a commit message when it is given. Other template sections are
    review information, not format rules.
    """
    # GitHub sends CRLF line endings. Comments are template instructions.
    text = COMMENT.sub("", description.replace("\r\n", "\n"))
    errors = []
    issues = set()

    references = [jira_reference(value) for value in JIRA_LINE.findall(text)]
    if references and all(references):
        issues |= {issue for issue in references if issue}
    else:
        errors.append(
            "description needs a 'Jira: AGENT-<number>' line, or 'Jira:' with "
            "the issue link"
        )

    subject_problems, subject = backticked(
        "Squash subject", SQUASH_SUBJECT.findall(text)
    )
    body_problems, body = backticked("Squash body", SQUASH_BODY.findall(text))
    errors += subject_problems + body_problems
    if subject is not None:
        errors += subject_errors("squash subject", subject)
    if body is not None:
        squash_errors, squash_issues = body_errors(subject or "squash", body)
        errors += squash_errors
        issues |= squash_issues
    return errors, issues


def read_message(path: str) -> str:
    """Return the message that Git will store, without comments and the verbose diff."""
    text = Path(path).read_text("utf-8").partition(SCISSORS)[0]
    return "\n".join(
        line.rstrip() for line in text.splitlines() if not line.startswith("#")
    )


def check_range(
    revisions: str, squash_only: bool = False
) -> tuple[list[str], set[str]]:
    """Return the problems in each commit of a range and their Jira issues.

    A genuine merge commit, recognized by its parents and not by its subject, needs
    no Jira line; one that has a valid line still counts for consistency. With
    squash_only, as on main, a merge commit is an error.
    """
    errors = []
    issues = set()
    log = git("log", "-z", "--format=%H%n%P%n%B", revisions)
    for record in log.split("\0"):
        commit, _, rest = record.partition("\n")
        parents, _, message = rest.partition("\n")
        if not commit:
            continue
        message_errors, message_issues = check_message(message)
        if len(parents.split()) > 1:
            if squash_only:
                message_errors = [f"merge commit {commit[:12]} is not allowed here"]
            else:
                message_errors = []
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
    parser.add_argument(
        "--squash-only",
        action="store_true",
        help="reject merge commits in the range, as on main",
    )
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
            results.append(check_range(args.range, args.squash_only))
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
