#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"

if [[ -x "$BACKEND/.venv/bin/python" ]]; then
  export PATH="$BACKEND/.venv/bin:$PATH"
fi

cd "$BACKEND"

echo "==> ruff check"
ruff check app evals tests

echo "==> mypy (strict)"
mypy app evals tests

echo "==> pytest"
pytest

echo "==> offline AI evals"
python -m evals.run_evals

echo "Verification loop passed."
