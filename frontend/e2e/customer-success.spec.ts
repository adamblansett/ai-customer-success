import { expect, test, type Page } from '@playwright/test';

interface MockState {
  offers: Array<{
    id: string;
    account_name: string;
    play_type: string;
    discount_pct: number;
    proposed_arr_usd: number;
    outreach_summary: string;
    status: string;
    approved_by: string | null;
    approved_at: string | null;
    sent_at: string | null;
    created_at: string;
  }>;
  qbrs: Array<{
    id: string;
    account_name: string;
    quarter_label: string;
    roi_summary: string;
    expansion_opportunity_usd: number;
    executive_brief: string;
    status: string;
    generated_at: string;
  }>;
  auditLogs: Array<{
    id: string;
    sequence_num: number;
    actor: string;
    action: string;
    entity_type: string;
    entity_id: string;
    summary: string;
    metadata_json: Record<string, unknown>;
    prev_hash: string;
    entry_hash: string;
    created_at: string;
  }>;
}

function createInitialState(): MockState {
  const now = '2026-12-27T12:00:00Z';
  return {
    offers: [
      {
        id: 'offer-vanguard-1',
        account_name: 'Vanguard Retail Group',
        play_type: 'save_play_concierge_discount',
        discount_pct: 12,
        proposed_arr_usd: 47520,
        outreach_summary:
          '12% 12-month save discount paired with dedicated SA migration workshop.',
        status: 'pending_approval',
        approved_by: null,
        approved_at: null,
        sent_at: null,
        created_at: now,
      },
      {
        id: 'offer-northstar-2',
        account_name: 'Northstar Logistics',
        play_type: 'multi_year_expansion',
        discount_pct: 5,
        proposed_arr_usd: 118000,
        outreach_summary: '24-month expansion bundle adding EU compliance module.',
        status: 'pending_approval',
        approved_by: null,
        approved_at: null,
        sent_at: null,
        created_at: now,
      },
    ],
    qbrs: [
      {
        id: 'qbr-1',
        account_name: 'Northstar Logistics',
        quarter_label: 'Q4-2026',
        roi_summary: 'Reduced manual invoice triage time by 41% across 3 regional hubs.',
        expansion_opportunity_usd: 28000,
        executive_brief:
          '[mock] QBR highlights 41% ops savings and multi-entity add-on fit.',
        status: 'ready',
        generated_at: now,
      },
    ],
    auditLogs: [
      {
        id: 'aud-1',
        sequence_num: 1,
        actor: 'ai-cs-bootstrap',
        action: 'portfolio_health_seeded',
        entity_type: 'customer_account',
        entity_id: 'acct-vanguard',
        summary: 'Initialized CS health scores, onboarding milestones, QBR, and renewal offers.',
        metadata_json: {},
        prev_hash: '0'.repeat(64),
        entry_hash: 'a'.repeat(64),
        created_at: now,
      },
    ],
  };
}

