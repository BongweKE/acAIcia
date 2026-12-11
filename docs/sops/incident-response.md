# SOP 003: Incident Response & Communications

- **Effective Date**: 2026-12-10
- **Status**: ACTIVE
- **Applies to**: All engineers and operators of acAIcia

---

## 1. Purpose

acAIcia is an evidence-synthesis tool for researchers. A degraded or hallucinating
pipeline, or a data loss event, has direct research consequences. This SOP defines
how incidents are detected, declared, communicated, and reviewed.

---

## 2. Detect

Any operator who notices a production problem reports it immediately — do not
assume others see it. Signals:

- `/admin` dashboards showing spikes in `general_knowledge_fallback` (retrieval gap).
- `system_alerts` rows (retrieval-gap warnings, etc.).
- Railway deploy failures or Supabase errors.
- User reports of empty answers, wrong citations, or slow queries.

---

## 3. Declare & roles

- **Incident owner** — the maintainer/`admin` who declares severity and owns the fix.
- **Comms owner** — whoever keeps stakeholders informed (researcher channel,
  team channel).
- Escalate to the broader team for anything longer than 30 minutes or data-affecting.

Severity is recorded, not debated at length: **P0** (prod down / data loss),
**P1** (broken core flow), **P2** (degraded), **P3** (cosmetic).

---

## 4. Communicate

- First update **within 15 minutes** of declaration for researcher-visible issues:
  what is affected, what to do, and the next update time.
- Update at the stated time **even if nothing changed**.
- Send the **all-clear** on resolve.

---

## 5. Review

Post-incident, write a short blameless review: what happened, the detection gap,
the fix, and any SOP/docs change. If it reveals a gap, add it to
`docs/security-review-*.md`, a runbook, or a `docs/` gotcha — and a BACKLOG item
if tooling is missing.
