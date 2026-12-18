"""Detect confidential files and credentials before they reach the repository.

By default, scans every file in the Git index. Uses only the standard library and
Git objects, so it depends neither on .gitignore nor on installed packages.
Findings never include the matched text, because CI logs must stay clean too.
"""

import argparse
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

TEXT_OR_IMAGE = r"\.(md|txt|html?|tex|png|jpe?g)$"

PATH_RULES = [
    (rule, re.compile(pattern, re.IGNORECASE))
    for rule, pattern in [
        ("project subject", r"(^|/)subject/"),
        ("project subject", r"subject[^/]*" + TEXT_OR_IMAGE),
        ("project subject", r"agent[-_ ]?smith[^/]*" + TEXT_OR_IMAGE),
        ("document that may be the subject", r"\.(pdf|docx?|odt|rtf|epub)$"),
        ("grader", r"(^|/)moulinette[^/]*/"),
        ("grader", r"(^|/)exam_[^/]*\.sh$"),
        ("archive that cannot be scanned", r"\.(zip|tar|tgz|gz|bz2|xz|7z|rar)$"),
        (
            "personal AI configuration",
            r"(^|/)(CLAUDE(\.local)?\.md|GEMINI\.md|AGENTS\.override\.md|\.mcp\.json"
            r"|\.cursorrules|\.windsurfrules|\.aider[^/]*)$",
        ),
        (
            "personal AI configuration",
            r"(^|/)\.(claude|gemini|antigravity|agents?|codex|cursor|windsurf)/",
        ),
        ("credentials file", r"\.env$|(^|/)\.env\.(?!example$)[^/]*$|(^|/)\.envrc$"),
        ("credentials file", r"\.(pem|key)$|(^|/)\.(netrc|pypirc)$"),
        ("credentials file", r"(^|/)(credentials|secrets)[^/]*\.json$"),
        ("credentials file", r"(^|/)id_(rsa|ed25519)[^/]*$"),
    ]
]

CONTENT_RULES = [
    ("private key", re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (
        "API key or token",
        re.compile(
            rb"\b("
            rb"(sk|csk|xai|nvapi)-(?=[\w-]*\d)[\w-]{20,}"
            rb"|(gsk|hf|gh[opsur])_[A-Za-z0-9]{30,}"
            rb"|github_pat_\w{40,}"
            rb"|AIza[\w-]{35}"
            rb"|AQ\.[\w-]{30,}"
            rb"|AKIA[0-9A-Z]{16}"
            rb"|xox[abprs]-[\w-]{20,}"
            rb")"
        ),
    ),
    (
        "credential value",
        re.compile(
            rb"(api_?key(_\d+)?|access_token|auth_token)"
            rb"[\\\"']*\s*[:=]\s*[\\\"']*"
            rb"(?=[\w+/-]*\d)(?=[\w+/-]*[a-z])[\w+/-]{20,}(?![\w+/(-])",
            re.IGNORECASE,
        ),
    ),
    (
        "credential value",
        re.compile(rb"\bBearer\s+(?=[\w.+/-]*\d)[\w.+/-]{20,}", re.IGNORECASE),
    ),
    # Dotted leaders are typical of a table of contents extracted from a PDF.
    ("text extracted from a document", re.compile(rb"(\. ){10}")),
]

ENV_EXAMPLE_VALUE = re.compile(
    rb"^[ \t]*(export[ \t]+)?\w*(KEY|TOKEN|SECRET|PASSWORD)\w*[ \t]*=[ \t]*[^\s#]",
    re.IGNORECASE | re.MULTILINE,
)

SUBMODULE_MODE = "160000"


class Entry(NamedTuple):
    """A file version stored in Git."""

    mode: str
    blob: str
    path: str


def git(*args: str) -> bytes:
    """Return the output of a Git command."""
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def index_entries() -> Iterator[Entry]:
    """Yield every file in the index."""
    for record in git("ls-files", "--full-name", "--stage", "-z", ":/").split(b"\0"):
        if record:
            info, _, path = record.partition(b"\t")
            mode, blob, _ = info.decode().split()
            yield Entry(mode, blob, path.decode(errors="backslashreplace"))


def commit_entries(commit: str) -> Iterator[Entry]:
    """Yield every file added or changed by a commit."""
    fields = git(
        "diff-tree", "-r", "-m", "--root", "--no-commit-id", "--no-renames",
        "--diff-filter=d", "-z", commit,
    ).split(b"\0")  # fmt: skip
    for info, path in zip(fields[::2], fields[1::2], strict=False):
        _, mode, _, blob, _ = info.decode().split()
        yield Entry(mode, blob, path.decode(errors="backslashreplace"))


def scan_path(path: str) -> list[str]:
    """Return the rules broken by a file path."""
    return [f"{path}: {rule}" for rule, pattern in PATH_RULES if pattern.search(path)]


def scan_content(content: bytes, name: str) -> list[str]:
    """Return the rules broken by a file or message, with line numbers."""
    rules = list(CONTENT_RULES)
    if Path(name).name == ".env.example":
        rules.append(("value in .env.example", ENV_EXAMPLE_VALUE))
    findings = []
    for rule, pattern in rules:
        for match in pattern.finditer(content):
            line = content.count(b"\n", 0, match.end()) + 1
            findings.append(f"{name}:{line}: {rule}")
    return findings


def scan_entry(entry: Entry) -> list[str]:
    """Check the path and content of one file version."""
    findings = scan_path(entry.path)
    if entry.mode == SUBMODULE_MODE:
        return [*findings, f"{entry.path}: submodule that cannot be scanned"]
    return findings + scan_content(git("cat-file", "blob", entry.blob), entry.path)


def scan_range(revisions: str) -> list[str]:
    """Check every commit in a range, including files removed later."""
    findings = []
    for commit in git("rev-list", revisions).decode().split():
        message = git("show", "-s", "--format=%B", commit)
        results = scan_content(message, "commit message")
        for entry in commit_entries(commit):
            results += scan_entry(entry)
        findings += [f"{commit[:12]} {result}" for result in results]
    return findings


def main(argv: list[str] | None = None) -> int:
    """Run the requested scan and return the process exit code."""
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--range", help="scan each commit in a range such as A..B")
    source.add_argument("--text", metavar="FILE", help="scan a text; '-' reads stdin")
    args = parser.parse_args(argv)

    try:
        if args.range:
            findings = scan_range(args.range)
        elif args.text == "-":
            findings = scan_content(sys.stdin.buffer.read(), "text")
        elif args.text:
            findings = scan_content(Path(args.text).read_bytes(), "text")
        else:
            findings = [found for e in index_entries() for found in scan_entry(e)]
    except subprocess.CalledProcessError as error:
        print(f"Git failed: {error.stderr.decode().strip()}", file=sys.stderr)
        return 2

    for finding in dict.fromkeys(findings):
        print(finding, file=sys.stderr)
    if findings:
        print("Confidentiality check failed: see CONTRIBUTING.md section 2.")
        return 1
    print("Confidentiality check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
