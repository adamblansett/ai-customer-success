import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from '../App';

function createMockFetch() {
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    const okJson = (data: unknown) => ({ ok: true, status: 200, json: async () => data });

    if (url.endsWith('/api/v1/health')) {
      return okJson({
        status: 'ok',
        service: 'ai-customer-success',
        app_name: 'AI Account & Customer Success Manager',
        version: '1.0.0',
        environment: 'test',
        llm_provider: 'mock',
      });
    }
    if (url.endsWith('/api/v1/dashboard/summary')) {
      return okJson({
        managed_accounts: 2,
        at_risk_accounts: 1,
        total_arr_usd: 150000,
        avg_health_score: 54.5,
        stalled_milestones: 1,
        qbr_decks_ready: 1,
        pending_hitl_offers: 2,
        sent_offers: 0,
      });
    }
    if (url.endsWith('/api/v1/health-scores')) {
      return okJson([
        {
          id: 'acct-1',
          account_name: 'Vanguard Retail Group',
          arr_usd: 54000,
          usage_score: 42,
          support_tickets: 6,
          nps_score: -15,
          days_to_renewal: 24,
          composite_health_score: 28,
          churn_risk_tier: 'at_risk',
          notes: 'Webhook backlog spike',
        },
      ]);
    }
    return okJson([]);
  });
}

describe('AI Account & Customer Success Manager workbench', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders live API health, KPIs, and account health tab', async () => {
    vi.stubGlobal('fetch', createMockFetch());
    const user = userEvent.setup();

    render(<App />);

    expect(
      screen.getByRole('heading', { name: 'AI Account & Customer Success Manager' }),
    ).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText(/API Healthy \(mock\)/i)).toBeInTheDocument();
    });
    expect(screen.getByText('Managed ARR')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Account Health/i }));
    await waitFor(() => {
      expect(screen.getByText(/Vanguard Retail Group/i)).toBeInTheDocument();
    });
  });
});
