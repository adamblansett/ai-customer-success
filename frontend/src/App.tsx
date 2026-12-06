import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Award,
  HeartPulse,
  LayoutDashboard,
  Presentation,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';
import { csApi } from './api/client';
import type {
  AuditLogEntry,
  AuditVerifyResult,
  CustomerAccount,
  DashboardSummary,
  HealthStatus,
  OnboardingMilestone,
  QbrDeck,
  RenewalOffer,
} from './types/customerSuccess';

type TabId = 'overview' | 'health' | 'adoption' | 'qbr' | 'renewals' | 'audit';

const TABS: Array<{ id: TabId; label: string; icon: typeof LayoutDashboard }> = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'health', label: 'Account Health', icon: HeartPulse },
  { id: 'adoption', label: 'Adoption Playbooks', icon: Award },
  { id: 'qbr', label: 'QBR Briefs', icon: Presentation },
  { id: 'renewals', label: 'Renewals & HITL', icon: RefreshCw },
  { id: 'audit', label: 'Audit Trail', icon: ShieldCheck },
];

export default function App() {
  const [activeTab, setActiveTab] = useState<TabId>('overview');
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [offline, setOffline] = useState(false);
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [accounts, setAccounts] = useState<CustomerAccount[]>([]);
  const [milestones, setMilestones] = useState<OnboardingMilestone[]>([]);
  const [qbrs, setQbrs] = useState<QbrDeck[]>([]);
  const [offers, setOffers] = useState<RenewalOffer[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
  const [auditVerify, setAuditVerify] = useState<AuditVerifyResult | null>(null);
  const [qbrAcct, setQbrAcct] = useState('Northstar Logistics');
  const [qbrRoi, setQbrRoi] = useState('Saved 180 analyst hours/quarter via automated triage.');
  const [approverInput, setApproverInput] = useState('VP Customer Success');
  const [banner, setBanner] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const refreshAll = useCallback(async () => {
    try {
      const [sRes, aRes, mRes, qRes, oRes, audRes] = await Promise.all([
        csApi.getSummary(),
        csApi.listAccounts(),
        csApi.listMilestones(),
        csApi.listQbrs(),
        csApi.listOffers(),
        csApi.listAuditLogs(),
      ]);
      setSummary(sRes);
      setAccounts(aRes);
      setMilestones(mRes);
      setQbrs(qRes);
      setOffers(oRes);
      setAuditLogs(audRes);
    } catch {
      // handled cleanly in UI
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function boot() {
      try {
        const h = await csApi.getHealth();
        if (!cancelled) {
          setHealth(h);
          setOffline(false);
          await refreshAll();
        }
      } catch {
        if (!cancelled) setOffline(true);
      }
    }
    void boot();
    return () => {
      cancelled = true;
    };
  }, [refreshAll]);

  async function handleGenerateQbr(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setBanner(null);
    try {
      const deck = await csApi.generateQbr({
        account_name: qbrAcct,
        quarter_label: 'Q4-2026',
        roi_summary: qbrRoi,
        expansion_opportunity_usd: 22000,
      });
      setBanner(`Generated ${deck.quarter_label} QBR brief for ${deck.account_name}.`);
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'QBR generation failed');
    }
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wider text-indigo-600">
              Phase 3 — Self-Hosted Customer Success Workbench
            </p>
            <h1 className="mt-0.5 text-2xl font-bold tracking-tight">
              AI Account & Customer Success Manager
            </h1>
          </div>
          <div className="flex items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3.5 py-1.5 text-xs font-medium">
            <Activity
              className={`h-3.5 w-3.5 ${
                health?.status === 'ok'
                  ? 'text-emerald-600'
                  : offline
                  ? 'text-amber-600'
                  : 'text-slate-400'
              }`}
            />
            <span>
              {health?.status === 'ok'
                ? `API Healthy (${health.llm_provider})`
                : offline
                ? 'Offline Preview'
                : 'Connecting...'}
            </span>
          </div>
        </div>
        <nav className="mx-auto flex max-w-6xl gap-1 overflow-x-auto px-6">
          {TABS.map((tab) => {
            const Icon = tab.icon;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`flex items-center gap-1.5 border-b-2 px-3 py-2.5 text-xs font-medium ${
                  activeTab === tab.id
                    ? 'border-indigo-600 text-indigo-700'
                    : 'border-transparent text-slate-600 hover:text-slate-900'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {tab.label}
              </button>
            );
          })}
        </nav>
      </header>

      <main className="mx-auto max-w-6xl space-y-6 px-6 py-6">
        {banner && (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs text-emerald-900">
            {banner}
          </div>
        )}
        {errorMsg && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-900">
            {errorMsg}
          </div>
        )}

        {activeTab === 'overview' && (
          <section className="grid gap-4 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <p className="text-xs text-slate-500">Managed ARR</p>
              <p className="mt-1 text-2xl font-bold">
                ${(summary?.total_arr_usd ?? 0).toLocaleString()}
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <p className="text-xs text-slate-500">Avg Health Score</p>
              <p className="mt-1 text-2xl font-bold">{summary?.avg_health_score ?? 0}</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <p className="text-xs text-slate-500">At-Risk Accounts</p>
              <p className="mt-1 text-2xl font-bold text-rose-600">
                {summary?.at_risk_accounts ?? 0}
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4">
              <p className="text-xs text-slate-500">Pending HITL Offers</p>
              <p className="mt-1 text-2xl font-bold text-indigo-600">
                {summary?.pending_hitl_offers ?? 0}
              </p>
            </div>
          </section>
        )}

        {activeTab === 'health' && (
          <section className="space-y-3">
            {accounts.map((a) => (
              <article key={a.id} className="rounded-xl border border-slate-200 bg-white p-4 text-xs">
                <div className="flex justify-between font-semibold">
                  <span>
                    {a.account_name} (${a.arr_usd.toLocaleString()} ARR)
                  </span>
                  <span className="uppercase text-indigo-700">
                    Score {a.composite_health_score} · {a.churn_risk_tier}
                  </span>
                </div>
                <p className="mt-1 text-slate-600">
                  Usage {a.usage_score}% · Open Tickets {a.support_tickets} · NPS {a.nps_score} ·{' '}
                  {a.notes}
                </p>
              </article>
            ))}
          </section>
        )}

        {activeTab === 'adoption' && (
          <section className="space-y-3">
            {milestones.map((m) => (
              <div key={m.id} className="rounded-xl border border-slate-200 bg-white p-4 text-xs">
                <div className="flex justify-between font-semibold">
                  <span>
                    {m.account_name} · {m.milestone_name}
                  </span>
                  <span>
                    {m.completion_pct}% ({m.status})
                  </span>
                </div>
                <p className="mt-1 text-slate-600">{m.blocker_notes}</p>
                {m.status !== 'completed' && (
                  <button
                    type="button"
                    onClick={() => void csApi.completeMilestone(m.id).then(refreshAll)}
                    className="mt-2 rounded bg-indigo-600 px-2.5 py-1 text-white"
                  >
                    Mark 100% Complete
                  </button>
                )}
              </div>
            ))}
          </section>
        )}

        {activeTab === 'qbr' && (
          <section className="space-y-4">
            <form
              onSubmit={(e) => void handleGenerateQbr(e)}
              className="space-y-2 rounded-xl border border-slate-200 bg-white p-4 text-xs"
            >
              <input
                aria-label="Account name"
                value={qbrAcct}
                onChange={(e) => setQbrAcct(e.target.value)}
                className="w-full rounded border border-slate-300 px-3 py-1.5"
              />
              <input
                aria-label="ROI summary"
                value={qbrRoi}
                onChange={(e) => setQbrRoi(e.target.value)}
                className="w-full rounded border border-slate-300 px-3 py-1.5"
              />
              <button
                type="submit"
                className="rounded bg-indigo-600 px-3 py-1.5 font-medium text-white"
              >
                Synthesize QBR Executive Brief
              </button>
            </form>
            {qbrs.map((q) => (
              <div key={q.id} className="rounded-xl border border-slate-200 bg-white p-4 text-xs">
                <p className="font-semibold">
                  {q.account_name} ({q.quarter_label}) · Expansion $
                  {q.expansion_opportunity_usd.toLocaleString()}
                </p>
                <p className="mt-1 text-slate-600">{q.executive_brief}</p>
              </div>
            ))}
          </section>
        )}

        {activeTab === 'renewals' && (
          <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 text-xs">
            <div className="flex justify-between">
              <h2 className="text-sm font-semibold">HITL Renewal & Save-Play Gate</h2>
              <input
                aria-label="Approver"
                value={approverInput}
                onChange={(e) => setApproverInput(e.target.value)}
                className="rounded border border-slate-300 px-2 py-1"
              />
            </div>
            {offers.map((o) => (
              <div key={o.id} className="rounded border border-slate-200 p-3">
                <div className="flex justify-between font-semibold">
                  <span>
                    {o.account_name} · {o.play_type} ({o.discount_pct}% disc)
                  </span>
                  <span>{o.status}</span>
                </div>
                <p className="mt-1 text-slate-600">{o.outreach_summary}</p>
                <div className="mt-2 flex gap-2">
                  <button
                    type="button"
                    onClick={() => void csApi.approveOffer(o.id, approverInput).then(refreshAll)}
                    className="rounded bg-slate-800 px-2.5 py-1 text-white"
                  >
                    Approve Offer
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      void csApi
                        .sendOffer(o.id)
                        .then(refreshAll)
                        .catch((err) => setErrorMsg(err instanceof Error ? err.message : 'Blocked'))
                    }
                    className="rounded bg-indigo-600 px-2.5 py-1 text-white"
                  >
                    Send Outreach
                  </button>
                </div>
              </div>
            ))}
          </section>
        )}

        {activeTab === 'audit' && (
          <section className="rounded-xl border border-slate-200 bg-white p-4 space-y-2 text-xs">
            <div className="flex justify-between">
              <h2 className="text-sm font-semibold">SHA-256 Hash-Chained CS Audit</h2>
              <button
                type="button"
                onClick={() => void csApi.verifyAudit().then(setAuditVerify)}
                className="rounded bg-slate-900 px-2.5 py-1 text-white"
              >
                Verify Chain
              </button>
            </div>
            {auditVerify && (
              <p className="text-emerald-700">Valid: {String(auditVerify.valid)}</p>
            )}
            {auditLogs.map((l) => (
              <div key={l.id} className="rounded bg-slate-50 p-2">
                #{l.sequence_num} {l.action}: {l.summary}
              </div>
            ))}
          </section>
        )}
      </main>
    </div>
  );
}
