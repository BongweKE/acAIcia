# acAIcia Architecture Decision Log

This directory contains the project's Architecture Decision Records (ADRs).
They capture architecturally significant decisions: what was decided, why, what
alternatives were considered, and what consequences follow.

ADRs are **immutable once accepted**. If a decision is reversed, a new ADR
**supersedes** the old one — never silently rewrite an accepted ADR.

## Convention

- Filename: `NNNN-title-with-dashes.md` (zero-padded sequential number).
- Template: [`adr-template.md`](adr-template.md).
- Status: `Proposed` → `Accepted` | `Rejected` | `Superseded by ADR-NNNN`.
- Each ADR is linked to its PR and referenced in the commit message.
- CI gate: `scripts/check-adrs.sh` (unique NNNN, listed in this README, declares
  a Status or a Decision section). Runs in `pr.yml`.

> Earlier ADRs (0001–0015) predate the template and use a looser heading style;
> they are grandfathered. New ADRs follow the template above.

## When to write an ADR

Write an ADR when the change is **architecturally significant**:

- New external dependency or service integration.
- New data model or contract change (API, wire format, database schema, RPC).
- New security or authentication mechanism.
- New CI/CD or deployment pattern.
- New infrastructure or hosting decision.
- A change to the embedding/retrieval representation (dimensions, model).

Bug fixes, copy changes, and minor refactors do **not** need an ADR.

## Decision log

| # | Title | Status | Date |
|---|-------|--------|------|
| [0001](0001-landscape-alliance-design-system-and-top-nav-redesign.md) | Landscape Alliance Design System & Top-Nav SPA Redesign | Approved | 2026-08-31 |
| [0002](0002-machine-uuid-guest-tracking-and-admin-model-governance.md) | Machine UUID Guest Tracking & Admin Model Governance | Approved | 2026-08-31 |
| [0003](0003-migration-from-chainlit-to-vite-react-spa.md) | Migration from Chainlit UI to Vite + React 18 SPA Frontend | Approved | 2026-08-15 |
| [0004](0004-serverless-multi-agent-rag-architecture-on-modal.md) | Serverless Multi-Agent RAG Architecture on Modal Cloud | Approved | 2026-08-18 |
| [0005](0005-hybrid-sparse-dense-retrieval-via-reciprocal-rank-fusion.md) | Hybrid Sparse-Dense Retrieval via Supabase Reciprocal Rank Fusion (RRF) | Approved | 2026-08-20 |
| [0006](0006-python-side-cosine-similarity-fallback-for-pgvector.md) | Python-Side Cosine Similarity Fallback for PostgREST pgvector Serialization | Approved | 2026-08-25 |
| [0007](0007-domain-bounded-semantic-cache-with-topic-isolation.md) | Domain-Bounded Semantic Cache with Topic Isolation, Vector Alignment, and 0.98 Threshold | Approved | 2026-08-31 |
| [0008](0008-query-polling-resilience-and-database-status-fallback.md) | Query Polling Resilience and Database Status Fallbacks | Approved | 2026-08-31 |
| [0009](0009-migrate-backend-from-modal-to-railway.md) | Migrate the Backend from Modal Cloud to Railway (Mistral-only) | Approved | 2026-09-28 |
| [0010](0010-database-security-posture-rls-deny-by-default.md) | Database Security Posture — RLS Deny-by-Default with a Service-Role Backend | Approved | 2026-09-28 |
| [0011](0011-multi-replica-shared-query-status-store.md) | Multi-Replica Shared Query Status Store | Accepted | 2026-09-29 |
| [0012](0012-native-pgvector-semantic-cache.md) | Native pgvector Semantic Cache | Accepted | 2026-09-29 |
| [0013](0013-cross-encoder-reranker-for-hybrid-search-precision.md) | Cross-Encoder Reranker for Hybrid Search Precision | Accepted | 2026-09-29 |
| [0014](0014-litellm-unified-model-gateway-with-multi-provider-fallback.md) | LiteLLM Unified Model Gateway with Multi-Provider Fallback | Accepted | 2026-09-29 |
| [0015](0015-database-schema-disambiguation-canary-integrity-evaluation-trends-aggregation.md) | Database Schema Disambiguation, Canary Integrity & Evaluation Trends Aggregation | Accepted | 2026-09-29 |
| [0016](0016-citation-source-reconciliation-and-references-stripping.md) | Citation Source Reconciliation and References Stripping | Accepted | 2026-10-01 |
| [0017](0017-modal-free-cpu-ingestion.md) | Modal-Free CPU Ingestion (Document Entry) | Accepted | 2026-12-10 |
| [0018](0018-mistral-enriched-data-entry.md) | Mistral-Enriched Data Entry (OCR + Metadata) | Accepted | 2026-12-10 |
