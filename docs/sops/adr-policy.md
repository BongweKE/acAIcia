# SOP 005: Architecture Decision Records (ADRs)

- **Effective Date**: 2026-12-10
- **Status**: ACTIVE & MANDATORY
- **Applies to**: All engineers and AI coding agents making architectural choices

---

## 1. Purpose

ADRs capture *why* a decision was made, not just what was built, so the
rationale is never lost and is not re-litigated by every new contributor or agent.
The log lives in [`docs/adrs/`](../adrs/README.md).

---

## 2. When to write an ADR

Write an ADR when the change is **architecturally significant**:

- New external dependency or service integration.
- New data model or contract change (API, wire format, database schema, RPC).
- New security or authentication mechanism.
- New CI/CD or deployment pattern.
- New infrastructure or hosting decision.
- A change to the embedding/retrieval representation (dimensions, model).

Bug fixes, copy changes, and minor refactors do **not** need an ADR.

---

## 3. How to write one

1. Copy [`adr-template.md`](../adrs/adr-template.md) to
   `docs/adrs/NNNN-title-with-dashes.md` (next sequential number).
2. Fill Status (`Proposed` → `Accepted`), Date, Deciders, Related.
3. Complete Context, Decision Drivers, Considered Options, Decision Outcome,
   Consequences, Confirmation.
4. Add the row to [`docs/adrs/README.md`](../adrs/README.md).
5. Reference the ADR in the PR description and commit message.

---

## 4. Lifecycle & rules

- ADRs are **immutable once accepted**. To reverse a decision, write a new ADR
  that **supersedes** the old one (`Status: Superseded by ADR-NNNN`).
- ADRs are written **before or alongside** implementation, not retrospectively.
- CI enforces structure via `scripts/check-adrs.sh` (unique NNNN, listed in the
  README, declares a Status or Decision section).
