// @vitest-environment jsdom
// Editing, locking and deleting an item from its page: the real pages, driven
// the way a person drives them, against a fake API. They prove who is offered
// what, and that the requests are the ones the API expects.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { setTokens } from '@/lib/auth/tokenStore'
import { EditItemPage } from '@/pages/items/EditItemPage'
import { ItemDetailPage } from '@/pages/items/ItemDetailPage'

const RADIOLOGY = { id: 3, name: 'Radiology', code: 'RAD', is_active: true }
const person = (id: number, role: string, permissions: string[]) => ({
  id,
  full_name: role === 'admin' ? 'Admin User' : 'Staff User',
  username: role,
  email: null,
  role,
  department: role === 'admin' ? null : RADIOLOGY,
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
  permissions,
})
const STAFF = person(7, 'staff', [
  'inventory:view',
  'items:create',
  'items:edit_own',
  'photos:upload',
])
const ADMIN = person(1, 'admin', [
  'inventory:view',
  'inventory:view_all',
  'items:edit_any',
  'items:lock',
  'items:delete',
])

const MEDICAL = {
  id: 2,
  name: 'Medical Equipment',
  code: 'MED',
  description: null,
  is_active: true,
  item_count: 1,
  code_locked: true,
  fields: [
    {
      id: 1,
      key: 'channels',
      label: 'Channels',
      field_type: 'number',
      options: null,
      is_required: false,
      ai_extractable: true,
      help_text: null,
      display_order: 1,
      is_active: true,
    },
  ],
}

const ITEM = {
  id: 9,
  asset_id: 'PIMS-MED-2026-000009',
  name: 'Patient monitor',
  category: { id: 2, name: 'Medical Equipment', code: 'MED' },
  department: RADIOLOGY,
  location: null,
  status: 'in_use',
  condition_rating: 8,
  manufacturer: 'Philips',
  model: 'MX450',
  serial_number: 'DE123',
  warranty_expiry: null,
  primary_photo_id: null,
  is_locked: false,
  is_imported: false,
  is_replacement_candidate: false,
  created_at: '2026-11-01T05:00:00Z',
  description: null,
  manufacture_date: '2023-04-01',
  purchase_date: '2023-09-12',
  purchase_cost: '1250000.00',
  supplier: null,
  po_invoice_number: null,
  funding_source: null,
  custodian_user: null,
  custodian_name: null,
  // "old_tag" belongs to a field an administrator has since retired.
  custom_fields: { channels: 5, old_tag: 'B-17' },
  ai_filled_fields: {},
  notes: null,
  created_by: { id: 7, full_name: 'Staff User' },
  updated_at: '2026-11-01T05:00:00Z',
  locked_at: null,
  deleted_at: null,
  photos: [],
  repair_count: 0,
  open_repair_count: 0,
  total_repair_cost: '0',
  recent_repair_count: 0,
  pending_requests: [],
  can_edit: true,
}

interface Call {
  method: string
  path: string
  body: unknown
}
type Reply = { status?: number; json?: unknown }

function fakeApi(item: object, overrides: Record<string, Reply | ((call: Call) => Reply)> = {}) {
  const calls: Call[] = []
  const routes: Record<string, Reply | ((call: Call) => Reply)> = {
    'GET /items/9': { json: item },
    'GET /categories': { json: [MEDICAL] },
    'GET /items/duplicate-check': { json: [item] }, // itself: must not be reported
    'GET /lists/item_name': { json: [] },
    'GET /lists/manufacturer': { json: [] },
    'GET /lists/supplier': { json: [] },
    'GET /lists/funding_source': { json: [] },
    'PATCH /items/9': (call) => ({
      json: { ...item, ...(call.body as object), duplicate_warnings: [] },
    }),
    'DELETE /items/9': { status: 204 },
    'POST /items/9/lock': { json: { ...item, is_locked: true, locked_at: '2026-11-23T05:00:00Z' } },
    'POST /items/9/unlock': { json: { ...item, is_locked: false, locked_at: null } },
    ...overrides,
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init: RequestInit = {}) => {
      const path = new URL(input, 'http://pims.test').pathname.replace('/api/v1', '')
      const method = init.method ?? 'GET'
      const body = typeof init.body === 'string' ? JSON.parse(init.body) : init.body
      const call = { method, path, body }
      calls.push(call)
      const route = routes[`${method} ${path}`]
      if (!route) {
        // Timelines, the QR image and the like: not what these tests are about.
        return new Response(JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }), {
          headers: { 'Content-Type': 'application/json' },
        })
      }
      const reply = typeof route === 'function' ? route(call) : route
      if (reply.status === 204) return new Response(null, { status: 204 })
      return new Response(JSON.stringify(reply.json), {
        status: reply.status ?? 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }),
  )
  return { calls, sent: (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key) }
}

