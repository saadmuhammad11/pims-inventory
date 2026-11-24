// @vitest-environment jsdom
// The language switch is in the top bar for every role, and the menu follows it.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { Sidebar } from '@/components/Sidebar'
import { TopBar } from '@/components/TopBar'
import { setTokens } from '@/lib/auth/tokenStore'
import { resetLanguage } from '@/lib/i18n/language'

const person = (role: string, permissions: string[]) => ({
  id: 1,
  full_name: 'Some One',
  username: 'someone',
  email: null,
  role,
  department: null,
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
  permissions,
})
const STAFF = person('staff', ['inventory:view', 'items:create', 'area_checks:submit'])
const ADMIN = person('admin', [
  'inventory:view',
  'inventory:view_all',
  'area_checks:review',
  'users:manage',
])

function renderShell(me: object) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  client.setQueryData(['auth', 'me'], me)
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <TopBar onMenuClick={() => undefined} />
        <Sidebar open onClose={() => undefined} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  localStorage.clear()
  resetLanguage()
  setTokens('access-token', 'refresh-token')
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(JSON.stringify({ detail: 'no fake' }), { status: 404 })),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('staff start in Urdu and can switch to English', async () => {
  renderShell(STAFF)
  expect(screen.getByRole('button', { name: 'اردو' }).getAttribute('aria-pressed')).toBe('true')
  expect(screen.getByRole('link', { name: 'تصویر بھیجیں' })).toBeTruthy()
  await userEvent.click(screen.getByRole('button', { name: 'English' }))
  expect(screen.getByRole('link', { name: 'Submit check' })).toBeTruthy()
})

test('an administrator has the switch too, starting in English', async () => {
  renderShell(ADMIN)
  expect(screen.getByRole('button', { name: 'English' }).getAttribute('aria-pressed')).toBe('true')
  expect(screen.getByRole('link', { name: 'Review queue' })).toBeTruthy()
  await userEvent.click(screen.getByRole('button', { name: 'اردو' }))
  expect(screen.getByRole('link', { name: 'تصویروں کی جانچ' })).toBeTruthy()
  expect(screen.getByRole('link', { name: 'یوزر' })).toBeTruthy()
})
