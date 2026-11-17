import { Link } from 'react-router'

import { type Alert, alertTitle, daysUntil, dueText } from '@/features/alerts/api'
import { formatDate } from '@/features/items/format'

function alertWord(alert: Alert, days: number): string {
  const text = dueText(days, alert.alert_type)
  return text.endsWith('ago') ? `Expired ${text}` : `${text.replace(' overdue', '')} overdue`
}

/** How urgent an active alert is, in words and colour (never colour alone). */
export function DueBadge({ alert }: { alert: Alert }) {
  const days = daysUntil(alert.due_date)
  const style =
    days < 0 ? 'bg-danger-50 text-danger-700' : days <= 7 ? 'bg-warning-50 text-warning-800' : 'bg-neutral-100 text-neutral-700'
  return (
    <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${style}`}>
      {days < 0 ? alertWord(alert, days) : `Due ${dueText(days)}`}
    </span>
  )
}

/** What the alert is about and which item. Shared by the panel and the page. */
export function AlertSubject({ alert, onNavigate }: { alert: Alert; onNavigate?: () => void }) {
  return (
    <div className="min-w-0">
      <div className="text-sm font-medium text-neutral-900">
        {alertTitle(alert.alert_type, daysUntil(alert.due_date))} · {formatDate(alert.due_date)}
      </div>
      <Link
        to={`/inventory/${alert.item.id}`}
        onClick={onNavigate}
        className="block truncate text-sm text-primary-600 hover:underline"
      >
        {alert.item.name} · <span className="font-mono">{alert.item.asset_id}</span>
      </Link>
      <div className="truncate text-xs text-neutral-500">{alert.item.department.name}</div>
    </div>
  )
}
