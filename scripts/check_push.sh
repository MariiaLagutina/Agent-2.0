#!/usr/bin/env bash
# Pre-push check. pre-commit provides the pushed refs in PRE_COMMIT_* variables.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

range="origin/main..${PRE_COMMIT_TO_REF:-HEAD}"
naming=(--range "$range")
case "${PRE_COMMIT_REMOTE_BRANCH:-}" in
    refs/heads/*) naming+=(--branch "${PRE_COMMIT_REMOTE_BRANCH#refs/heads/}") ;;
esac

uv run --locked python scripts/check_confidentiality.py --range "$range"
uv run --locked python scripts/check_naming.py "${naming[@]}"
