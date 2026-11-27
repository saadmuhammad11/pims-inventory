// @vitest-environment jsdom
// Smoke tests for the Add Item flow: the real page, driven the way a user
// drives it, against a fake API. They prove the steps hang together and the
// request the page sends is the one the API expects.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { setTokens } from '@/lib/auth/tokenStore'
import { AddItemPage, SHOW_PHOTO_STEP } from '@/pages/items/AddItemPage'

const RADIOLOGY = { id: 3, name: 'Radiology', code: 'RAD', is_active: true }
const ME = {
  id: 1,
  full_name: 'Staff User',
  username: 'staff1',
  email: null,
  role: 'staff',
  department: RADIOLOGY,
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
  permissions: ['inventory:view', 'items:create', 'photos:upload'],
}
const field = (id: number, key: string, label: string, extra: object = {}) => ({
  id,
  key,
  label,
  field_type: 'text',
  options: null,
  is_required: false,
  ai_extractable: true,
  help_text: null,
  display_order: id,
  is_active: true,
  ...extra,
})
const MEDICAL = {
  id: 2,
  name: 'Medical Equipment',
  code: 'MED',
  description: 'Diagnostic and life-support equipment',
  is_active: true,
  item_count: 0,
  code_locked: false,
  fields: [
    field(1, 'criticality', 'Criticality', { field_type: 'select', options: ['high', 'low'] }),
    field(2, 'channels', 'Channels', { field_type: 'number', help_text: 'How many leads' }),
  ],
}
const SAVED = {
  id: 9,
  asset_id: 'PIMS-MED-2026-000009',
  name: 'Patient monitor',
  category: { id: 2, name: 'Medical Equipment', code: 'MED' },
  department: RADIOLOGY,
  duplicate_warnings: [],
}

interface Call {
  method: string
  path: string
  body: unknown
  headers: Headers
}
type Reply = { status?: number; json?: unknown; blob?: Blob }

/** A fake API: answers by "METHOD /path", records every call. */
function fakeApi(overrides: Record<string, Reply | ((call: Call) => Reply)> = {}) {
  const calls: Call[] = []
  const routes: Record<string, Reply | ((call: Call) => Reply)> = {
    'GET /auth/me': { json: ME },
    'GET /categories': { json: [MEDICAL] },
    'GET /departments': { json: [RADIOLOGY] },
    'GET /locations': {
      json: [{ id: 5, department_id: 3, block: 'Block A', floor: '1', room: 'X-Ray 1', area_type: null, is_active: true }],
    },
    'GET /lists/item_name': { json: [] },
    'GET /lists/manufacturer': { json: [] },
    'GET /lists/supplier': { json: [] },
    'GET /lists/funding_source': { json: [] },
    'GET /items/duplicate-check': { json: [] },
    'POST /photos': { status: 201, json: [{ id: 41, item_id: null, kind: 'product', is_primary: false }] },
    'GET /photos/41/thumbnail': { blob: new Blob(['x'], { type: 'image/jpeg' }) },
    'POST /ai/extractions': {
      status: 202,
      json: { id: 17, status: 'unavailable', stage: null, category_id: 2, fields: {}, suggested_category: null,
              message: 'AI auto-fill is not set up.', low_confidence_threshold: 0.7, timeout_seconds: 60 },
    },
    'POST /items': { status: 201, json: SAVED },
    'GET /items/9/qr': { blob: new Blob(['x'], { type: 'image/png' }) },
    ...overrides,
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init: RequestInit = {}) => {
      const url = new URL(input, 'http://pims.test')
      const path = url.pathname.replace('/api/v1', '')
      const method = init.method ?? 'GET'
      const body = typeof init.body === 'string' ? JSON.parse(init.body) : init.body
      const call = { method, path, body, headers: new Headers(init.headers) }
      calls.push(call)
      const route = routes[`${method} ${path}`]
      if (!route) return new Response(JSON.stringify({ detail: `no fake for ${method} ${path}` }), { status: 404 })
      const reply = typeof route === 'function' ? route(call) : route
      if (reply.blob) return new Response(reply.blob, { status: 200 })
      return new Response(JSON.stringify(reply.json), {
        status: reply.status ?? 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }),
  )
  return { calls, sent: (key: string) => calls.filter((c) => `${c.method} ${c.path}` === key) }
}

