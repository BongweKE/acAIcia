#!/usr/bin/env bash
# setup-github-secrets.sh — seed GitHub Actions secrets & variables for acAIcia.
#
# Prereq: `gh auth login` (or export GH_TOKEN). Runs from the repo root.
#
# What this script can set (machine-reachable):
#   - secrets pulled from backend/.env: SUPABASE_URL, SUPABASE_KEY, MISTRAL_API_KEY
#   - a freshly generated ADMIN_API_KEY (openssl rand -hex 24) for CI
#   - non-secret variables: API URLs, Railway project/env IDs
#
# What it CANNOT set (must be created on the provider dashboard by a human):
#   - RAILWAY_TOKEN_STAGING / RAILWAY_TOKEN_PRODUCTION  (Railway → project → Settings → Tokens)
#   - MISTRAL_API_KEY_STAGING (a separate Mistral API key for staging, if desired)
#   - a staging Supabase project (SUPABASE_URL_STAGING / SUPABASE_KEY_STAGING)
#
# See docs/ci-cd.md → "Required GitHub secrets & variables".
set -euo pipefail

REPO="${REPO:-BongweKE/acAIcia}"
ENV_FILE="${ENV_FILE:-backend/.env}"

say() { printf '\033[0;34m→\033[0m %s\n' "$1"; }
ok()  { printf '\033[0;32m✓\033[0m %s\n' "$1"; }
skip() { printf '\033[1;33m−\033[0m %s\n' "$1"; }

# Set a GitHub secret from a KEY=VALUE line in the env file, without echoing it.
set_secret_from_env() {
  local name="$1" var="$2"
  if [ ! -f "$ENV_FILE" ]; then
    skip "$name: $ENV_FILE not found — set manually: gh secret set $name --repo $REPO"
    return
  fi
  local val
  val="$(grep -E "^${var}=" "$ENV_FILE" | head -1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//")"
  if [ -z "$val" ]; then
    skip "$name: ${var} not found in $ENV_FILE"
    return
  fi
  printf '%s' "$val" | gh secret set "$name" --repo "$REPO"
  ok "$name set from $ENV_FILE"
}

say "Seeding GitHub secrets for $REPO"

say "Secrets (pulled from $ENV_FILE)"
set_secret_from_env SUPABASE_URL SUPABASE_URL
set_secret_from_env SUPABASE_KEY SUPABASE_KEY
set_secret_from_env MISTRAL_API_KEY MISTRAL_API_KEY

say "Generating ADMIN_API_KEY (CI test fallback; does not touch Railway)"
if ! gh secret list --repo "$REPO" | grep -q '^ADMIN_API_KEY'; then
  openssl rand -hex 24 | gh secret set ADMIN_API_KEY --repo "$REPO"
  ok "ADMIN_API_KEY set (random)"
else
  skip "ADMIN_API_KEY already set"
fi

say "Variables (non-secret)"
gh variable set API_URL_STAGING --repo "$REPO" --body "https://acaicia-backend-staging.up.railway.app"
gh variable set API_URL_PRODUCTION --repo "$REPO" --body "https://acaicia-backend-production.up.railway.app"
gh variable set RAILWAY_PROJECT_ID --repo "$REPO" --body "b382fd9e-e95c-4325-998e-94f812795bd3"
gh variable set RAILWAY_STAGING_ENV_ID --repo "$REPO" --body "0ff3de84-a36b-4080-92dc-17e3f15285c7"
gh variable set RAILWAY_PRODUCTION_ENV_ID --repo "$REPO" --body "ff475f77-db1d-4d19-97b2-78b64ec9e859"
ok "variables set"

cat <<'EOF'

Next, create the two Railway project tokens (this script cannot mint them):
  1. https://railway.com/ → project "acaicia" → Settings → Tokens
  2. Create one token scoped to the **staging** environment, and one to **production**.
  3. gh secret set RAILWAY_TOKEN_STAGING    --repo BongweKE/acAIcia
     gh secret set RAILWAY_TOKEN_PRODUCTION --repo BongweKE/acAIcia

See docs/ci-cd.md for the full list.
EOF
