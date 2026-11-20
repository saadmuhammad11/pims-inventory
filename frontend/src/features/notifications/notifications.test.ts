import { expect, test } from 'vitest'

import { describeTest, type TestResult } from '@/features/notifications/api'
import { timeAgo } from '@/features/notifications/time'

const result = (push: Partial<TestResult>): TestResult => ({
  notification: {
    id: 1,
    kind: 'test',
    title: 'Test notification',
    body: '',
    url: '/notifications',
    read_at: null,
    created_at: '2026-11-19T06:00:00Z',
  },
  push_enabled: true,
  devices: 0,
  delivered: 0,
  failed: 0,
  removed: 0,
  ...push,
})

test('a test result says plainly what was and was not pushed', () => {
  expect(describeTest(result({ devices: 2, delivered: 2 }), true)).toBe(
    'Pushed to 2 of 2 device(s). It is also in your notifications in the app.',
  )
  expect(describeTest(result({ devices: 2, delivered: 1, failed: 1 }), false)).toBe(
    'Pushed to 1 of 2 device(s); 1 could not be reached just now. It is also in their notifications in the app.',
  )
  expect(describeTest(result({ devices: 1, removed: 1 }), true)).toContain('1 had expired and was removed')
  expect(describeTest(result({}), true)).toContain('No device has push switched on')
  expect(describeTest(result({ push_enabled: false }), false)).toContain(
    'Push is switched off on this server',
  )
})

test('times read the way people say them', () => {
  const now = new Date('2026-11-19T12:00:00Z')
  expect(timeAgo('2026-11-19T11:59:40Z', now)).toBe('just now')
  expect(timeAgo('2026-11-19T11:15:00Z', now)).toBe('45 min ago')
  expect(timeAgo('2026-11-19T07:00:00Z', now)).toBe('5 h ago')
  expect(timeAgo('2026-11-18T10:00:00Z', now)).toBe('yesterday')
  expect(timeAgo('2026-11-01T10:00:00Z', now)).toMatch(/2026/)
})