/** The expert of Medical Equipment (category 2): only experts rate condition. */
const EXPERT = { ...ME, expert_category_ids: [2], permissions: [...ME.permissions, 'conditions:rate'] }

function renderPage(me: object = ME) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  // In the app the route guard only shows the page once the user is loaded.
  client.setQueryData(['auth', 'me'], me)
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/inventory/new']}>
        <AddItemPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const next = () => userEvent.click(screen.getByRole('button', { name: /^(Next|Skip photos)$/ }))

/** The details every item must have beyond its name (make and location), and some optional ones. */
async function fillRequiredDetails({ make = true } = {}) {
  if (make) await userEvent.type(screen.getByLabelText('Make (manufacturer) *'), 'Philips')
  await userEvent.selectOptions(await screen.findByLabelText('Location *'), '5')
  const model = screen.getByLabelText(/^Model/) as HTMLInputElement
  if (!model.value) await userEvent.type(model, 'MX450')
  fireEvent.change(screen.getByLabelText(/^Date of manufacture/), { target: { value: '2023-04-01' } })
  fireEvent.change(screen.getByLabelText('Purchase date'), { target: { value: '2023-09-12' } })
  await userEvent.type(screen.getByLabelText('Purchase price (PKR)'), '1250000')
}

// The photo step is switched off (SHOW_PHOTO_STEP): Category -> Details ->
// Review, plus Condition before Review for an expert of the category (only
// experts rate condition). With it on there is a Photos step after Category.
const at = (name: 'details' | 'condition' | 'review', rater = false) => {
  const order = ['category', ...(SHOW_PHOTO_STEP ? ['photos'] : []), 'details',
    ...(rater ? ['condition'] : []), 'review']  // prettier-ignore
  return new RegExp(`Step ${order.indexOf(name) + 1} of ${order.length}`)
}

/** Category -> (photos) -> the details step. */
async function reachDetails({ withPhoto = false, me = ME as object } = {}) {
  const view = renderPage(me)
  await userEvent.click(await screen.findByRole('button', { name: /Medical Equipment/ }))
  if (SHOW_PHOTO_STEP) {
    await screen.findByText(/Step 2 of/)
    if (withPhoto) {
      const gallery = view.container.querySelectorAll<HTMLInputElement>('input[type=file]')[1]
      await userEvent.upload(gallery, new File(['jpeg bytes'], 'monitor.jpg', { type: 'image/jpeg' }))
      await screen.findByRole('button', { name: 'Remove photo' })
    }
    await next()
  }
  await screen.findByText(at('details', me === EXPERT))
  return view
}

