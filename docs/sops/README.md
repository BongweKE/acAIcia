# Standard Operating Procedures (SOPs)

Binding operational standards for the **acAIcia** platform: its multi-agent RAG
pipeline, development workflow, and deployment infrastructure.

| SOP ID | Title | Status | Scope |
| :--- | :--- | :--- | :--- |
| [SOP 001](branch-and-pr-governance.md) | **Branching, Pull Request & Deployment Governance** | ACTIVE & MANDATORY | Git branching, PR requirements, protected branches, zero direct pushes. |
| [SOP 002](change-management-deployment.md) | **Change Management & Deployment** | ACTIVE & MANDATORY | Staging-first pipeline, gated production promotion, migrations, rollback, definition of done. |
| [SOP 003](incident-response.md) | **Incident Response & Communications** | ACTIVE | Detection, declaration, roles, communication, post-incident review. |
| [SOP 004](backup-disaster-recovery.md) | **Backup & Disaster Recovery** | ACTIVE | Backup posture, restore drills, recovery expectations. |
| [SOP 005](adr-policy.md) | **Architecture Decision Records** | ACTIVE & MANDATORY | When and how to write ADRs, lifecycle, CI gate. |

---

## SOP Lifecycle & Rules

1. **Mandatory compliance**: all human contributors and autonomous AI coding
   agents MUST follow active SOPs.
2. **Updates & amendments**: any change to an SOP must be proposed via a feature
   branch and merged via a pull request with peer review.
3. **Relation to ADRs**:
   - **ADRs** (`docs/adrs/`) record *why* architectural decisions were made (SOP 005).
   - **SOPs** (`docs/sops/`) define *how* operations must be executed.
4. **Relation to CI/CD**: the pipeline mechanics live in `docs/ci-cd.md`; these
   SOPs define the human obligations around them.
