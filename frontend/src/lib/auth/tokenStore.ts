// Holds the API token pair. Everything that needs to know "is someone signed
// in?" subscribes here, so clearing the tokens signs the UI out everywhere.
//
// Different users can be signed in in different tabs of one browser:
// - each user's tokens are kept under their own key in localStorage, so every
//   tab signed in as that user shares them (refresh tokens are single-use, so
//   tabs of one user MUST share, or they would sign each other out);
// - each tab remembers which user it belongs to in sessionStorage, which is
//   per tab and survives a reload;
// - a brand-new tab belongs to nobody: it shows the sign-in page, whoever is
//   signed in elsewhere. (Duplicating a tab copies its user, as browsers copy
//   sessionStorage to a duplicate.)

const SESSION_PREFIX = 'pims.session.' // + user id -> {access, refresh}
const LAST_ACCOUNT_KEY = 'pims.lastAccount' // user id of the latest sign-in
const TAB_ACCOUNT_KEY = 'pims.account' // sessionStorage: this tab's user id
const SIGNED_OUT = '-' // this tab signed out on purpose: do not adopt another user
// Before per-user sessions, one pair for the whole browser lived here.
const LEGACY_ACCESS_KEY = 'pims.accessToken'
const LEGACY_REFRESH_KEY = 'pims.refreshToken'

interface Session {
  access: string
  refresh: string
}

const memory = new Map<string, string>() // used when storage is blocked
const listeners = new Set<() => void>()

function open(kind: 'localStorage' | 'sessionStorage'): Storage | null {
  try {
    return globalThis[kind] ?? null
  } catch {
    return null // storage blocked (private mode etc.) - fall back to memory
  }
}

// Memory stands in only when the browser storage is unavailable. It must never
// answer for a key the storage has lost, or a sign-out in another tab would be missed.
function store(kind: 'localStorage' | 'sessionStorage') {
  return {
    get: (key: string) => {
      const real = open(kind)
      return real ? real.getItem(key) : (memory.get(`${kind}:${key}`) ?? null)
    },
    set: (key: string, value: string) => {
      const real = open(kind)
      if (real) real.setItem(key, value)
      else memory.set(`${kind}:${key}`, value)
    },
    remove: (key: string) => {
      const real = open(kind)
      if (real) real.removeItem(key)
      else memory.delete(`${kind}:${key}`)
    },
  }
}

const shared = store('localStorage')
const tabStore = store('sessionStorage')
const tab = {
  get: () => tabStore.get(TAB_ACCOUNT_KEY),
  set: (value: string) => tabStore.set(TAB_ACCOUNT_KEY, value),
}

/** The user id inside an access token (its `sub` claim), or a fixed name if unreadable. */
function accountOf(accessToken: string): string {
  try {
    const payload = accessToken.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')
    const subject = (JSON.parse(atob(payload)) as { sub?: unknown }).sub
    if (typeof subject === 'string' || typeof subject === 'number') return String(subject)
  } catch {
    /* not a JWT */
  }
  return 'default'
}

function migrateLegacy(): void {
  const access = shared.get(LEGACY_ACCESS_KEY)
  const refresh = shared.get(LEGACY_REFRESH_KEY)
  if (!access || !refresh) return
  const account = accountOf(access)
  shared.set(SESSION_PREFIX + account, JSON.stringify({ access, refresh }))
  shared.set(LAST_ACCOUNT_KEY, account)
  shared.remove(LEGACY_ACCESS_KEY)
  shared.remove(LEGACY_REFRESH_KEY)
}

/** Which user this tab belongs to, or null if nobody has signed in here. */
function currentAccount(): string | null {
  const mine = tab.get()
  if (mine === SIGNED_OUT) return null
  if (mine) return mine
  migrateLegacy()
  return null // a new tab: nobody is signed in here until someone signs in
}

function session(): Session | null {
  const account = currentAccount()
  const stored = account ? shared.get(SESSION_PREFIX + account) : null
  if (!stored) return null
  try {
    const parsed = JSON.parse(stored) as Partial<Session>
    return parsed.access && parsed.refresh ? { access: parsed.access, refresh: parsed.refresh } : null
  } catch {
    return null
  }
}

function notify(): void {
  listeners.forEach((listener) => listener())
}

export function getAccessToken(): string | null {
  return session()?.access ?? null
}

export function getRefreshToken(): string | null {
  return session()?.refresh ?? null
}

/** After signing in, refreshing, or changing password. The tab becomes that user's. */
export function setTokens(accessToken: string, refreshToken: string): void {
  const account = accountOf(accessToken)
  shared.set(SESSION_PREFIX + account, JSON.stringify({ access: accessToken, refresh: refreshToken }))
  shared.set(LAST_ACCOUNT_KEY, account)
  tab.set(account)
  notify()
}

/** Signs this tab's user out - in every tab they are signed in to, and only them. */
export function clearTokens(): void {
  const account = currentAccount()
  if (account) {
    shared.remove(SESSION_PREFIX + account)
    if (shared.get(LAST_ACCOUNT_KEY) === account) shared.remove(LAST_ACCOUNT_KEY)
  }
  tab.set(SIGNED_OUT)
  notify()
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  // Another tab of the SAME user signing out or refreshing changes their
  // stored session; follow it. Other users' sessions are none of this tab's business.
  const onStorage = (event: StorageEvent) => {
    const account = tab.get()
    if (event.key === null || (account && event.key === SESSION_PREFIX + account)) listener()
  }
  globalThis.addEventListener?.('storage', onStorage)
  return () => {
    listeners.delete(listener)
    globalThis.removeEventListener?.('storage', onStorage)
  }
}
