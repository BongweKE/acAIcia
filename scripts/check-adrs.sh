#!/usr/bin/env bash
set -euo pipefail

# check-adrs.sh — validates the ADR log in docs/adrs/
#
# Gates enforced (deliberately non-breaking for the pre-existing ADRs):
#   1. Each ADR filename starts with a 4-digit NNNN number.
#   2. No duplicate NNNN numbers.
#   3. Each ADR is listed in README.md.
#   4. Each ADR declares a Status (frontmatter) or a Decision section.

DIR="docs/adrs"
README="$DIR/README.md"
ERRORS=0

if [ ! -d "$DIR" ]; then
  echo "ERROR: $DIR directory not found."
  exit 1
fi

ADR_FILES=$(find "$DIR" -maxdepth 1 -name '????-*.md' ! -name 'adr-template.md' | sort)

if [ -z "$ADR_FILES" ]; then
  echo "WARNING: No ADR files found in $DIR."
  exit 0
fi

for f in $ADR_FILES; do
  b=$(basename "$f")
  NNNN=$(printf '%s' "$b" | grep -oE '^[0-9]{4}')

  if [ -z "$NNNN" ]; then
    echo "ERROR: $b does not start with a 4-digit number."
    ERRORS=$((ERRORS + 1))
    continue
  fi

  # Status declaration (frontmatter bullet) OR a Decision section heading.
  if ! grep -qE '\*\*Status\*\*|^##+ .*Decision' "$f"; then
    echo "ERROR: $b has no Status declaration or Decision section."
    ERRORS=$((ERRORS + 1))
  fi

  # Must be listed in the README index.
  if [ -f "$README" ] && ! grep -qF "$b" "$README"; then
    echo "ERROR: $b is not listed in $README"
    ERRORS=$((ERRORS + 1))
  fi
done

DUPS=$(find "$DIR" -maxdepth 1 -name '????-*.md' ! -name 'adr-template.md' -exec basename {} \; \
  | grep -oE '^[0-9]{4}' | sort | uniq -d)
if [ -n "$DUPS" ]; then
  echo "ERROR: Duplicate ADR numbers found: $DUPS"
  ERRORS=$((ERRORS + 1))
fi

if [ "$ERRORS" -gt 0 ]; then
  echo ""
  echo "$ERRORS error(s) found. Fix before merging."
  exit 1
fi

echo "ADR check passed: $(printf '%s\n' "$ADR_FILES" | wc -l | tr -d ' ') ADRs validated."
