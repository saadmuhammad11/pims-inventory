// @vitest-environment jsdom
// The Condition ratings page against a fake API: an expert rates a new item of
// another department (read-only - no link to it), and finds earlier items to
// rate under All items.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { setTokens } from '@/lib/auth/tokenStore'
import { ConditionRatingsPage } from '@/pages/ConditionRatingsPage'

const EXPERT = {
  id: 4,
  full_name: 'Bio Engineer',
  username: 'bme',
  email: null,
  role: 'staff',
  department: null,
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
  permissions: ['inventory:view', 'conditions:rate'],
  expert_category_ids: [3],
}

const VENTILATOR = {
  id: 9,
  asset_id: 'PIMS-MED-2026-000001',
  name: 'Ventilator',
  category: 'Medical Equipment',
  department: 'ICU',
  location: null,
  status: 'in_use',
}

const REQUEST = {
  id: 21,
  status: 'pending',
  item: VENTILATOR,
  category_id: 3,
  requested_by: { id: 2, full_name: 'Ward Nurse' },
  requested_at: '2026-11-27T08:00:00Z',
  previous_rating: null,
  rating: null,
  note: null,
  rated_by: null,
  rated_at: null,
  can_rate: true,
  can_open_item: false,
}

const OLD_MONITOR = {
  item: { ...VENTILATOR, id: 10, name: 'Old monitor', asset_id: 'PIMS-MED-2019-000004' },
  condition_rating: 6,
  rated_by: { id: 1, full_name: 'Admin User' },
  rated_at: '2026-01-10T08:00:00Z',
  pending: false,
  can_open_item: false,
}

let posted: { path: string; body: unknown }[] = []
let requested: string[] = []

beforeEach(() => {
  setTokens('access-token', 'refresh-token')
  posted = []
  requested = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init?: RequestInit) => {
      const url = new URL(input, 'http://pims.test')
      const path = url.pathname.replace('/api/v1', '')
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), {
          status,
          headers: { 'Content-Type': 'application/json' },
        })
      if (init?.method === 'POST') {
        posted.push({ path, body: JSON.parse(String(init.body)) })
        return json({ ...REQUEST, status: 'rated', rating: 7, can_rate: false }, 201)
      }
      requested.push(path + url.search)
      if (path === '/condition-ratings/items') {
        return json({ items: [OLD_MONITOR], total: 1, limit: 100, offset: 0 })
      }
      if (path === '/categories') return json([])
      return json({ items: [REQUEST], total: 1, limit: 100, offset: 0 })
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  client.setQueryData(['auth', 'me'], EXPERT)
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/condition-ratings']}>
        <Routes>
          <Route path="/condition-ratings" element={<ConditionRatingsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

test('an expert rates a new item of another department without opening it', async () => {
  renderPage()
  expect(await screen.findByText('Ventilator')).toBeTruthy()
  expect(screen.queryByRole('link', { name: 'Ventilator' })).toBeNull() // read-only
  expect(screen.getByText(/Registered by Ward Nurse/)).toBeTruthy()

  await userEvent.click(screen.getByRole('button', { name: 'Rate' }))
  const save = screen.getByRole('button', { name: 'Save rating' }) as HTMLButtonElement
  expect(save.disabled).toBe(true) // no rating chosen yet
  await userEvent.click(screen.getByRole('radio', { name: '7' }))
  await userEvent.type(screen.getByLabelText('Note'), 'Works, worn casing')
  await userEvent.click(save)
  await waitFor(() =>
    expect(posted).toEqual([
      {
        path: '/items/9/condition-rating',
        body: { condition_rating: 7, note: 'Works, worn casing' },
      },
    ]),
  )
})

test('earlier items can be found and rated again', async () => {
  renderPage()
  await userEvent.click(await screen.findByRole('button', { name: 'All items' }))
  expect(await screen.findByText('Old monitor')).toBeTruthy()
  expect(screen.getByText(/Rated by Admin User/)).toBeTruthy()
  await userEvent.click(screen.getByRole('checkbox', { name: 'Only items never rated' }))
  await waitFor(() =>
    expect(requested.some((path) => path.includes('/condition-ratings/items?') && path.includes('unrated=true'))).toBe(true),
  )
  await userEvent.click(screen.getByRole('button', { name: 'Rate again' }))
  expect(screen.getByText('Rated now: 6/10', { exact: false })).toBeTruthy()
})
