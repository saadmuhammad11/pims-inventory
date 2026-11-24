import type { ItemStatus } from '@/features/items/types'
import { localeNow, msg } from '@/lib/i18n/tr'

// The labels here are English keys: show them with `tr(STATUS_LABELS[status])`.

export const STATUS_LABELS: Record<ItemStatus, string> = {
  in_use: msg('In use'),
  in_store: msg('In store'),
  under_repair: msg('Under repair'),
  condemned: msg('Condemned'),
  disposed: msg('Disposed'),
}

export const STATUS_STYLES: Record<ItemStatus, string> = {
  in_use: 'bg-success-50 text-success-700',
  in_store: 'bg-info-50 text-info-700',
  under_repair: 'bg-warning-50 text-warning-800',
  condemned: 'bg-danger-50 text-danger-700',
  disposed: 'bg-neutral-300 text-neutral-800',
}

/** Statuses anyone may set; condemned and disposed need an administrator. */
export const OPEN_STATUSES: ItemStatus[] = ['in_use', 'in_store', 'under_repair']

export interface ConditionBand {
  min: number
  max: number
  label: string
  description: string
  style: string
}

export const CONDITION_RUBRIC: ConditionBand[] = [
  { min: 10, max: 10, label: '10', description: msg('New / perfect'), style: 'bg-success-600' },
  { min: 7, max: 9, label: '7–9', description: msg('Good, minor wear'), style: 'bg-condition-good' },
  { min: 4, max: 6, label: '4–6', description: msg('Working, with issues'), style: 'bg-warning-500' },
  {
    min: 1,
    max: 3,
    label: '1–3',
    description: msg('Barely working / needs replacement'),
    style: 'bg-danger-600',
  },
]

export function conditionBand(rating: number): ConditionBand {
  return CONDITION_RUBRIC.find((band) => rating >= band.min && rating <= band.max)!
}

const DATE_FORMATS = new Map<string, Intl.DateTimeFormat>()

function dateFormat(locale: string): Intl.DateTimeFormat {
  let format = DATE_FORMATS.get(locale)
  if (!format) {
    format = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short', year: 'numeric' })
    DATE_FORMATS.set(locale, format)
  }
  return format
}

/** "2026-03-01" or an ISO timestamp -> "1 Mar 2026" (`locale` from `useTr()`). */
export function formatDate(value: string | null | undefined, locale = localeNow()): string {
  if (!value) return '—'
  // Date-only strings are parsed as local dates so they never shift by a day.
  const date = value.length === 10 ? new Date(`${value}T00:00:00`) : new Date(value)
  return Number.isNaN(date.getTime()) ? value : dateFormat(locale).format(date)
}

export function formatMoney(value: string | null): string {
  if (value === null) return '—'
  return `PKR ${Number(value).toLocaleString('en-PK', { maximumFractionDigits: 2 })}`
}

/** "PKR 1.2M" - for chart axes and tiles where the exact figure is elsewhere. */
export function formatMoneyCompact(value: number): string {
  return `PKR ${new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 }).format(value)}`
}
