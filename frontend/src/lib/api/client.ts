import { clearTokens, getAccessToken, getRefreshToken, setTokens } from '@/lib/auth/tokenStore'
import { type Language, currentLanguage } from '@/lib/i18n/language'
import { msg, translate } from '@/lib/i18n/tr'

// Same-origin by default (Vite proxies /api to the backend). Override with
// VITE_API_BASE_URL to point the web app at an API on another host.
const BASE_URL: string = import.meta.env?.VITE_API_BASE_URL ?? '/api/v1'

export class ApiError extends Error {
  constructor(
    readonly status: number,
    /** Parsed response body - FastAPI errors look like `{ detail: ... }`. */
    readonly body: unknown,
  ) {
    super(`API request failed with status ${status}`)
    this.name = 'ApiError'
  }
}

const WENT_WRONG = msg('Something went wrong. Please try again.')
const UNREACHABLE = msg('Cannot reach the server. Check your connection and try again.')

/**
 * A message fit to show a user, taken from the API's `detail` when it has one.
 * The server's own words are shown as they are; pass `language` (from
 * `useTr()`) to have the two messages written here in the person's language.
 * A `fallback` is shown as given - translate it before passing it in.
 */
export function errorMessage(error: unknown, fallback?: string, language: Language = currentLanguage()) {
  if (error instanceof ApiError) {
    const detail = (error.body as { detail?: unknown } | null)?.detail
    if (typeof detail === 'string') return detail
    // 422 validation errors: [{ loc: [...], msg: "..." }]
    if (Array.isArray(detail) && typeof detail[0]?.msg === 'string') {
      const field = String(detail[0].loc?.at(-1) ?? '').replaceAll('_', ' ')
      return field ? `${field}: ${detail[0].msg}` : detail[0].msg
    }
    return fallback ?? translate(language, WENT_WRONG)
  }
  return translate(language, UNREACHABLE)
}

/** Every problem the API reported, e.g. one line per invalid form field. */
export function errorMessages(error: unknown): string[] {
  if (error instanceof ApiError) {
    const detail = (error.body as { detail?: unknown } | null)?.detail
    if (Array.isArray(detail)) {
      return detail.map((entry: { loc?: unknown[]; msg?: string }) => {
        const field = String(entry.loc?.at(-1) ?? '').replaceAll('_', ' ')
        return field ? `${field}: ${entry.msg}` : String(entry.msg)
      })
    }
  }
  return [errorMessage(error)]
}

export interface TokenPair {
  access_token: string
  refresh_token: string
}

export interface ApiRequestInit extends Omit<RequestInit, 'body'> {
  /** Plain values are sent as JSON; FormData/Blob (photo uploads) are sent as-is. */
  body?: unknown
}

// Requests to these paths never trigger a token refresh.
const NO_REFRESH = ['/auth/login', '/auth/refresh', '/auth/logout']

// After a refused refresh: how long to wait before each further look at the
// store for another tab's new tokens (the last 0 is the final look).
export const REFRESH_RECHECK_MS = [150, 350, 0]

type RefreshResult = 'refreshed' | 'rejected' | 'unreachable'
let refreshInFlight: Promise<RefreshResult> | null = null

