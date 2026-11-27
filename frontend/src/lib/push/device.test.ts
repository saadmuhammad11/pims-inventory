import { readFileSync } from 'node:fs'

import { expect, test } from 'vitest'

import { decodeKey, deviceLabel, isIos } from '@/lib/push/device'

const UA = {
  androidChrome:
    'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36',
  samsung:
    'Mozilla/5.0 (Linux; Android 14; SM-A546B) AppleWebKit/537.36 (KHTML, like Gecko) SamsungBrowser/26.0 Chrome/122.0.0.0 Mobile Safari/537.36',
  iphoneSafari:
    'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1',
  iphoneChrome:
    'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/126.0.0.0 Mobile/15E148 Safari/604.1',
  ipad: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15',
  windowsEdge:
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0',
  linuxFirefox: 'Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0',
}

test('devices are named the way a person would name them', () => {
  expect(deviceLabel(UA.androidChrome, 5)).toBe('Chrome on Android')
  expect(deviceLabel(UA.samsung, 5)).toBe('Samsung Internet on Android')
  expect(deviceLabel(UA.iphoneSafari, 5)).toBe('Safari on iPhone')
  expect(deviceLabel(UA.iphoneChrome, 5)).toBe('Chrome on iPhone')
  expect(deviceLabel(UA.windowsEdge, 0)).toBe('Edge on Windows')
  expect(deviceLabel(UA.linuxFirefox, 0)).toBe('Firefox on Linux')
})

test('an iPad that calls itself a Mac is still an iPad; a real Mac is not', () => {
  expect(isIos(UA.ipad, 5)).toBe(true)
  expect(deviceLabel(UA.ipad, 5)).toBe('Safari on iPad')
  expect(isIos(UA.ipad, 0)).toBe(false)
  expect(deviceLabel(UA.ipad, 0)).toBe('Safari on Mac')
})

test('the server key is decoded from base64url to the 65 bytes the browser wants', () => {
  const key = 'BHmTRQrSpu2lGxayE7_dedPd1rDfOj4-THq9s5T_I0RhpsvRfjfYAYU1x7utW3Ft6fwZwppPAnetgPaSKr24m-Q'
  const bytes = decodeKey(key)
  expect(bytes.length).toBe(65)
  expect(bytes[0]).toBe(4) // an uncompressed P-256 point
})

// --- the installable-app files, which nothing else type-checks ---------------------------

const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf8')

test('the manifest names the app, uses the brand colour token and lists icons that exist', () => {
  const manifest = JSON.parse(read('../../../public/manifest.webmanifest')) as {
    name: string
    short_name: string
    display: string
    start_url: string
    theme_color: string
    icons: { src: string; sizes: string; purpose: string }[]
  }
  expect(manifest.name).toBe('PAMS - PIMS Asset Management System')
  expect(manifest.short_name).toBe('PAMS')
  expect(manifest.display).toBe('standalone')
  expect(manifest.start_url).toBe('/')
  // JSON cannot use a CSS variable: keep it equal to the token by test.
  const navy = /--color-primary-800:\s*(#[0-9a-f]{6})/.exec(read('../../index.css'))?.[1]
  expect(manifest.theme_color).toBe(navy)
  expect(read('../../../index.html')).toContain(`<meta name="theme-color" content="${navy}"`)

  const sizes = manifest.icons.map((icon) => `${icon.sizes} ${icon.purpose}`)
  expect(sizes).toEqual(expect.arrayContaining(['192x192 any', '512x512 any', '512x512 maskable']))
  for (const icon of manifest.icons) {
    expect(readFileSync(new URL(`../../../public${icon.src}`, import.meta.url)).length).toBeGreaterThan(1000)
  }
})

// --- the service worker, run against a fake worker scope -----------------------------------

interface FakeClient {
  visibilityState: string
  postMessage: (message: unknown) => void
  focus: () => Promise<void>
}

function loadWorker(clients: FakeClient[] = []) {
  const handlers: Record<string, (event: Record<string, unknown>) => void> = {}
  const shown: { title: string; options: { body: string; tag?: string; data: { url: string } } }[] = []
  const opened: string[] = []
  const scope = {
    addEventListener: (name: string, handler: (event: Record<string, unknown>) => void) => {
      handlers[name] = handler
    },
    skipWaiting: () => undefined,
    // Where the worker is served from: appPath() resolves links against it.
    location: { origin: 'https://pims.test' },
    registration: {
      showNotification: (title: string, options: (typeof shown)[number]['options']) => {
        shown.push({ title, options })
        return Promise.resolve()
      },
    },
    clients: {
      claim: () => Promise.resolve(),
      matchAll: () => Promise.resolve(clients),
      openWindow: (url: string) => {
        opened.push(url)
        return Promise.resolve()
      },
    },
  }
  new Function('self', read('../../../public/sw.js'))(scope)
  /** Fires an event and waits for whatever it passed to waitUntil. */
  const fire = async (name: string, event: Record<string, unknown>) => {
    let pending: Promise<unknown> = Promise.resolve()
    handlers[name]({ ...event, waitUntil: (promise: Promise<unknown>) => (pending = promise) })
    await pending
  }
  return { fire, shown, opened }
}

test('a push is always shown, with the page to open kept for the tap', async () => {
  const worker = loadWorker()
  const payload = { id: 7, kind: 'alerts', title: '2 new alerts', body: 'Calibration due: 2', url: '/alerts' }
  await worker.fire('push', { data: { json: () => payload } })
  expect(worker.shown).toEqual([
    {
      title: '2 new alerts',
      options: expect.objectContaining({ body: 'Calibration due: 2', tag: 'pims-7', data: { url: '/alerts' } }),
    },
  ])

  // Unreadable or empty pushes still show something (iOS withdraws permission otherwise).
  await worker.fire('push', { data: { json: () => { throw new Error('not json') } } })
  await worker.fire('push', { data: null })
  expect(worker.shown).toHaveLength(3)
  expect(worker.shown[2].title).toBe('PAMS')
})

test('tapping a notification opens its page: in the open window, else in a new one', async () => {
  const messages: unknown[] = []
  let focused = 0
  const client: FakeClient = {
    visibilityState: 'visible',
    postMessage: (message) => messages.push(message),
    focus: () => Promise.resolve(void (focused += 1)),
  }
  const notification = (url: unknown) => ({ notification: { close: () => undefined, data: { url } } })

  const withWindow = loadWorker([client])
  await withWindow.fire('notificationclick', notification('/alerts'))
  expect(messages).toEqual([{ type: 'pims:open', url: '/alerts' }])
  expect(focused).toBe(1)
  expect(withWindow.opened).toEqual([])

  const noWindow = loadWorker([])
  await noWindow.fire('notificationclick', notification('/inventory/12'))
  // A message can only ever lead to a page of this app.
  await noWindow.fire('notificationclick', notification('https://evil.example/'))
  await noWindow.fire('notificationclick', notification('//evil.example/'))
  expect(noWindow.opened).toEqual(['/inventory/12', '/', '/'])
})
