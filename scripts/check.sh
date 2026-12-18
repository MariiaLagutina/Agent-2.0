#!/usr/bin/env bash
# Run the quality checks shared by developers, Git hooks and CI.
#
# Usage: scripts/check.sh [confidentiality|lint|format|types|tests]...
# Without arguments, runs every check. All requested checks run even if one fails.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 2

run_check() {
    case "$1" in
        confidentiality) uv run --locked python scripts/check_confidentiality.py ;;
        lint) uv run --locked ruff check . ;;
        format) uv run --locked ruff format --check . ;;
        types) uv run --locked mypy ;;
        tests) uv run --locked pytest ;;
        *) echo "Unknown check: $1" >&2; return 2 ;;
    esac
}

if [ "$#" -eq 0 ]; then
    set -- confidentiality lint format types tests
fi

failed=()
for check in "$@"; do
    echo "==> $check"
    run_check "$check" || failed+=("$check")
done

if [ "${#failed[@]}" -gt 0 ]; then
    echo "FAILED: ${failed[*]}" >&2
    exit 1
fi
echo "All checks passed: $*"
