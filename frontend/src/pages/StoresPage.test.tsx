// @vitest-environment jsdom
// Smoke tests for the Store catalogue: the real page against a fake API.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { setTokens } from '@/lib/auth/tokenStore'
import { StoresPage } from '@/pages/StoresPage'

const HVAC = { id: 7, name: 'HVAC Store', code: 'D-STR-02', is_active: true }
const base = {
  id: 1,
  email: null,
  department: HVAC,
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
}
const STAFF = { ...base, full_name: 'Staff User', username: 'staff1', role: 'staff',
                permissions: ['inventory:view', 'stores:view'] }  // prettier-ignore
const MANAGER = { ...base, full_name: 'Store Manager', username: 'mgr1', role: 'manager',
                  permissions: ['inventory:view', 'stores:view', 'stores:manage'] }  // prettier-ignore

const material = (id: number, name: string, extra: object = {}) => ({
  id,
  store_id: 3,
  store_name: 'HVAC Store',
  department_id: 7,
  department_name: 'Islamabad Hospital',
  name,
  code: null,
  material_type: 'Trading Goods',
  material_group: 'HVAC Items',
  unit: 'pcs',
  price_control: 'moving_average',
  notes: null,
  is_active: true,
  can_edit: false,
  ...extra,
})

interface Call {
  method: string
  path: string
  search: string
  body: unknown
}

function fakeApi(canEdit: boolean) {
  const calls: Call[] = []
  const routes: Record<string, unknown> = {
    'GET /store-materials/summary': [
      { store_id: 3, store_name: 'HVAC Store', department_id: 7,
        department_name: 'Islamabad Hospital', materials: 2, groups: { 'HVAC Items': 2 } },
    ],
    'GET /stores': [
      { id: 3, code: 'D-STR-05', name: 'HVAC Store', department_id: 7,
        department_name: 'Islamabad Hospital', is_active: true },
    ],
    'GET /store-materials': {
      items: [
        material(1, 'Neutralizer Liquid', { unit: 'Liter', can_edit: canEdit }),
        material(2, 'Sodium Chloride Stone Form', { unit: 'kg', can_edit: canEdit }),
      ],
      total: 2,
      limit: 50,
      offset: 0,
    },
    'POST /store-materials': material(3, 'Copper Pipe 1/2"', { can_edit: true }),
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init: RequestInit = {}) => {
      const url = new URL(input, 'http://pims.test')
      const path = url.pathname.replace('/api/v1', '')
      const method = init.method ?? 'GET'
      const body = typeof init.body === 'string' ? JSON.parse(init.body) : init.body
      calls.push({ method, path, search: url.search, body })
      const reply = routes[`${method} ${path}`]
      if (reply === undefined)
        return new Response(JSON.stringify({ detail: `no fake for ${method} ${path}` }), { status: 404 })
      return new Response(JSON.stringify(reply), {
        status: method === 'POST' ? 201 : 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }),
  )
  return calls
}

function renderPage(me: object) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  client.setQueryData(['auth', 'me'], me)
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/stores']}>
        <StoresPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  setTokens('access-token', 'refresh-token')
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

test('staff see their store’s materials and cannot change them', async () => {
  const calls = fakeApi(false)
  renderPage(STAFF)
  expect(await screen.findAllByText('Neutralizer Liquid')).not.toHaveLength(0)
  expect(screen.getAllByText('Sodium Chloride Stone Form').length).toBeGreaterThan(0)
  expect(screen.getAllByText('Moving average').length).toBeGreaterThan(0)
  expect(screen.queryByRole('button', { name: 'Add material' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Edit' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Retire' })).toBeNull()
  // One store only: the list is asked for that store.
  await waitFor(() =>
    expect(calls.some((c) => c.path === '/store-materials' && c.search.includes('store_id=3'))).toBe(true),
  )
})

test('a manager adds a material to their own store', async () => {
  const calls = fakeApi(true)
  renderPage(MANAGER)
  expect((await screen.findAllByRole('button', { name: 'Edit' })).length).toBeGreaterThan(0)
  await userEvent.click(screen.getByRole('button', { name: 'Add material' }))
  await userEvent.type(screen.getByLabelText('Name *'), 'Copper Pipe 1/2"')
  await userEvent.type(screen.getByLabelText('Unit'), 'ft')
  await userEvent.selectOptions(screen.getByLabelText('Price control'), 'standard')
  const dialog = screen.getByRole('dialog')
  await userEvent.click(
    [...dialog.querySelectorAll('button')].find((b) => b.textContent === 'Add material')!,
  )
  await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
  const sent = calls.find((c) => c.method === 'POST')!.body
  expect(sent).toMatchObject({
    store_id: 3,
    name: 'Copper Pipe 1/2"',
    unit: 'ft',
    price_control: 'standard',
    material_group: null,
  })
})
