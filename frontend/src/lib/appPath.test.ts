// @vitest-environment jsdom
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test } from 'vitest'

import { appPath } from '@/lib/appPath'

const INSIDE = ['/alerts', '/area-checks/submit?camera=1', '/inventory/12#repairs', '/']
const OUTSIDE = ['//evil.example', '/\\evil.example', '/\\/evil.example', 'https://evil.example/x',
                 'javascript:alert(1)', 'alerts', '', null, undefined, 7]  // prettier-ignore

test('a place inside the app is kept, anything else is refused', () => {
  for (const url of INSIDE) expect(appPath(url), url).toBe(url)
  for (const url of OUTSIDE) expect(appPath(url), String(url)).toBeNull()
})

test('the service worker applies the same rule', () => {
  const code = readFileSync(join(__dirname, '..', '..', 'public', 'sw.js'), 'utf8')
  const body = code.slice(code.indexOf('function appPath'), code.indexOf('function windows'))
  const check = new Function('self', `${body}; return appPath`)({
    location: { origin: location.origin },
  }) as (url: unknown) => string
  for (const url of INSIDE) expect(check(url), url).toBe(url)
  for (const url of OUTSIDE) expect(check(url), String(url)).toBe('/')
})
