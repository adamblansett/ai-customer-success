# AI Account & Customer Success Manager

> Open-source, self-hosted AI customer success workbench for composite account health scoring, onboarding playbooks, QBR executive briefs, and HITL-gated renewal save offers.

**Roadmap Stage:** Phase 3 — Engineering, Security, Customer & Operational Specialists · **Status:** MVP Workbench Released (`v1.0.0`)

## Core Capabilities

- **Composite Account Health Scoring (`/api/v1/health-scores`):** Computes 0–100 health scores and churn-risk tiers (`healthy`, `watch`, `at_risk`) across product usage, support tickets, NPS, and renewal proximity.
- **Onboarding & Adoption Playbooks (`/api/v1/adoption`):** Tracks activation milestones, blocker notes, and completion state across key customer accounts.
- **QBR Executive Brief Generator (`/api/v1/qbr`):** Synthesizes ROI outcomes and expansion headroom into executive-ready QBR summaries.
- **HITL Renewal & Save-Play Gate (`/api/v1/renewals`):** Enforces an explicit HTTP `409 Conflict` Human-in-the-Loop CSM/VP approval gate before dispatching commercial discount offers or save outreach.
- **Cryptographic Audit Trail & PII Scrubbing (`/api/v1/audit`):** SHA-256 hash-chained audit ledger with chain verification plus stakeholder PII redaction (`redact_pii`) prior to cloud LLM calls.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the domain module plan.

## License

Licensed under the [MIT License](LICENSE).
