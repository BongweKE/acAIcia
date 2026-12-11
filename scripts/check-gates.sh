#!/usr/bin/env bash
set -euo pipefail

# check-gates.sh — runs all PR checks locally matching .github/workflows/pr.yml.
#
# Usage:
#   ./scripts/check-gates.sh
#
# Gates: ADR validation, backend pytest, frontend typecheck + production build.
# Run `scripts/install-hooks.sh` once so the pre-push guard protects main/staging.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

step() { printf '\n\033[0;34m==>\033[0m %s...\n' "$1"; }
ok()   { printf '\033[0;32m✓\033[0m %s\n' "$1"; }
fail() { printf '\033[0;31m✗ %s\033[0m\n' "$1" >&2; exit 1; }

# 1. ADR validation
step "Validating ADRs (docs/adrs/)"
bash scripts/check-adrs.sh || fail "ADR validation failed"
ok "ADR validation passed"

# 2. Backend tests
step "Backend pytest (tests/)"
if [ ! -x .venv/bin/python ]; then
  fail "No .venv/bin/python — create it: python -m venv .venv && .venv/bin/pip install -r requirements.txt"
fi
.venv/bin/python -m pytest tests/ -q || fail "Backend tests failed"
ok "Backend tests passed"

# 3. Frontend typecheck + build
step "Frontend typecheck + build (frontend/)"
if [ ! -d frontend/node_modules ]; then
  (cd frontend && npm ci) || fail "npm ci failed"
fi
(cd frontend && npm run build) || fail "Frontend build failed"
ok "Frontend build passed"

printf '\n\033[0;32m========================================\033[0m\n'
printf '\033[0;32m All local PR gates passed successfully! \033[0m\n'
printf '\033[0;32m========================================\033[0m\n'
