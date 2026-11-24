// @vitest-environment jsdom
// The equipment downtime and replacement plan pages against a fake API: they
// show what the API returns, and pass the filters on as the API expects.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { setTokens } from '@/lib/auth/tokenStore'
import { DowntimePage } from '@/pages/admin/DowntimePage'
import { ReplacementPlanPage } from '@/pages/admin/ReplacementPlanPage'
import { PlannedMaintenancePage } from '@/pages/PlannedMaintenancePage'
import { ContractPage } from '@/pages/admin/ContractPage'
import { TicketPage } from '@/pages/TicketPage'

const ADMIN = {
  id: 1,
  full_name: 'Admin User',
  username: 'admin',
  email: null,
  role: 'admin',
  department: null,
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
  permissions: ['reports:view', 'exports:create', 'inventory:view_all'],
}
const CT = {
  id: 9,
  asset_id: 'PIMS-CT-2016-000001',
  name: 'CT scanner',
  category: 'CT Scanners',
  department: 'Radiology',
  location: null,
  status: 'in_use',
}

const DOWNTIME = {
  period_start: '2026-01-01',
  period_end: '2026-11-24',
  period_days: 328,
  critical_only: true,
  totals: { items: 1, items_with_downtime: 1, days_down: 40, down_now: 1, availability_percent: 87.8 },
  items: [
    {
      item: CT,
      days_down: 40,
      availability_percent: 87.8,
      repairs: 2,
      repair_cost: '150000.00',
      down_now: true,
      down_since: '2026-11-20',
      vendors: ['Siemens'],
    },
  ],
  vendors: [
    {
      vendor: 'Siemens',
      repairs: 2,
      calls: 2,
      response_days_average: 3.5,
      response_days_longest: 5,
      fix_days_average: 18,
      fix_days_longest: 30,
      awaiting_visit: 1,
    },
  ],
}

const PLAN = {
  budget_year: 2027,
  inflation_percent: 12,
  weights: { useful_life: 35, condition: 30, repair_cost: 15, repair_frequency: 10, critical: 10 },
  totals: { items: 1, critical_items: 1, estimated_cost: '250000000.00', without_estimate: 0 },
  rows: [
    {
      rank: 1,
      item: CT,
      critical: true,
      score: 61.2,
      reasons: ['past_useful_life', 'frequent_repairs'],
      age_years: 11.8,
      useful_life_years: 10,
      condition_rating: 5,
      purchase_cost: '80000000.00',
      repairs_3y: 4,
      repair_cost_3y: '900000.00',
      estimated_cost: '250000000.00',
      cost_basis: 'category_estimate',
      missing: [],
    },
  ],
}

const PM_DUE = {
  items: [
    {
      item: CT,
      task_id: 4,
      task_name: 'Preventive service',
      interval_months: 6,
      last_done_on: null,
      next_due_on: '2026-10-01',
      status: 'overdue',
      days_left: -54,
      never_done: true,
    },
  ],
  total: 1,
  limit: 200,
  offset: 0,
}
const row = { name: 'CT Scanners', done: 3, on_time: 2, late: 1, overdue_now: 1, compliance_percent: 50 }
const PM_COMPLIANCE = {
  period_start: '2025-11-25',
  period_end: '2026-11-24',
  grace_days: 7,
  totals: { ...row, name: 'All' },
  by_category: [row],
  by_department: [{ ...row, name: 'Radiology' }],
}

const CONTRACT = {
  id: 5,
  vendor: 'Siemens Healthineers',
  contract_type: 'cmc',
  reference: 'PO-114',
  start_date: '2026-01-01',
  end_date: '2026-12-31',
  cost: '4500000.00',
  response_days: 2,
  uptime_percent: '95.00',
  pm_included: true,
  notes: null,
  is_active: true,
  status: 'expiring',
  days_left: 37,
  item_count: 1,
  items: [CT],
  performance: {
    period_start: '2026-01-01',
    period_end: '2026-11-24',
    period_days: 328,
    response: {
      calls: 3,
      attended: 2,
      within_promise: 1,
      breaches: 2,
      response_days_average: 3,
      response_days_longest: 5,
    },
    uptime: [{ item: CT, days_down: 40, availability_percent: 87.8, meets_promise: false }],
    items_below_promise: 1,
  },
}

const TICKET = {
  id: 12,
  number: 'T-000012',
  status: 'open',
  item: CT,
  problem_type: 'not_working',
  note: 'No display',
  photo_id: null,
  repair_id: 40,
  reported_by: { id: 7, full_name: 'Staff User' },
  assignee: null,
  created_at: '2026-11-24T05:00:00Z',
  updated_at: '2026-11-24T05:00:00Z',
  closed_at: null,
  events: [
    {
      id: 1,
      kind: 'created',
      status: 'open',
      assignee: null,
      text: null,
      actor: { id: 7, full_name: 'Staff User' },
      created_at: '2026-11-24T05:00:00Z',
    },
  ],
  can_manage: true,
  can_work: true,
}

