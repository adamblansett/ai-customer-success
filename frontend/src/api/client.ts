import type {
  AuditLogEntry,
  AuditVerifyResult,
  CustomerAccount,
  DashboardSummary,
  HealthStatus,
  OnboardingMilestone,
  QbrDeck,
  RenewalOffer,
} from '../types/customerSuccess';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody.detail) detail = errBody.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export const csApi = {
  getHealth: () => requestJson<HealthStatus>('/api/v1/health'),
  getSummary: () => requestJson<DashboardSummary>('/api/v1/dashboard/summary'),
  listAccounts: () => requestJson<CustomerAccount[]>('/api/v1/health-scores'),
  listMilestones: () => requestJson<OnboardingMilestone[]>('/api/v1/adoption'),
  completeMilestone: (id: string) =>
    requestJson<OnboardingMilestone>(`/api/v1/adoption/${id}/progress`, {
      method: 'POST',
      body: JSON.stringify({ completion_pct: 100, blocker_notes: 'Completed via CS Workbench' }),
    }),
  listQbrs: () => requestJson<QbrDeck[]>('/api/v1/qbr'),
  generateQbr: (payload: {
    account_name: string;
    quarter_label: string;
    roi_summary: string;
    expansion_opportunity_usd: number;
  }) =>
    requestJson<QbrDeck>('/api/v1/qbr/generate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listOffers: () => requestJson<RenewalOffer[]>('/api/v1/renewals/offers'),
  approveOffer: (id: string, approved_by: string) =>
    requestJson<RenewalOffer>(`/api/v1/renewals/offers/${id}/approve`, {
      method: 'POST',
      body: JSON.stringify({ approved_by }),
    }),
  sendOffer: (id: string) =>
    requestJson<RenewalOffer>(`/api/v1/renewals/offers/${id}/send`, { method: 'POST' }),
  listAuditLogs: () => requestJson<AuditLogEntry[]>('/api/v1/audit'),
  verifyAudit: () => requestJson<AuditVerifyResult>('/api/v1/audit/verify'),
};
