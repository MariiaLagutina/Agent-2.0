#!/usr/bin/env bash
# Prepare a development environment: Python 3.10, locked tools and Git hooks.
# Safe to run again at any time.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if ! command -v uv >/dev/null; then
    echo "uv is required: https://docs.astral.sh/uv/getting-started/installation/" >&2
    exit 1
fi

uv sync --locked
uv run --locked pre-commit install

echo "Setup complete. Run scripts/check.sh to check your work."