beforeEach(() => {
  setTokens('access-token', 'refresh-token')
  window.scrollTo = vi.fn()
  URL.createObjectURL = vi.fn(() => 'blob:fake')
  URL.revokeObjectURL = vi.fn()
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

test('a user can register an item from category to saved asset id', async () => {
  const api = fakeApi()
  await reachDetails({ withPhoto: true })

  if (SHOW_PHOTO_STEP) {
    // The photo went up as multipart before the item exists.
    const upload = api.sent('POST /photos')[0]
    expect(upload.body).toBeInstanceOf(FormData)
    expect((upload.body as FormData).get('kind')).toBe('product')
    expect(upload.headers.get('Authorization')).toBe('Bearer access-token')

    // AI is not set up: the form says so and stays usable.
    expect(await screen.findByText(/AI auto-fill is not set up/)).toBeTruthy()
  } else {
    // No photo step: nothing uploaded, no photo inputs on the form.
    expect(api.sent('POST /photos')).toHaveLength(0)
    expect(document.querySelectorAll('input[type=file]')).toHaveLength(0)
  }

  await userEvent.type(screen.getByLabelText('Item name *'), '  Patient monitor ')
  await fillRequiredDetails()
  await userEvent.type(screen.getByLabelText('Serial number'), 'PM-77')
  // The category's own fields are part of the form, with their help text.
  await userEvent.selectOptions(screen.getByLabelText('Criticality'), 'high')
  await userEvent.type(screen.getByLabelText('Channels'), '12')
  expect(screen.getByText('How many leads')).toBeTruthy()
  expect((screen.getByLabelText('Department *') as HTMLSelectElement).value).toBe('3') // the user's own

  // Staff do not rate condition: straight on to Review, which says who will.
  await next()
  await screen.findByText(at('review'))
  expect(screen.queryByRole('radio', { name: '8' })).toBeNull()
  expect(screen.getByText('Rated by an expert of this category after saving')).toBeTruthy()
  expect(screen.getAllByText('Patient monitor').length).toBeGreaterThan(0)
  expect(screen.getByText('PM-77')).toBeTruthy()

  await userEvent.click(screen.getByRole('button', { name: 'Save item' }))
  expect(await screen.findByText('Item saved')).toBeTruthy()
  expect(screen.getByText('PIMS-MED-2026-000009')).toBeTruthy()

  const [request] = api.sent('POST /items')
  expect(request.body).toMatchObject({
    category_id: 2,
    department_id: 3,
    location_id: 5,
    name: 'Patient monitor', // trimmed
    manufacturer: 'Philips',
    model: 'MX450',
    manufacture_date: '2023-04-01',
    purchase_date: '2023-09-12',
    purchase_cost: '1250000',
    serial_number: 'PM-77',
    condition_rating: null,
    status: 'in_use',
    photo_ids: SHOW_PHOTO_STEP ? [41] : [],
    custom_fields: { criticality: 'high', channels: 12 }, // a number, not "12"
  })
  expect(request.headers.get('Idempotency-Key')).toMatch(/^[0-9a-f]{32}$/)
  expect(api.sent('POST /items')).toHaveLength(1)
})

test('required details are asked for before moving on', async () => {
  const api = fakeApi()
  await reachDetails()

  await next()
  expect(await screen.findByText('Item name is required.')).toBeTruthy()
  expect(screen.getByText(at('details'))).toBeTruthy() // still here

  await userEvent.type(screen.getByLabelText('Item name *'), 'Wheelchair')
  await next()
  // The make and the location are compulsory too (the hospital's list); the model,
  // dates and price are not.
  for (const message of ['Make (manufacturer) is required.', 'Location is required.']) {
    expect(await screen.findByText(message)).toBeTruthy()
  }
  expect(screen.queryByText('Model is required.')).toBeNull()
  expect(screen.queryByText('Purchase price is required.')).toBeNull()
  expect(screen.getByText(at('details'))).toBeTruthy()

  await fillRequiredDetails()
  await next()
  await screen.findByText(at('review'))
  expect(api.sent('POST /items')).toHaveLength(0)
})

test('an expert of the category rates the condition while registering', async () => {
  const api = fakeApi()
  await reachDetails({ me: EXPERT })
  await userEvent.type(screen.getByLabelText('Item name *'), 'Patient monitor')
  await fillRequiredDetails()
  await next()
  await screen.findByText(at('condition', true))
  await next()
  expect(await screen.findByText('Choose a condition rating to continue.')).toBeTruthy()
  await userEvent.click(screen.getByRole('radio', { name: '8' }))
  await next()
  await screen.findByText(at('review', true))
  await userEvent.click(screen.getByRole('button', { name: 'Save item' }))
  await screen.findByText('Item saved')
  expect(api.sent('POST /items')[0].body).toMatchObject({ condition_rating: 8 })
})

// AI reads the photos taken in the photo step: nothing to read while it is off.
test.skipIf(!SHOW_PHOTO_STEP)('AI suggestions fill empty fields, are marked, and never overwrite what was typed', async () => {
  const api = fakeApi({
    'POST /ai/extractions': {
      status: 202,
      json: {
        id: 17, status: 'completed', stage: null, category_id: 2, suggested_category: null, message: null,
        low_confidence_threshold: 0.7, timeout_seconds: 60,
        fields: {
          manufacturer: { value: 'Philips', confidence: 0.96 },
          serial_number: { value: 'DE1234S678', confidence: 0.41 },
          'custom.channels': { value: 5, confidence: 0.9 },
        },
      },
    },
  })
  await reachDetails({ withPhoto: true })

  await waitFor(() =>
    expect((screen.getByLabelText(/^Make/) as HTMLInputElement).value).toBe('Philips'),
  )
  expect(api.sent('POST /ai/extractions')[0].body).toEqual({ category_id: 2, photo_ids: [41] })
  expect((screen.getByLabelText(/^Serial number/) as HTMLInputElement).value).toBe('DE1234S678')
  expect((screen.getByLabelText(/^Channels/) as HTMLInputElement).value).toBe('5')
  // Each AI value carries a badge; the unsure one asks to be checked.
  expect(screen.getAllByTitle(/Filled in by AI \(\d+% confident\)/).length).toBe(2)
  expect(screen.getByTitle(/it is not sure \(41%\)/)).toBeTruthy()

  // The user corrects the serial number: it is theirs now.
  const serial = screen.getByLabelText(/^Serial number/)
  await userEvent.clear(serial)
  await userEvent.type(serial, 'DE12345678')
  expect(screen.queryByTitle(/it is not sure/)).toBeNull()

  await userEvent.type(screen.getByLabelText('Item name *'), 'Patient monitor')
  await fillRequiredDetails({ make: false }) // AI already filled in the make
  await next()
  await userEvent.click(await screen.findByRole('button', { name: 'Save item' }))
  await screen.findByText('Item saved')

  // The run is named so the server can record what AI suggested vs. what was saved.
  expect(api.sent('POST /items')[0].body).toMatchObject({
    ai_extraction_id: 17,
    manufacturer: 'Philips',
    serial_number: 'DE12345678',
    custom_fields: { channels: 5 },
  })
})

test('a rejected save shows the reasons, and saving again reuses the same key', async () => {
  let attempts = 0
  const api = fakeApi({
    'POST /items': () =>
      ++attempts === 1
        ? { status: 422, json: { detail: [{ loc: ['body', 'custom_fields', 'channels'], msg: 'Must be a number', type: 'value_error' }] } }
        : { status: 201, json: SAVED },
  })
  await reachDetails()
  await userEvent.type(screen.getByLabelText('Item name *'), 'Patient monitor')
  await fillRequiredDetails()
  await next()
  await userEvent.click(await screen.findByRole('button', { name: 'Save item' }))

  expect(await screen.findByText('channels: Must be a number')).toBeTruthy()
  expect(screen.queryByText('Item saved')).toBeNull()

  // Same form, saved again (as after a dropped connection): same key.
  await userEvent.click(screen.getByRole('button', { name: 'Save item' }))
  await screen.findByText('Item saved')
  const keys = api.sent('POST /items').map((call) => call.headers.get('Idempotency-Key'))
  expect(keys).toHaveLength(2)
  expect(keys[0]).toBe(keys[1])
})

test.skipIf(SHOW_PHOTO_STEP)('with the photo step off, choosing a category goes straight to the details', async () => {
  fakeApi()
  renderPage()
  expect(await screen.findByText(/Step 1 of /)).toBeTruthy()
  expect(screen.queryByText('Not sure? Take photos first')).toBeNull()
  await userEvent.click(await screen.findByRole('button', { name: /Medical Equipment/ }))
  expect(await screen.findByText(at('details'))).toBeTruthy()
  expect(screen.queryByText('Photos')).toBeNull()
})
