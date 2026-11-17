import { expect, test } from 'vitest'

import { alertTitle, daysUntil, dueText } from '@/features/alerts/api'

test('daysUntil counts whole local days, whatever the time of day', () => {
  const lateEvening = new Date(2026, 10, 17, 23, 30)
  expect(daysUntil('2026-11-17', lateEvening)).toBe(0)
  expect(daysUntil('2026-11-18', lateEvening)).toBe(1)
  expect(daysUntil('2026-11-10', new Date(2026, 10, 17, 0, 5))).toBe(-7)
  expect(daysUntil('2027-01-01', lateEvening)).toBe(45)
})

test('dueText', () => {
  expect(dueText(0)).toBe('today')
  expect(dueText(1)).toBe('in 1 day')
  expect(dueText(30)).toBe('in 30 days')
  expect(dueText(-1)).toBe('1 day overdue')
  expect(dueText(-400)).toBe('400 days overdue')
  expect(dueText(-3, 'calibration_due')).toBe('3 days overdue')
  expect(dueText(-3, 'warranty_expiry')).toBe('3 days ago')
  expect(alertTitle('warranty_expiry', 5)).toBe('Warranty expiring')
  expect(alertTitle('amc_expiry', -1)).toBe('AMC expired')
  expect(alertTitle('service_due', -1)).toBe('Service due')
})
