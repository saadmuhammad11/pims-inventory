import { STATUS_LABELS, STATUS_STYLES } from '@/features/items/format'
import type { ItemStatus } from '@/features/items/types'

export function StatusBadge({ status }: { status: ItemStatus }) {
  return (
    <span
      className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${STATUS_STYLES[status]}`}
    >
      {STATUS_LABELS[status]}
    </span>
  )
}

export function ConditionBadge({ rating }: { rating: number | null }) {
  if (rating === null) return <span className="text-slate-400">—</span>
  const tone =
    rating >= 7 ? 'text-emerald-700' : rating >= 4 ? 'text-amber-700' : 'text-red-700'
  return <span className={`font-medium ${tone}`}>{rating}/10</span>
}
