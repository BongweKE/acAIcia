# Security Policy

## Reporting a vulnerability

Do **not** open a public issue. Report privately via the GitHub security
advisory flow:

<https://github.com/BongweKE/acAIcia/security/advisories/new>

Include: what is affected, a minimal reproduction, and any observed impact.
We aim to acknowledge within 2 business days and coordinate a fix + advisory.

## What counts as a report-worthy issue

- Any path that bypasses the RLS deny-by-default posture on Supabase public
  tables (see ADR 0010).
- An unauthenticated `/admin/*` or `POST /settings` surface (ADR 0002).
- Prompt-injection / guardrail bypass in the Guardian agent.
- Leaked credentials, `SUPABASE_KEY` (service-role) or `MISTRAL_API_KEY` in
  git, logs, or CI output.

## Handling leaked secrets

If a secret is committed, **rotate it immediately** — do not only delete the
commit (it remains in git history). `pr.yml` runs a `gitleaks` secret scan, but
rotation is the real fix.

## Security tooling

- `.github/workflows/pr.yml` — `gitleaks` secret scan on every PR.
- `docs/sops/` — incident response and change-management procedures.
- `docs/adrs/0010-*` — RLS deny-by-default posture.
