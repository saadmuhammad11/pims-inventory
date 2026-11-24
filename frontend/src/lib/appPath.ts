/**
 * A path inside this app, or null. Notifications and the service worker hand
 * the app a place to go; it must never be anywhere else, however the value
 * was written ("//host", "/\host" and full addresses are all refused).
 * `public/sw.js` has the same check in plain JavaScript - keep them in step.
 */
export function appPath(url: unknown): string | null {
  if (typeof url !== 'string' || !url.startsWith('/') || url.startsWith('//')) return null
  if (url.includes('\\')) return null
  try {
    const origin = globalThis.location?.origin ?? 'http://localhost'
    const parsed = new URL(url, origin)
    if (parsed.origin !== origin) return null
    return parsed.pathname + parsed.search + parsed.hash
  } catch {
    return null
  }
}
