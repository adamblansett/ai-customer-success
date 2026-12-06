export interface HealthStatus {
  status: string;
  service: string;
  app_name: string;
  version: string;
  environment: string;
  llm_provider: string;
}

export interface DashboardSummary {
  managed_accounts: number;
  at_risk_accounts: number;
  total_arr_usd: number;
  avg_health_score: number;
  stalled_milestones: number;
  qbr_decks_ready: number;
  pending_hitl_offers: number;
  sent_offers: number;
}

export interface CustomerAccount {
  id: string;
  account_name: string;
  arr_usd: number;
  usage_score: number;
  support_tickets: number;
  nps_score: number;
  days_to_renewal: number;
  composite_health_score: number;
  churn_risk_tier: string;
  notes: string;
}

export interface OnboardingMilestone {
  id: string;
  account_name: string;
  milestone_name: string;
  owner_role: string;
  completion_pct: number;
  blocker_notes: string;
  status: string;
}

export interface QbrDeck {
  id: string;
  account_name: string;
  quarter_label: string;
  roi_summary: string;
  expansion_opportunity_usd: number;
  executive_brief: string;
  status: string;
}

export interface RenewalOffer {
  id: string;
  account_name: string;
  play_type: string;
  discount_pct: number;
  proposed_arr_usd: number;
  outreach_summary: string;
  status: string;
  approved_by: string | null;
}

export interface AuditLogEntry {
  id: string;
  sequence_num: number;
  actor: string;
  action: string;
  summary: string;
}

export interface AuditVerifyResult {
  valid: boolean;
  total_entries: number;
}