function renderAt(path: string, me: object) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  client.setQueryData(['auth', 'me'], me)
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/inventory" element={<p>The inventory list</p>} />
          <Route path="/inventory/:id" element={<ItemDetailPage />} />
          <Route path="/inventory/:id/edit" element={<EditItemPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  setTokens('access-token', 'refresh-token')
  URL.createObjectURL = vi.fn(() => 'blob:fake')
  URL.revokeObjectURL = vi.fn()
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

test('staff edit their own item: only what changed is sent, and the page says it was saved', async () => {
  const api = fakeApi(ITEM)
  renderAt('/inventory/9', STAFF)

  await userEvent.click(await screen.findByRole('link', { name: 'Edit' }))
  // Lock and delete are the administration's.
  expect(screen.queryByRole('button', { name: 'Lock' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Delete' })).toBeNull()

  const model = (await screen.findByLabelText('Model')) as HTMLInputElement
  expect(model.value).toBe('MX450')
  // Nothing to save yet; the item itself is not reported as its own duplicate.
  expect((screen.getByRole('button', { name: 'Save changes' }) as HTMLButtonElement).disabled).toBe(
    true,
  )
  expect(screen.queryByText(/already registered/)).toBeNull()
  // Status, department and location are not on this form.
  expect(screen.queryByLabelText(/^Department/)).toBeNull()
  expect(screen.queryByLabelText(/^Status/)).toBeNull()

  await userEvent.clear(model)
  await userEvent.type(model, 'MX500')
  fireEvent.change(screen.getByLabelText('Channels'), { target: { value: '12' } })
  await userEvent.click(screen.getByRole('button', { name: 'Save changes' }))

  await waitFor(() => expect(api.sent('PATCH /items/9')).toHaveLength(1))
  expect(api.sent('PATCH /items/9')[0].body).toEqual({
    model: 'MX500',
    // The retired field's value goes back with the rest, or it would be lost.
    custom_fields: { channels: 12, old_tag: 'B-17' },
  })
  expect(await screen.findByText('Changes saved.')).toBeTruthy()
  expect(screen.getByRole('heading', { name: 'Patient monitor' })).toBeTruthy()
})

test('a compulsory detail cannot be emptied, and the API is not asked', async () => {
  const api = fakeApi(ITEM)
  renderAt('/inventory/9/edit', STAFF)

  await userEvent.clear(await screen.findByLabelText('Make (manufacturer) *'))
  await userEvent.click(screen.getByRole('button', { name: 'Save changes' }))

  expect((await screen.findByRole('alert')).textContent).toContain(
    'Make (manufacturer) is required.',
  )
  expect(api.sent('PATCH /items/9')).toHaveLength(0)
})

test('what the API refuses is shown on the form', async () => {
  fakeApi(ITEM, {
    'PATCH /items/9': {
      status: 422,
      json: { detail: [{ loc: ['body', 'serial_number'], msg: 'Too long', type: 'value_error' }] },
    },
  })
  renderAt('/inventory/9/edit', STAFF)
  await userEvent.type(await screen.findByLabelText('Serial number'), 'X')
  await userEvent.click(screen.getByRole('button', { name: 'Save changes' }))
  expect((await screen.findByRole('alert')).textContent).toContain('serial number: Too long')
})

test('staff are told why a locked record cannot be edited', async () => {
  const locked = { ...ITEM, is_locked: true, locked_at: '2026-11-20T05:00:00Z', can_edit: false }
  fakeApi(locked)
  renderAt('/inventory/9', STAFF)

  expect(
    await screen.findByText('Locked by an administrator: you can no longer edit this record.'),
  ).toBeTruthy()
  expect(screen.queryByRole('link', { name: 'Edit' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Unlock' })).toBeNull()

  // Opening the edit address directly does not get round it.
  cleanup()
  renderAt('/inventory/9/edit', STAFF)
  expect(
    await screen.findByText('This record is locked by an administrator and cannot be edited.'),
  ).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Save changes' })).toBeNull()
})

test('an administrator locks, unlocks and deletes', async () => {
  const api = fakeApi(ITEM)
  renderAt('/inventory/9', ADMIN)

  await userEvent.click(await screen.findByRole('button', { name: 'Lock' }))
  await userEvent.click(await screen.findByRole('button', { name: 'Unlock' }))
  await screen.findByRole('button', { name: 'Lock' })
  expect(api.sent('POST /items/9/lock')).toHaveLength(1)
  expect(api.sent('POST /items/9/unlock')).toHaveLength(1)

  // Delete asks first, and says the record is kept.
  await userEvent.click(screen.getByRole('button', { name: 'Delete' }))
  const dialog = await screen.findByRole('dialog', { name: 'Delete this item?' })
  expect(dialog.textContent).toContain('Nothing is destroyed')
  expect(api.sent('DELETE /items/9')).toHaveLength(0)
  await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(screen.queryByRole('dialog')).toBeNull()

  await userEvent.click(screen.getByRole('button', { name: 'Delete' }))
  await userEvent.click(await screen.findByRole('button', { name: 'Delete item' }))
  expect(await screen.findByText('The inventory list')).toBeTruthy()
  expect(api.sent('DELETE /items/9')).toHaveLength(1)
})

test('a deleted or disposed record offers nothing to change', async () => {
  fakeApi({ ...ITEM, deleted_at: '2026-11-22T05:00:00Z', can_edit: false })
  renderAt('/inventory/9', ADMIN)
  expect(await screen.findByText(/This record has been deleted/)).toBeTruthy()
  for (const name of ['Lock', 'Unlock', 'Delete']) {
    expect(screen.queryByRole('button', { name })).toBeNull()
  }
  expect(screen.queryByRole('link', { name: 'Edit' })).toBeNull()

  cleanup()
  fakeApi({ ...ITEM, status: 'disposed', can_edit: false })
  renderAt('/inventory/9', ADMIN)
  expect(await screen.findByText(/has been disposed/)).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Delete' })).toBeNull()
})
