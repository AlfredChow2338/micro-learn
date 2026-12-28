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

echo "==> bandit"
bandit -r app -ll

echo "==> pytest"
pytest

if [[ -n "${TEST_POSTGRES_URL:-}${DATABASE_URL:-}" ]]; then
  echo "==> real Postgres E2E enabled"
else
  echo "==> real Postgres E2E skipped (set TEST_POSTGRES_URL or DATABASE_URL to enable)"
fi

echo "==> offline AI evals"
if command -v python >/dev/null 2>&1; then
  python -m evals.run_evals
else
  python3 -m evals.run_evals
fi

echo "Verification loop passed."