async function registerCustomerSuccessRoutes(page: Page, state: MockState): Promise<void> {
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();

    if (path === '/api/v1/health' && method === 'GET') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          status: 'ok',
          service: 'ai-customer-success',
          app_name: 'AI Account & Customer Success Manager',
          version: '1.2.0',
          environment: 'test',
          llm_provider: 'mock',
        }),
      });
      return;
    }

    if (path === '/api/v1/dashboard/summary' && method === 'GET') {
      const pendingCount = state.offers.filter((o) => o.status === 'pending_approval').length;
      const sentCount = state.offers.filter((o) => o.status === 'sent').length;
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          managed_accounts: 2,
          at_risk_accounts: 1,
          total_arr_usd: 150000,
          avg_health_score: 54.5,
          stalled_milestones: 1,
          qbr_decks_ready: state.qbrs.length,
          pending_hitl_offers: pendingCount,
          sent_offers: sentCount,
        }),
      });
      return;
    }

    if (path === '/api/v1/health-scores' && method === 'GET') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([
          {
            id: 'acct-vanguard',
            account_name: 'Vanguard Retail Group',
            arr_usd: 54000,
            usage_score: 42,
            support_tickets: 6,
            nps_score: -15,
            days_to_renewal: 24,
            composite_health_score: 18,
            churn_risk_tier: 'at_risk',
            notes: 'Executive sponsor departed; webhook backlog caused ticket spike.',
            updated_at: '2026-12-27T12:00:00Z',
          },
          {
            id: 'acct-northstar',
            account_name: 'Northstar Logistics',
            arr_usd: 96000,
            usage_score: 88,
            support_tickets: 1,
            nps_score: 62,
            days_to_renewal: 110,
            composite_health_score: 82,
            churn_risk_tier: 'healthy',
            notes: 'Strong SSO adoption and automated analytics rollout.',
            updated_at: '2026-12-27T12:00:00Z',
          },
        ]),
      });
      return;
    }

    if (path === '/api/v1/adoption' && method === 'GET') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify([
          {
            id: 'ms-1',
            account_name: 'Vanguard Retail Group',
            milestone_name: 'Warehouse Webhook Pipeline Cutover',
            owner_role: 'Onboarding CSM',
            completion_pct: 45,
            blocker_notes: 'Awaiting IT firewall allowlist for staging webhook replay.',
            status: 'in_progress',
            updated_at: '2026-12-27T12:00:00Z',
          },
        ]),
      });
      return;
    }

    if (path === '/api/v1/qbr' && method === 'GET') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(state.qbrs),
      });
      return;
    }

    if (path === '/api/v1/qbr/generate' && method === 'POST') {
      const body = request.postDataJSON() as {
        account_name: string;
        quarter_label: string;
        roi_summary: string;
        expansion_opportunity_usd: number;
      };
      const newDeck = {
        id: `qbr-${state.qbrs.length + 1}`,
        account_name: body.account_name,
        quarter_label: body.quarter_label,
        roi_summary: body.roi_summary,
        expansion_opportunity_usd: body.expansion_opportunity_usd,
        executive_brief: `[mock] QBR highlights executive ROI for ${body.account_name}: ${body.roi_summary}`,
        status: 'ready',
        generated_at: '2026-12-27T12:05:00Z',
      };
      state.qbrs = [newDeck, ...state.qbrs];
      await route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify(newDeck),
      });
      return;
    }

    if (path === '/api/v1/renewals/offers' && method === 'GET') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(state.offers),
      });
      return;
    }

    const approveMatch = path.match(/^\/api\/v1\/renewals\/offers\/([^/]+)\/approve$/);
    if (approveMatch && method === 'POST') {
      const offerId = approveMatch[1];
      const payload = request.postDataJSON() as { approved_by: string };
      const target = state.offers.find((o) => o.id === offerId);
      if (!target) {
        await route.fulfill({ status: 404, body: JSON.stringify({ detail: 'Offer not found' }) });
        return;
      }
      target.status = 'approved';
      target.approved_by = payload.approved_by;
      target.approved_at = '2026-12-27T12:10:00Z';
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(target),
      });
      return;
    }

    const sendMatch = path.match(/^\/api\/v1\/renewals\/offers\/([^/]+)\/send$/);
    if (sendMatch && method === 'POST') {
      const offerId = sendMatch[1];
      const target = state.offers.find((o) => o.id === offerId);
      if (!target) {
        await route.fulfill({ status: 404, body: JSON.stringify({ detail: 'Offer not found' }) });
        return;
      }
      if (target.status !== 'approved' || !target.approved_by) {
        await route.fulfill({
          status: 409,
          contentType: 'application/json',
          body: JSON.stringify({
            detail: `HITL CSM/VP approval required before sending commercial '${target.play_type}' offer to ${target.account_name}.`,
          }),
        });
        return;
      }
      target.status = 'sent';
      target.sent_at = '2026-12-27T12:11:00Z';
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(target),
      });
      return;
    }

    if (path === '/api/v1/audit' && method === 'GET') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(state.auditLogs),
      });
      return;
    }

    if (path === '/api/v1/audit/verify' && method === 'GET') {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          valid: true,
          total_entries: state.auditLogs.length,
          latest_hash: state.auditLogs[0]?.entry_hash ?? null,
          broken_at_sequence: null,
        }),
      });
      return;
    }

    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify([]),
    });
  });
}

