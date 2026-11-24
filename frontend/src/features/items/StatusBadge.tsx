import { STATUS_LABELS, STATUS_STYLES } from '@/features/items/format'
import type { ItemStatus } from '@/features/items/types'
import { useTr } from '@/lib/i18n/tr'

export function StatusBadge({ status }: { status: ItemStatus }) {
  const { tr } = useTr()
  return (
    <span
      className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${STATUS_STYLES[status]}`}
    >
      {tr(STATUS_LABELS[status])}
    </span>
  )
}

export function ConditionBadge({ rating }: { rating: number | null }) {
  if (rating === null) return <span className="text-neutral-400">—</span>
  const tone =
    rating >= 7 ? 'text-success-700' : rating >= 4 ? 'text-warning-700' : 'text-danger-700'
  return (
    <span dir="ltr" className={`font-medium ${tone}`}>
      {rating}/10
    </span>
  )
}
