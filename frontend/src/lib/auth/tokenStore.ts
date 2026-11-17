// Holds the API token pair. Everything that needs to know "is someone signed
// in?" subscribes here, so clearing the tokens signs the UI out everywhere.

const ACCESS_KEY = 'pims.accessToken'
const REFRESH_KEY = 'pims.refreshToken'

const memory = new Map<string, string>()
const listeners = new Set<() => void>()

function storage(): Storage | null {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null // storage blocked (private mode etc.) - fall back to memory
  }
}

function read(key: string): string | null {
  return storage()?.getItem(key) ?? memory.get(key) ?? null
}

function notify(): void {
  listeners.forEach((listener) => listener())
}

export function getAccessToken(): string | null {
  return read(ACCESS_KEY)
}

export function getRefreshToken(): string | null {
  return read(REFRESH_KEY)
}

export function setTokens(accessToken: string, refreshToken: string): void {
  memory.set(ACCESS_KEY, accessToken)
  memory.set(REFRESH_KEY, refreshToken)
  storage()?.setItem(ACCESS_KEY, accessToken)
  storage()?.setItem(REFRESH_KEY, refreshToken)
  notify()
}

export function clearTokens(): void {
  memory.clear()
  storage()?.removeItem(ACCESS_KEY)
  storage()?.removeItem(REFRESH_KEY)
  notify()
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  // Another tab signing in or out changes localStorage; follow it.
  const onStorage = (event: StorageEvent) => {
    if (event.key === ACCESS_KEY || event.key === null) listener()
  }
  globalThis.addEventListener?.('storage', onStorage)
  return () => {
    listeners.delete(listener)
    globalThis.removeEventListener?.('storage', onStorage)
  }
}
