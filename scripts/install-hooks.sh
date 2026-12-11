#!/usr/bin/env bash
# install-hooks.sh — point git at the repo's versioned hooks (.githooks/).
#
# Run once per clone:
#   scripts/install-hooks.sh
#
# Installs the `pre-push` guard that refuses direct pushes to protected
# branches (`main`, `staging`). The authoritative server-side guard is
# .github/workflows/main-guard.yml.
set -euo pipefail

repo_root="$(git rev-parse --show-toplevel)"
cd "$repo_root"

chmod +x .githooks/* 2>/dev/null || true
git config core.hooksPath .githooks

echo "Installed git hooks: core.hooksPath=.githooks"
echo "  - pre-push: refuses direct pushes to 'main' and 'staging' (override: ALLOW_MAIN_PUSH=1)"
