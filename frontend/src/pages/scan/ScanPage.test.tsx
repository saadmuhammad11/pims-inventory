// @vitest-environment jsdom
// The Scan screen against a fake API. jsdom has no camera, so the camera
// screen offers "Type asset ID" - the same path a damaged sticker takes.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { setTokens } from '@/lib/auth/tokenStore'
import { primeLanguage, resetLanguage } from '@/lib/i18n/language'
import { ScanPage } from '@/pages/scan/ScanPage'

const RADIOLOGY = { id: 1, name: 'Radiology', code: 'RAD', is_active: true }
const ICU = { id: 2, name: 'ICU', code: 'ICU', is_active: true }

function me(role: 'staff' | 'admin') {
  const permissions =
    role === 'admin'
      ? ['inventory:view', 'inventory:view_all', 'items:edit_any', 'items:create', 'verifications:manage']
      : ['inventory:view', 'items:create', 'repairs:log']
  return {
    id: 7,
    full_name: 'Amna',
    username: 'amna',
    email: null,
    role,
    department: RADIOLOGY,
    is_active: true,
    created_at: '2026-11-01T00:00:00Z',
    location_id: null,
    area_check_exempt: false,
    area_check_exempt_until: null,
    area_check_shift_ids: null,
    permissions,
  }
}

function card(overrides: object = {}) {
  return {
    id: 5,
    asset_id: 'PIMS-MED-2026-000123',
    name: 'Patient monitor',
    category: { id: 1, name: 'Medical Equipment', code: 'MED' },
    department: RADIOLOGY,
    location: { id: 3, department_id: 1, block: 'A', floor: '1', room: 'Ward 3', is_active: true },
    status: 'in_use',
    condition_rating: 8,
    primary_photo_id: null,
    is_deleted: false,
    access: 'full',
    can_open_detail: true,
    can_report_problem: true,
    can_confirm_here: true,
    pending_requests: [],
    ...overrides,
  }
}

interface Call {
  method: string
  path: string
  body: unknown
}

function fakeApi(role: 'staff' | 'admin', items: object[]) {
  const calls: Call[] = []
  const json = (value: unknown, status = 200) =>
    new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } })
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init?: RequestInit) => {
      const path = new URL(input, 'http://pims.test').pathname.replace('/api/v1', '')
      const method = init?.method ?? 'GET'
      const body = typeof init?.body === 'string' ? JSON.parse(init.body) : null
      calls.push({ method, path, body })
      if (path === '/auth/me') return json(me(role))
      if (path === '/scan') {
        const code = (body as { code: string }).code
        return json({ code, matched_by: items.length ? 'asset_id' : null, items })
      }
      if (path === '/scan/search') return json([])
      if (path === '/items/5/problems') return json({ id: 1 }, 201)
      if (path === '/items/5/sightings')
        return json({ id: 1, item_id: 5, matches_registered: true }, 201)
      return json({ detail: `no fake for ${path}` }, 404)
    }),
  )
  return calls
}

function renderScan() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/scan']}>
        <Routes>
          <Route path="/scan" element={<ScanPage />} />
          <Route path="/inventory/:id" element={<p>Full item page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

async function typeCode(code: string) {
  await userEvent.click(await screen.findByRole('button', { name: 'Type asset ID' }))
  await userEvent.type(screen.getByRole('textbox', { name: 'Asset ID' }), code)
  await userEvent.click(screen.getByRole('button', { name: 'Find' }))
}

beforeEach(() => {
  localStorage.clear()
  resetLanguage()
  primeLanguage('en')
  setTokens('access-token', 'refresh-token')
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('the camera opens at once, and a typed asset id is looked up like a scan', async () => {
  const calls = fakeApi('staff', [card()])
  renderScan()
  expect(await screen.findByRole('dialog', { name: 'Scan' })).toBeTruthy()
  await typeCode('pims-med-2026-000123')
  expect(await screen.findByRole('heading', { name: 'Patient monitor' })).toBeTruthy()
  expect(calls.filter((call) => call.path === '/scan')).toEqual([
    { method: 'POST', path: '/scan', body: { code: 'PIMS-MED-2026-000123' } },
  ])
  // Staff get the simple card, not the full page.
  expect(screen.getByText('Ward 3', { exact: false })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Report a problem' })).toBeTruthy()
  await userEvent.click(screen.getByRole('button', { name: 'This item is here' }))
  expect(await screen.findByText('Saved: the item is here.')).toBeTruthy()
})

test('reporting a problem sends the chosen kind and the note', async () => {
  const calls = fakeApi('staff', [card()])
  renderScan()
  await typeCode('PIMS-MED-2026-000123')
  await userEvent.click(await screen.findByRole('button', { name: 'Report a problem' }))
  const send = screen.getByRole('button', { name: 'Send report' }) as HTMLButtonElement
  expect(send.disabled).toBe(true) // nothing chosen yet
  await userEvent.click(screen.getByRole('radio', { name: 'Not working' }))
  await userEvent.type(screen.getByRole('textbox'), 'No display')
  await userEvent.click(send)
  expect(await screen.findByText('Problem reported. Your manager has been told.')).toBeTruthy()
  expect(calls.find((call) => call.path === '/items/5/problems')?.body).toEqual({
    problem_type: 'not_working',
    note: 'No display',
  })
})

test("another department's item is shown read-only, with a note and no buttons", async () => {
  fakeApi('staff', [
    card({
      department: ICU,
      access: 'read_only',
      can_open_detail: false,
      can_report_problem: false,
      can_confirm_here: false,
    }),
  ])
  renderScan()
  await typeCode('PIMS-MED-2026-000123')
  // The department's name is isolated in a <bdi>, so read the note whole.
  expect((await screen.findByRole('note')).textContent).toBe(
    'This item belongs to another department (ICU). You can only look at it.',
  )
  expect(screen.queryByRole('button', { name: 'Report a problem' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'This item is here' })).toBeNull()
  expect(screen.queryByRole('link', { name: 'Open full details' })).toBeNull()
})

test('a code nobody knows: "Item not found", and staff are not offered to register it', async () => {
  fakeApi('staff', [])
  renderScan()
  await typeCode('5901234123457')
  expect(await screen.findByRole('heading', { name: 'Item not found' })).toBeTruthy()
  expect(screen.getByText('5901234123457')).toBeTruthy()
  expect(screen.queryByRole('link', { name: 'Register new item' })).toBeNull()
  expect(screen.getByRole('button', { name: 'Type asset ID' })).toBeTruthy()
})

test('administrators go to the full item page; they may register an unknown code', async () => {
  fakeApi('admin', [card()])
  const first = renderScan()
  await typeCode('PIMS-MED-2026-000123')
  expect(await screen.findByText('Full item page')).toBeTruthy()
  first.unmount()

  fakeApi('admin', [])
  renderScan()
  await typeCode('NOT-A-STICKER')
  await waitFor(() =>
    expect(screen.getByRole('link', { name: 'Register new item' }).getAttribute('href')).toBe(
      '/inventory/new',
    ),
  )
})
