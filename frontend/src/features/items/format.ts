import type { ItemStatus } from '@/features/items/types'

export const STATUS_LABELS: Record<ItemStatus, string> = {
  in_use: 'In use',
  in_store: 'In store',
  under_repair: 'Under repair',
  condemned: 'Condemned',
  disposed: 'Disposed',
}

export const STATUS_STYLES: Record<ItemStatus, string> = {
  in_use: 'bg-emerald-50 text-emerald-700',
  in_store: 'bg-sky-50 text-sky-700',
  under_repair: 'bg-amber-50 text-amber-800',
  condemned: 'bg-red-50 text-red-700',
  disposed: 'bg-slate-100 text-slate-600',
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
  { min: 10, max: 10, label: '10', description: 'New / perfect', style: 'bg-emerald-600' },
  { min: 7, max: 9, label: '7–9', description: 'Good, minor wear', style: 'bg-lime-600' },
  { min: 4, max: 6, label: '4–6', description: 'Working, with issues', style: 'bg-amber-500' },
  {
    min: 1,
    max: 3,
    label: '1–3',
    description: 'Barely working / needs replacement',
    style: 'bg-red-600',
  },
]

export function conditionBand(rating: number): ConditionBand {
  return CONDITION_RUBRIC.find((band) => rating >= band.min && rating <= band.max)!
}

const DATE_FORMAT = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
})

/** "2026-03-01" or an ISO timestamp -> "1 Mar 2026". */
export function formatDate(value: string | null | undefined): string {
  if (!value) return '—'
  // Date-only strings are parsed as local dates so they never shift by a day.
  const date = value.length === 10 ? new Date(`${value}T00:00:00`) : new Date(value)
  return Number.isNaN(date.getTime()) ? value : DATE_FORMAT.format(date)
}

export function formatMoney(value: string | null): string {
  if (value === null) return '—'
  return `PKR ${Number(value).toLocaleString('en-PK', { maximumFractionDigits: 2 })}`
}

/** "PKR 1.2M" - for chart axes and tiles where the exact figure is elsewhere. */
export function formatMoneyCompact(value: number): string {
  return `PKR ${new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 }).format(value)}`
}
