/* PIMS Inventory service worker.
 *
 * It does two things: shows the notifications the server pushes, and opens the
 * right page when one is tapped. It caches nothing - the app needs the server
 * anyway, and hospital records must not be kept in a browser cache.
 *
 * Plain JavaScript on purpose: this file is served as it is (public/sw.js ->
 * /sw.js), not bundled. Keep it small and dependency-free.
 */

const ICON = '/icons/icon-192.png'

// A new version takes over at once instead of waiting for every tab to close.
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

/** Only ever a path inside this app - never wherever a message says to go. */
// The web app has the same check in src/lib/appPath.ts - keep them in step.
function appPath(url) {
  if (typeof url !== 'string' || !url.startsWith('/') || url.startsWith('//')) return '/'
  if (url.includes('\\')) return '/'
  try {
    const parsed = new URL(url, self.location.origin)
    if (parsed.origin !== self.location.origin) return '/'
    return parsed.pathname + parsed.search + parsed.hash
  } catch {
    return '/'
  }
}

function windows() {
  return self.clients.matchAll({ type: 'window', includeUncontrolled: true })
}

// The server sends {id, kind, title, body, url} (see backend notifications/push.py).
self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    // Not JSON: still show something. Browsers (iOS above all) withdraw the
    // permission from a site that receives a push and shows nothing.
  }
  const show = self.registration.showNotification(data.title || 'PIMS Inventory', {
    body: data.body || 'You have a new notification.',
    icon: ICON,
    badge: ICON,
    // The same notification pushed twice replaces itself instead of stacking.
    tag: data.id ? `pims-${data.id}` : undefined,
    data: { url: appPath(data.url) },
  })
  // Open pages refresh their bell straight away.
  const tell = windows().then((clients) =>
    clients.forEach((client) => client.postMessage({ type: 'pims:notification' })),
  )
  event.waitUntil(Promise.all([show, tell]))
})

// Tapping a notification: bring an open window to the front and send it to
// the page (it is already signed in), or open a new one at that page.
self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = appPath(event.notification.data && event.notification.data.url)
  event.waitUntil(
    windows().then((clients) => {
      const client = clients.find((c) => c.visibilityState === 'visible') || clients[0]
      if (!client) return self.clients.openWindow(url)
      client.postMessage({ type: 'pims:open', url })
      return client.focus()
    }),
  )
})
