# AI Account & Customer Success Manager

> Open-source, self-hosted AI customer success workbench for composite account health scoring, onboarding playbooks, QBR executive briefs, and HITL-gated renewal save offers.

**Roadmap Stage:** Phase 3 — Engineering, Security, Customer & Operational Specialists · **Status:** Production Hardened (`v1.2.0`)

## Core Capabilities

- **Composite Account Health Scoring & Signed Telemetry Webhook (`/api/v1/health-scores`):** Computes 0–100 health scores and churn-risk tiers (`healthy`, `watch`, `at_risk`) across product usage, support tickets, NPS, and renewal proximity, plus HMAC-SHA256 signed `/webhooks/telemetry` auto-staging save plays.
- **Onboarding & Adoption Playbooks (`/api/v1/adoption`):** Tracks activation milestones, blocker notes, escalation state, and completion across key customer accounts.
- **QBR Executive Brief Generator (`/api/v1/qbr`):** Synthesizes ROI outcomes and expansion headroom into executive-ready QBR summaries.
- **HITL Renewal & Save-Play Gate (`/api/v1/renewals`):** Enforces an explicit HTTP `409 Conflict` Human-in-the-Loop CSM/VP approval gate before dispatching commercial discount offers or save outreach.
- **Celery Beat Scheduled Sweeps (`/api/v1/workers`):** Automated periodic sweeps for composite health rescoring, 30/60/90-day renewal & QBR readiness checks, stalled onboarding milestone escalations, and SHA-256 audit-chain verification with RBAC-protected manual triggers (`POST /api/v1/workers/tasks/{task_key}/run`).
- **Prometheus Telemetry & Cryptographic Audit Trail (`/metrics`, `/api/v1/audit`):** Rate-limit-exempt Prometheus 0.0.4 `/metrics` endpoint exposing HTTP latency/counts, at-risk ARR, churn tiers, HITL approval/409-block counters, worker run counters, and a live SHA-256 audit-chain integrity gauge alongside stakeholder PII redaction (`redact_pii`).
- **Playwright E2E Verification (`frontend/e2e/`):** Deterministic Chromium end-to-end suite wired into CI covering KPIs, account health & QBR synthesis, HTTP 409 HITL save-play gating, and SHA-256 audit verification.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the domain module plan.

## License

Licensed under the [MIT License](LICENSE).