test.describe('AI Account & Customer Success Manager E2E Workbench', () => {
  test('renders live dashboard KPIs and healthy API status badge', async ({ page }) => {
    const state = createInitialState();
    await registerCustomerSuccessRoutes(page, state);

    await page.goto('/');

    await expect(
      page.getByRole('heading', { name: 'AI Account & Customer Success Manager' }),
    ).toBeVisible();
    await expect(page.getByText('API Healthy (mock)')).toBeVisible();
    await expect(page.getByText('Managed ARR')).toBeVisible();
    await expect(page.getByText('$150,000')).toBeVisible();
    await expect(page.getByText('Avg Health Score')).toBeVisible();
    await expect(page.getByText('54.5')).toBeVisible();
    await expect(page.getByText('At-Risk Accounts')).toBeVisible();
    await expect(page.getByText('Pending HITL Offers')).toBeVisible();
  });

  test('displays account health/churn scoring and synthesizes a QBR executive brief', async ({
    page,
  }) => {
    const state = createInitialState();
    await registerCustomerSuccessRoutes(page, state);

    await page.goto('/');
    await expect(page.getByText('API Healthy (mock)')).toBeVisible();

    await page.getByRole('button', { name: /Account Health/i }).click();
    await expect(page.getByText(/Vanguard Retail Group/i)).toBeVisible();
    await expect(page.getByText(/Score 18 · at_risk/i)).toBeVisible();
    await expect(page.getByText(/Northstar Logistics/i)).toBeVisible();
    await expect(page.getByText(/Score 82 · healthy/i)).toBeVisible();

    await page.getByRole('button', { name: /QBR Briefs/i }).click();
    await page.getByLabel('Account name').fill('Vanguard Retail Group');
    await page
      .getByLabel('ROI summary')
      .fill('Cut fulfillment exceptions by 32% post-cutover.');
    await page.getByRole('button', { name: /Synthesize QBR Executive Brief/i }).click();

    await expect(
      page.getByText('Generated Q4-2026 QBR brief for Vanguard Retail Group.'),
    ).toBeVisible();
    await expect(
      page.getByText(
        /QBR highlights executive ROI for Vanguard Retail Group: Cut fulfillment exceptions by 32%/i,
      ),
    ).toBeVisible();
  });

  test('enforces HTTP 409 HITL approval gate before dispatching commercial save play', async ({
    page,
  }) => {
    const state = createInitialState();
    await registerCustomerSuccessRoutes(page, state);

    await page.goto('/');
    await expect(page.getByText('API Healthy (mock)')).toBeVisible();

    await page.getByRole('button', { name: /Renewals & HITL/i }).click();
    await expect(page.getByText(/Vanguard Retail Group · save_play_concierge_discount/i)).toBeVisible();

    // Attempt dispatch prior to approval -> must surface HTTP 409 HITL block error
    await page.getByRole('button', { name: 'Send Outreach' }).first().click();
    await expect(
      page.getByText(
        /HITL CSM\/VP approval required before sending commercial 'save_play_concierge_discount' offer to Vanguard Retail Group\./i,
      ),
    ).toBeVisible();

    // Grant explicit HITL approval and then dispatch successfully
    await page.getByLabel('Approver').fill('VP Customer Success');
    await page.getByRole('button', { name: 'Approve Offer' }).first().click();
    await expect(page.getByText('approved', { exact: true }).first()).toBeVisible();

    await page.getByRole('button', { name: 'Send Outreach' }).first().click();
    await expect(page.getByText('sent', { exact: true }).first()).toBeVisible();
  });

  test('verifies SHA-256 hash-chained audit ledger integrity from the Audit Trail tab', async ({
    page,
  }) => {
    const state = createInitialState();
    await registerCustomerSuccessRoutes(page, state);

    await page.goto('/');
    await expect(page.getByText('API Healthy (mock)')).toBeVisible();

    await page.getByRole('button', { name: /Audit Trail/i }).click();
    await expect(page.getByText('SHA-256 Hash-Chained CS Audit')).toBeVisible();
    await expect(page.getByText(/#1 portfolio_health_seeded/i)).toBeVisible();

    await page.getByRole('button', { name: 'Verify Chain' }).click();
    await expect(page.getByText('Valid: true')).toBeVisible();
  });
});
