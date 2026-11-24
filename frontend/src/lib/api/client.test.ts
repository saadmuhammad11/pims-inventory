import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { api, ApiError, errorMessage } from '@/lib/api/client'
import { clearTokens, getAccessToken, getRefreshToken, setTokens } from '@/lib/auth/tokenStore'

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  })
}

const fetchMock = vi.fn<typeof fetch>()

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  fetchMock.mockReset()
  clearTokens()
})

const url = (call: number) => fetchMock.mock.calls[call][0]
const headers = (call: number) => fetchMock.mock.calls[call][1]!.headers as Headers

test('sends no Authorization header when signed out', async () => {
  fetchMock.mockResolvedValue(jsonResponse(200, { status: 'ok' }))

  await expect(api.get('/health')).resolves.toEqual({ status: 'ok' })

  expect(url(0)).toBe('/api/v1/health')
  expect(headers(0).has('Authorization')).toBe(false)
})

test('injects the access token and sends JSON bodies', async () => {
  setTokens('access-1', 'refresh-1')
  fetchMock.mockResolvedValue(jsonResponse(200, {}))

  await api.post('/assets', { name: 'Ventilator' })

  expect(headers(0).get('Authorization')).toBe('Bearer access-1')
  expect(headers(0).get('Content-Type')).toBe('application/json')
  expect(fetchMock.mock.calls[0][1]!.body).toBe('{"name":"Ventilator"}')
})

test('does not force a JSON content type on FormData uploads', async () => {
  fetchMock.mockResolvedValue(jsonResponse(200, {}))

  await api.post('/photos', new FormData())

  expect(headers(0).has('Content-Type')).toBe(false)
})

test('on 401 it refreshes the tokens and retries the request once', async () => {
  setTokens('expired', 'refresh-1')
  fetchMock
    .mockResolvedValueOnce(jsonResponse(401, { detail: 'Not authenticated' }))
    .mockResolvedValueOnce(jsonResponse(200, { access_token: 'access-2', refresh_token: 'refresh-2' }))
    .mockResolvedValueOnce(jsonResponse(200, { items: [] }))

  await expect(api.get('/users')).resolves.toEqual({ items: [] })

  expect(url(1)).toBe('/api/v1/auth/refresh')
  expect(fetchMock.mock.calls[1][1]!.body).toBe('{"refresh_token":"refresh-1"}')
  expect(headers(2).get('Authorization')).toBe('Bearer access-2')
  expect(getRefreshToken()).toBe('refresh-2')
})

test('concurrent 401s share a single refresh call', async () => {
  setTokens('expired', 'refresh-1')
  fetchMock.mockImplementation(async (input, init) => {
    if (input === '/api/v1/auth/refresh') {
      return jsonResponse(200, { access_token: 'access-2', refresh_token: 'refresh-2' })
    }
    const authorized = (init!.headers as Headers).get('Authorization') === 'Bearer access-2'
    return authorized ? jsonResponse(200, {}) : jsonResponse(401, {})
  })

  await Promise.all([api.get('/a'), api.get('/b'), api.get('/c')])

  const refreshCalls = fetchMock.mock.calls.filter(([input]) => input === '/api/v1/auth/refresh')
  expect(refreshCalls).toHaveLength(1)
})

test('when the refresh token is rejected the session ends', async () => {
  setTokens('expired', 'revoked')
  fetchMock.mockResolvedValue(jsonResponse(401, { detail: 'Invalid or expired refresh token' }))

  const error = await api.get('/users').catch((e: unknown) => e)

  expect(error).toBeInstanceOf(ApiError)
  expect((error as ApiError).status).toBe(401)
  expect(getAccessToken()).toBeNull()
  expect(getRefreshToken()).toBeNull()
})

test('a server outage during refresh does not sign the user out', async () => {
  setTokens('expired', 'refresh-1')
  fetchMock
    .mockResolvedValueOnce(jsonResponse(401, {}))
    .mockResolvedValueOnce(jsonResponse(503, {}))

  await expect(api.get('/users')).rejects.toBeInstanceOf(ApiError)

  expect(getRefreshToken()).toBe('refresh-1')
})

test('a failed login is reported as-is, without attempting a refresh', async () => {
  setTokens('stale', 'refresh-1')
  fetchMock.mockResolvedValue(jsonResponse(401, { detail: 'Incorrect username or password' }))

  const error = await api.post('/auth/login', { username: 'a', password: 'b' }).catch((e) => e)

  expect(fetchMock).toHaveBeenCalledOnce()
  expect(errorMessage(error)).toBe('Incorrect username or password')
})

test('errorMessage reads validation errors and network failures', () => {
  const validation = new ApiError(422, {
    detail: [{ loc: ['body', 'new_password'], msg: 'String should have at least 8 characters' }],
  })
  expect(errorMessage(validation)).toBe('new password: String should have at least 8 characters')
  expect(errorMessage(new TypeError('fetch failed'))).toMatch(/Cannot reach the server/)
})

test('a refresh lost to another tab waits for that tab to store the new tokens', async () => {
  setTokens('expired', 'refresh-1')
  fetchMock.mockImplementation(async (input, init) => {
    if (input === '/api/v1/auth/refresh') {
      // The other tab won the single-use token; its new pair lands a moment later.
      setTimeout(() => setTokens('access-2', 'refresh-2'), 50)
      return jsonResponse(401, { detail: 'Invalid or expired refresh token' })
    }
    const auth = new Headers(init?.headers).get('Authorization')
    return auth === 'Bearer access-2' ? jsonResponse(200, []) : jsonResponse(401, { detail: 'x' })
  })

  await expect(api.get('/users')).resolves.toEqual([])
  expect(getRefreshToken()).toBe('refresh-2')
})
