// @vitest-environment jsdom
// Signed in with a default password in production: only the password change.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { RequireAuth } from '@/components/RequireAuth'
import { setTokens } from '@/lib/auth/tokenStore'
import { primeLanguage, resetLanguage } from '@/lib/i18n/language'

function fakeApi(mustChange: { current: boolean }) {
  const posted: { path: string; body: unknown }[] = []
  const json = (value: unknown) =>
    new Response(JSON.stringify(value), { headers: { 'Content-Type': 'application/json' } })
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init?: RequestInit) => {
      const path = new URL(input, 'http://pims.test').pathname.replace('/api/v1', '')
      if (path === '/auth/me')
        return json({
          id: 1,
          full_name: 'Amna',
          username: 'amna',
          email: null,
          role: 'staff',
          department: null,
          is_active: true,
          created_at: '2026-11-01T00:00:00Z',
          location_id: null,
          area_check_exempt: false,
          area_check_exempt_until: null,
          area_check_shift_ids: null,
          must_change_password: mustChange.current,
          permissions: ['inventory:view'],
        })
      if (path === '/auth/change-password') {
        posted.push({ path, body: JSON.parse(String(init?.body)) })
        mustChange.current = false
        return json({ access_token: 'new-access', refresh_token: 'new-refresh', token_type: 'bearer' })
      }
      return new Response(JSON.stringify({ detail: 'no fake' }), { status: 404 })
    }),
  )
  return posted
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

test('a user who must change the password sees only that, then the app', async () => {
  const mustChange = { current: true }
  const posted = fakeApi(mustChange)
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <RequireAuth>
          <p>The app</p>
        </RequireAuth>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  expect(await screen.findByRole('heading', { name: 'Choose a new password' })).toBeTruthy()
  expect(screen.queryByText('The app')).toBeNull()

  await userEvent.type(screen.getByLabelText('Current password'), '1234')
  await userEvent.type(screen.getByLabelText('New password'), 'a-real-passphrase')
  await userEvent.type(screen.getByLabelText('Confirm new password'), 'a-real-passphrase')
  await userEvent.click(screen.getByRole('button', { name: 'Change password' }))

  expect(await screen.findByText('The app')).toBeTruthy()
  expect(posted).toEqual([
    {
      path: '/auth/change-password',
      body: { current_password: '1234', new_password: 'a-real-passphrase' },
    },
  ])
})
