// @vitest-environment jsdom
// The sign-in prompt for notifications, driven like a user against a fake API
// and a fake browser push stack. The point it proves: the browser's permission
// prompt is never opened by the app on its own - only after the user has read
// the explanation and tapped "Turn on notifications".
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { NotificationPrompt } from '@/components/NotificationPrompt'
import { setTokens } from '@/lib/auth/tokenStore'

const ME = {
  id: 1,
  full_name: 'Staff User',
  username: 'staff1',
  email: null,
  role: 'staff',
  department: null,
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
  permissions: ['inventory:view'],
}
const VAPID = 'BHmTRQrSpu2lGxayE7_dedPd1rDfOj4-THq9s5T_I0RhpsvRfjfYAYU1x7utW3Ft6fwZwppPAnetgPaSKr24m-Q'
const SUBSCRIPTION = {
  endpoint: 'https://fcm.googleapis.com/fcm/send/abc',
  keys: { p256dh: 'p'.repeat(87), auth: 'a'.repeat(22) },
}

interface Call {
  method: string
  path: string
  body: unknown
}

function fakeApi(pushEnabled = true) {
  const calls: Call[] = []
  const devices: object[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
      const path = String(input).replace('/api/v1', '')
      const method = init.method ?? 'GET'
      const body = typeof init.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined
      calls.push({ method, path, body })
      const json = (data: unknown, status = 200) =>
        new Response(JSON.stringify(data), { status, headers: { 'content-type': 'application/json' } })
      if (path === '/auth/me') return json(ME)
      if (path === '/push/config')
        return json({ enabled: pushEnabled, vapid_public_key: pushEnabled ? VAPID : null })
      if (path === '/push/subscriptions' && method === 'GET') return json(devices)
      if (path === '/push/subscriptions' && method === 'POST') {
        const device = { id: 5, channel: 'webpush', endpoint: SUBSCRIPTION.endpoint, device_label: 'x' }
        devices.push(device)
        return json(device, 201)
      }
      return json({ detail: 'not found' }, 404)
    }),
  )
  return calls
}

/** A browser that supports push; `Notification.permission` starts as given. */
function fakeBrowser(permission: NotificationPermission) {
  let subscription: object | null = null
  const pushSubscription = {
    endpoint: SUBSCRIPTION.endpoint,
    options: { applicationServerKey: null },
    toJSON: () => SUBSCRIPTION,
    unsubscribe: async () => true,
  }
  const registration = {
    pushManager: {
      getSubscription: async () => subscription,
      subscribe: vi.fn(async () => (subscription = pushSubscription)),
    },
  }
  const requestPermission = vi.fn(async () => {
    FakeNotification.permission = 'granted'
    return 'granted' as NotificationPermission
  })
  class FakeNotification {
    static permission: NotificationPermission = permission
    static requestPermission = requestPermission
  }
  vi.stubGlobal('Notification', FakeNotification)
  vi.stubGlobal('PushManager', class {})
  vi.stubGlobal('isSecureContext', true)
  Object.defineProperty(navigator, 'serviceWorker', {
    configurable: true,
    value: {
      register: vi.fn(async () => registration),
      ready: Promise.resolve(registration),
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    },
  })
  return { requestPermission, subscribe: registration.pushManager.subscribe }
}

function show() {
  // A signed-in tab: any JWT-shaped token whose subject is the user id.
  setTokens(`x.${btoa(JSON.stringify({ sub: '1' }))}.x`, 'refresh')
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <NotificationPrompt />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('explains first; the browser prompt opens only after "Turn on notifications"', async () => {
  const calls = fakeApi()
  const browser = fakeBrowser('default')
  show()

  await screen.findByText('Turn on notifications on this device?')
  expect(browser.requestPermission).not.toHaveBeenCalled()
  expect(browser.subscribe).not.toHaveBeenCalled()

  await userEvent.click(screen.getByRole('button', { name: 'Turn on notifications' }))
  await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
  expect(browser.requestPermission).toHaveBeenCalledTimes(1)
  const sent = calls.find((c) => c.method === 'POST')
  expect(sent?.path).toBe('/push/subscriptions')
  expect(sent?.body).toMatchObject({ ...SUBSCRIPTION, device_label: expect.any(String) })
  // Once it is on, the card goes away.
  await waitFor(() => expect(screen.queryByText('Turn on notifications on this device?')).toBeNull())
})

test('"Not now" asks nothing of the browser and is remembered', async () => {
  fakeApi()
  const browser = fakeBrowser('default')
  show()
  await userEvent.click(await screen.findByRole('button', { name: 'Not now' }))
  expect(screen.queryByText('Turn on notifications on this device?')).toBeNull()
  expect(browser.requestPermission).not.toHaveBeenCalled()

  cleanup()
  show()
  await waitFor(() => expect(fetch).toHaveBeenCalled())
  await new Promise((resolve) => setTimeout(resolve, 50))
  expect(screen.queryByText('Turn on notifications on this device?')).toBeNull()
})

test('a device that already has permission is registered quietly after sign-in', async () => {
  const calls = fakeApi()
  const browser = fakeBrowser('granted')
  show()
  await waitFor(() => expect(calls.some((c) => c.method === 'POST')).toBe(true))
  expect(browser.requestPermission).not.toHaveBeenCalled()
  expect(screen.queryByText('Turn on notifications on this device?')).toBeNull()
})

test('nothing is offered when the server has push switched off', async () => {
  const calls = fakeApi(false)
  fakeBrowser('default')
  show()
  await waitFor(() => expect(calls.some((c) => c.path === '/push/config')).toBe(true))
  await new Promise((resolve) => setTimeout(resolve, 50))
  expect(screen.queryByRole('button', { name: 'Turn on notifications' })).toBeNull()
})
