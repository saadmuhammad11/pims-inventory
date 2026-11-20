// What this browser can do about notifications, and the browser-side half of
// switching them on: the service worker and the push subscription. Nothing
// here talks to the API - see features/notifications for that.

export type PushSupport =
  /** Everything needed is here. */
  | 'supported'
  /** An iPhone/iPad in a browser tab: web push only works once the app is on the home screen. */
  | 'ios-needs-install'
  /** Not HTTPS (and not localhost): the browser hides service workers altogether. */
  | 'insecure'
  /** A browser without service workers or web push. */
  | 'unsupported'

const SW_URL = '/sw.js'

function userAgent(): string {
  return globalThis.navigator?.userAgent ?? ''
}

/** iPhone, iPod, iPad - including iPadOS, which calls itself a Mac. */
export function isIos(ua = userAgent(), touchPoints = globalThis.navigator?.maxTouchPoints ?? 0) {
  return /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && touchPoints > 1)
}

/** Opened from the home screen / installed, not in a browser tab. */
export function isStandalone(): boolean {
  const nav = globalThis.navigator as (Navigator & { standalone?: boolean }) | undefined
  return (
    nav?.standalone === true ||
    (globalThis.matchMedia?.('(display-mode: standalone)').matches ?? false)
  )
}

export function pushSupport(): PushSupport {
  if (isIos() && !isStandalone()) return 'ios-needs-install'
  if (globalThis.isSecureContext === false) return 'insecure'
  const hasAll =
    typeof navigator !== 'undefined' &&
    'serviceWorker' in navigator &&
    'PushManager' in globalThis &&
    'Notification' in globalThis
  return hasAll ? 'supported' : 'unsupported'
}

export function permission(): NotificationPermission {
  return 'Notification' in globalThis ? Notification.permission : 'denied'
}

/** "Chrome on Android" - for the user's list of devices. */
export function deviceLabel(ua = userAgent(), touchPoints?: number): string {
  const browser = /Edg(e|A|iOS)?\//.test(ua)
    ? 'Edge'
    : /SamsungBrowser\//.test(ua)
      ? 'Samsung Internet'
      : /Firefox\/|FxiOS\//.test(ua)
        ? 'Firefox'
        : /OPR\//.test(ua)
          ? 'Opera'
          : /Chrome\/|CriOS\//.test(ua)
            ? 'Chrome'
            : /Safari\//.test(ua)
              ? 'Safari'
              : 'Browser'
  const system = isIos(ua, touchPoints ?? globalThis.navigator?.maxTouchPoints ?? 0)
    ? /iPad|Macintosh/.test(ua)
      ? 'iPad'
      : 'iPhone'
    : /Android/.test(ua)
      ? 'Android'
      : /Windows/.test(ua)
        ? 'Windows'
        : /Macintosh|Mac OS X/.test(ua)
          ? 'Mac'
          : /CrOS/.test(ua)
            ? 'ChromeOS'
            : /Linux/.test(ua)
              ? 'Linux'
              : 'this device'
  return `${browser} on ${system}`
}

/** Thrown when the browser will not run a service worker because it does not
 *  trust the site's certificate - "proceed anyway" does not count. */
export class UntrustedCertificateError extends Error {
  constructor() {
    super('This device does not trust the server certificate yet.')
    this.name = 'UntrustedCertificateError'
  }
}

let registration: Promise<ServiceWorkerRegistration> | null = null

/** Registers the service worker (once). Rejects with UntrustedCertificateError
 *  when the certificate is the reason it cannot. */
export function registerServiceWorker(): Promise<ServiceWorkerRegistration> {
  if (typeof navigator === 'undefined' || !('serviceWorker' in navigator)) {
    return Promise.reject(new Error('This browser has no service workers.'))
  }
  registration ??= navigator.serviceWorker
    .register(SW_URL, { scope: '/' })
    .then(() => navigator.serviceWorker.ready)
    .catch((error: unknown) => {
      registration = null // let a later attempt try again (e.g. after trusting the certificate)
      // Chrome, Firefox and Safari all report a certificate problem as a SecurityError.
      if (error instanceof DOMException && error.name === 'SecurityError') {
        throw new UntrustedCertificateError()
      }
      throw error
    })
  return registration
}

/** base64url -> bytes, the form `applicationServerKey` wants. */
export function decodeKey(base64url: string): Uint8Array<ArrayBuffer> {
  const base64 = base64url.replace(/-/g, '+').replace(/_/g, '/')
  const raw = atob(base64 + '='.repeat((4 - (base64.length % 4)) % 4))
  const bytes = new Uint8Array(new ArrayBuffer(raw.length))
  for (let i = 0; i < raw.length; i += 1) bytes[i] = raw.charCodeAt(i)
  return bytes
}

function sameKey(subscription: PushSubscription, key: Uint8Array): boolean {
  const current = subscription.options.applicationServerKey
  if (!current) return false
  const bytes = new Uint8Array(current)
  return bytes.length === key.length && bytes.every((byte, i) => byte === key[i])
}

/** This browser's push subscription, if it has one. Never prompts. */
export async function currentSubscription(): Promise<PushSubscription | null> {
  if (pushSupport() !== 'supported') return null
  const worker = await registerServiceWorker()
  return worker.pushManager.getSubscription()
}

/**
 * Subscribes this browser to push. Shows the browser's permission prompt if
 * the user has not answered it yet - so only call it from a tap on a button
 * that said what is about to happen. Rejects if permission is not given.
 */
export async function subscribeBrowser(vapidPublicKey: string): Promise<PushSubscription> {
  const worker = await registerServiceWorker()
  if (permission() === 'default') await Notification.requestPermission()
  if (permission() !== 'granted') throw new Error('Notifications are blocked for this site.')
  const key = decodeKey(vapidPublicKey)
  const existing = await worker.pushManager.getSubscription()
  if (existing && sameKey(existing, key)) return existing
  // Made for other server keys (they were regenerated): it can never be delivered to.
  if (existing) await existing.unsubscribe()
  return worker.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key })
}

export async function unsubscribeBrowser(): Promise<void> {
  const subscription = await currentSubscription().catch(() => null)
  await subscription?.unsubscribe()
}

// --- small per-device memory (not secrets; survives sign-out) ---------------------------

function storage(): Storage | null {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null
  }
}

export const deviceMemory = {
  get: (key: string) => storage()?.getItem(`pims.push.${key}`) ?? null,
  set: (key: string, value: string) => storage()?.setItem(`pims.push.${key}`, value),
  remove: (key: string) => storage()?.removeItem(`pims.push.${key}`),
}
