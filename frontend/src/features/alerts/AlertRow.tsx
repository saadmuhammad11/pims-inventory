import { Link } from 'react-router'

import { type Alert, alertTitle, daysUntil, dueText, isExpiry } from '@/features/alerts/api'
import { formatDate } from '@/features/items/format'
import { useTr } from '@/lib/i18n/tr'

/** How urgent an active alert is, in words and colour (never colour alone). */
export function DueBadge({ alert }: { alert: Alert }) {
  const { tr } = useTr()
  const days = daysUntil(alert.due_date)
  const style =
    days < 0 ? 'bg-danger-50 text-danger-700' : days <= 7 ? 'bg-warning-50 text-warning-800' : 'bg-neutral-100 text-neutral-700'
  // "Expired 3 days ago" for a warranty or contract, "3 days overdue" for the rest.
  const text =
    days >= 0
      ? tr('Due {when}', { when: dueText(days, undefined, tr) })
      : isExpiry(alert.alert_type)
        ? tr('Expired {when}', { when: dueText(days, alert.alert_type, tr) })
        : dueText(days, alert.alert_type, tr)
  return (
    <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${style}`}>
      {text}
    </span>
  )
}

/** What the alert is about and which item. Shared by the panel and the page. */
export function AlertSubject({ alert, onNavigate }: { alert: Alert; onNavigate?: () => void }) {
  const { tr, locale } = useTr()
  return (
    <div className="min-w-0">
      <div className="text-sm font-medium text-neutral-900">
        {alertTitle(alert.alert_type, daysUntil(alert.due_date), tr)} ·{' '}
        {formatDate(alert.due_date, locale)}
      </div>
      <Link
        to={`/inventory/${alert.item.id}`}
        onClick={onNavigate}
        className="block truncate text-sm text-primary-600 hover:underline"
      >
        {alert.item.name} ·{' '}
        <span className="font-mono" dir="ltr">
          {alert.item.asset_id}
        </span>
      </Link>
      <div className="truncate text-xs text-neutral-500">{alert.item.department.name}</div>
    </div>
  )
}