async function requestNewTokens(): Promise<RefreshResult> {
  const used = getRefreshToken()
  if (!used) return 'rejected'
  try {
    const response = await fetch(`${BASE_URL}/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ refresh_token: used }),
    })
    if (response.ok) {
      const tokens = (await response.json()) as TokenPair
      setTokens(tokens.access_token, tokens.refresh_token)
      return 'refreshed'
    }
    if (response.status === 401) {
      // Refresh tokens are single-use. If another tab of this user already
      // used this one, the store holds its replacement - or will in a moment:
      // that tab may still be reading its answer. Look again before deciding
      // the session is over, or this tab is signed out for nothing.
      for (const wait of REFRESH_RECHECK_MS) {
        const current = getRefreshToken()
        if (current === null) return 'rejected' // signed out meanwhile
        if (current !== used) return 'refreshed'
        if (wait > 0) await new Promise((resolve) => setTimeout(resolve, wait))
      }
      return 'rejected'
    }
    return 'unreachable'
  } catch {
    return 'unreachable'
  }
}

/** Many requests can fail with 401 at once; they all share one refresh call. */
function refreshTokens(): Promise<RefreshResult> {
  refreshInFlight ??= requestNewTokens().finally(() => {
    refreshInFlight = null
  })
  return refreshInFlight
}

/** Sends the request with the access token; on 401 refreshes once and retries. */
async function request(path: string, init: ApiRequestInit): Promise<Response> {
  const { body, headers: initHeaders, ...rest } = init

  let payload: BodyInit | undefined
  let contentType: string | null = null
  if (body instanceof FormData || body instanceof Blob) {
    payload = body // the runtime sets the multipart boundary / content type
  } else if (body !== undefined) {
    contentType = 'application/json'
    payload = JSON.stringify(body)
  }

  const send = (): Promise<Response> => {
    const headers = new Headers(initHeaders)
    if (!headers.has('Accept')) headers.set('Accept', 'application/json')
    if (contentType) headers.set('Content-Type', contentType)
    const token = getAccessToken()
    if (token) headers.set('Authorization', `Bearer ${token}`)
    return fetch(`${BASE_URL}${path}`, { ...rest, headers, body: payload })
  }

  let response = await send()

  // Access token expired: get a new one and retry the request once.
  if (response.status === 401 && getRefreshToken() && !NO_REFRESH.includes(path)) {
    const result = await refreshTokens()
    if (result === 'refreshed') {
      response = await send()
    } else if (result === 'rejected') {
      clearTokens() // the session is over; the UI reacts by showing the login page
    }
    // 'unreachable': keep the tokens - the server being down is not a sign-out.
  }
  return response
}

async function parseBody(response: Response): Promise<unknown> {
  const isJson = response.headers.get('content-type')?.includes('application/json')
  return isJson ? response.json() : response.text()
}

export async function apiFetch<T>(path: string, init: ApiRequestInit = {}): Promise<T> {
  const response = await request(path, init)
  if (response.status === 204) return undefined as T
  const data = await parseBody(response)
  if (!response.ok) throw new ApiError(response.status, data)
  return data as T
}

/** For binary responses: photos, QR images, PDF sheets. */
export async function apiBlob(path: string, init: ApiRequestInit = {}): Promise<Blob> {
  const response = await request(path, { ...init, headers: { Accept: '*/*', ...init.headers } })
  if (!response.ok) throw new ApiError(response.status, await parseBody(response))
  return response.blob()
}

/**
 * For endpoints that answer with server-sent events (`text/event-stream`):
 * calls `onEvent` with each `data: {...}` object as it arrives. Resolves when
 * the stream ends; rejects with ApiError if the request itself is refused.
 */
export async function apiStream<TEvent>(
  path: string,
  body: unknown,
  onEvent: (event: TEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await request(path, {
    method: 'POST',
    body,
    signal,
    headers: { Accept: 'text/event-stream' },
  })
  if (!response.ok) throw new ApiError(response.status, await parseBody(response))
  if (!response.body) throw new ApiError(502, { detail: 'The server sent no answer.' })
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let pending = ''
  for (;;) {
    const { done, value } = await reader.read()
    pending += decoder.decode(value, { stream: !done })
    // Events are separated by a blank line; the last piece may be incomplete.
    const events = pending.split('\n\n')
    pending = done ? '' : (events.pop() ?? '')
    for (const event of events) {
      const data = event
        .split('\n')
        .filter((line) => line.startsWith('data:'))
        .map((line) => line.slice(5).trim())
        .join('')
      if (!data) continue
      try {
        onEvent(JSON.parse(data) as TEvent)
      } catch {
        /* not JSON: a comment or keep-alive line */
      }
    }
    if (done) return
  }
}

export const api = {
  get: <T>(path: string, init?: ApiRequestInit) => apiFetch<T>(path, { ...init, method: 'GET' }),
  post: <T>(path: string, body?: unknown, init?: ApiRequestInit) =>
    apiFetch<T>(path, { ...init, method: 'POST', body }),
  put: <T>(path: string, body?: unknown, init?: ApiRequestInit) =>
    apiFetch<T>(path, { ...init, method: 'PUT', body }),
  patch: <T>(path: string, body?: unknown, init?: ApiRequestInit) =>
    apiFetch<T>(path, { ...init, method: 'PATCH', body }),
  delete: <T>(path: string, init?: ApiRequestInit) =>
    apiFetch<T>(path, { ...init, method: 'DELETE' }),
}

/**
 * A small public JSON file served beside the app (not part of the API, no
 * token sent) - e.g. /ca/info.json on the set-up page. null if it is not there.
 */
export async function staticJson<T>(path: string): Promise<T | null> {
  try {
    const response = await fetch(path, { headers: { Accept: 'application/json' }, cache: 'no-store' })
    const isJson = response.headers.get('content-type')?.includes('application/json')
    return response.ok && isJson ? ((await response.json()) as T) : null
  } catch {
    return null
  }
}

/**
 * A unique value for one user action, sent as the `Idempotency-Key` header so
 * that a retried or double-tapped save is carried out once. Not
 * `crypto.randomUUID()`: that only exists on HTTPS pages and localhost, and
 * the development server may be opened over plain http from another machine.
 */
export function newRequestKey(): string {
  const bytes = new Uint8Array(16)
  globalThis.crypto.getRandomValues(bytes)
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
}