let requested: string[] = []

beforeEach(() => {
  setTokens('access-token', 'refresh-token')
  requested = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string) => {
      const url = new URL(input, 'http://pims.test')
      requested.push(url.pathname.replace('/api/v1', '') + url.search)
      const body = url.pathname.endsWith('/reports/downtime')
        ? DOWNTIME
        : url.pathname.endsWith('/reports/replacement-plan')
          ? PLAN
          : url.pathname.endsWith('/pm/due')
            ? PM_DUE
            : url.pathname.endsWith('/reports/pm-compliance')
              ? PM_COMPLIANCE
              : url.pathname.endsWith('/contracts/5')
                ? CONTRACT
                : url.pathname.endsWith('/tickets/12')
                  ? TICKET
                  : []
      return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } })
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  client.setQueryData(['auth', 'me'], ADMIN)
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/admin/downtime" element={<DowntimePage />} />
          <Route path="/admin/replacement-plan" element={<ReplacementPlanPage />} />
          <Route path="/maintenance/planned" element={<PlannedMaintenancePage />} />
          <Route path="/admin/contracts/:id" element={<ContractPage />} />
          <Route path="/tickets/:id" element={<TicketPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

test('the downtime page shows the worst machine and the vendor turnaround', async () => {
  renderAt('/admin/downtime')
  expect(await screen.findByRole('link', { name: 'CT scanner' })).toBeTruthy()
  expect(screen.getAllByText('40').length).toBeGreaterThan(0) // the tile and the row
  expect(screen.getByText(/Down since/)).toBeTruthy()
  expect(screen.getByText('3.5 / 5')).toBeTruthy() // vendor response
  expect(screen.getByText('18.0 / 30')).toBeTruthy() // vendor fix
  expect(screen.getByRole('button', { name: /Download PDF/ })).toBeTruthy()

  // Showing everything, not just critical equipment, goes to the API.
  await userEvent.click(screen.getByRole('checkbox', { name: /Critical equipment only/ }))
  await waitFor(() =>
    expect(requested.some((path) => path.startsWith('/reports/downtime?critical_only=false'))).toBe(
      true,
    ),
  )
})

test('the replacement plan lists the item, why, and the estimated total', async () => {
  renderAt('/admin/replacement-plan?budget_year=2027')
  expect(await screen.findByRole('link', { name: 'CT scanner' })).toBeTruthy()
  expect(requested).toContain('/reports/replacement-plan?budget_year=2027')
  expect(screen.getByText('Past useful life')).toBeTruthy()
  expect(screen.getByText('Frequent repairs')).toBeTruthy()
  expect(screen.getByText('Category estimate')).toBeTruthy()
  expect(screen.getAllByText(/250,000,000/).length).toBeGreaterThan(0)
  expect(screen.getByText(/Score out of 100/)).toBeTruthy()
})

test('planned maintenance lists what is overdue and, for administrators, compliance', async () => {
  renderAt('/maintenance/planned')
  expect(await screen.findByRole('link', { name: 'CT scanner' })).toBeTruthy()
  expect(screen.getByText(/Preventive service · 54 days overdue/)).toBeTruthy()
  expect(screen.getByText(/never recorded/)).toBeTruthy()
  expect(await screen.findByText('50.0%', { selector: 'div' })).toBeTruthy()
  await userEvent.click(screen.getByRole('button', { name: 'Overdue' }))
  await waitFor(() => expect(requested.some((path) => path.includes('status=overdue'))).toBe(true))
})

test('a contract shows whether the vendor kept its promises', async () => {
  renderAt('/admin/contracts/5')
  expect(await screen.findByRole('heading', { name: 'Siemens Healthineers' })).toBeTruthy()
  expect(screen.getByText('Ending soon')).toBeTruthy()
  expect(screen.getByText('Promise broken')).toBeTruthy()
  expect(screen.getByText('Broken')).toBeTruthy() // CT below 95% uptime
  expect(screen.getByText('87.8%')).toBeTruthy()
})

test('a ticket shows the problem, its history and what this user may do', async () => {
  renderAt('/tickets/12')
  expect(await screen.findByRole('heading', { name: /T-000012 · Not working/ })).toBeTruthy()
  expect(screen.getByText('Nobody yet')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Assign' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Resolve' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Cancel ticket' })).toBeTruthy()
  expect(screen.getByText('Reported')).toBeTruthy()
})
