import { Link } from 'react-router'

import { DOMAINS } from '@/features/areaChecks/api'
import { rate, useAreaDashboard } from '@/features/areaChecks/reports'

const MORE = 'shrink-0 text-xs font-medium text-primary-600 hover:underline'

/** Area checks at a glance, for those who review them. */
export function AreaChecksCard() {
  const { data } = useAreaDashboard(true)
  if (!data) return null
  const figures = [
    {
      label: 'Sent today',
      value: rate(data.today.rate),
      note:
        data.today.asked > 0
          ? `${data.today.submitted} of ${data.today.asked}${data.pending_today ? `, ${data.pending_today} still open` : ''}`
          : data.pending_today
            ? `${data.pending_today} still open`
            : 'No round has closed yet',
      to: '/area-checks/compliance',
      alarm: false,
    },
    {
      label: 'Open critical issues',
      value: data.open_critical,
      note: `${data.open_issues} open in all`,
      to: '/area-checks/issues?severity=critical',
      alarm: data.open_critical > 0,
    },
    {
      label: 'Overdue issues',
      value: data.overdue,
      note: 'past their due date',
      to: '/area-checks/issues?overdue=true',
      alarm: data.overdue > 0,
    },
    {
      label: 'Waiting for review',
      value: data.pending_flags,
      note: 'flags to confirm or reject',
      to: '/area-checks/review',
      alarm: false,
    },
  ]
  const most = Math.max(1, ...Object.values(data.by_domain))

  return (
    <section className="rounded-xl border border-neutral-200 bg-white">
      <header className="flex items-start justify-between gap-3 px-5 pt-4">
        <div>
          <h2 className="text-sm font-semibold text-neutral-900">Area checks</h2>
          <p className="mt-0.5 text-xs text-neutral-500">
            Today’s checks and the issues they have raised.
          </p>
        </div>
        <Link to="/area-checks/review" className={MORE}>
          Review queue
        </Link>
      </header>
      <div className="grid gap-5 px-5 pt-4 pb-5 lg:grid-cols-12">
        <ul className="grid grid-cols-2 gap-3 lg:col-span-6">
          {figures.map((figure) => (
            <li key={figure.label}>
              <Link
                to={figure.to}
                className={`block rounded-lg px-3 py-2 hover:ring-1 hover:ring-secondary-600 ${
                  figure.alarm ? 'bg-danger-50' : 'bg-neutral-50'
                }`}
              >
                <span className="block text-xs text-neutral-500">{figure.label}</span>
                <span
                  className={`block text-2xl font-semibold tabular-nums ${
                    figure.alarm ? 'text-danger-700' : 'text-neutral-900'
                  }`}
                >
                  {figure.value}
                </span>
                <span className="block text-xs text-neutral-500">{figure.note}</span>
              </Link>
            </li>
          ))}
        </ul>
        <div className="lg:col-span-3">
          <h3 className="text-xs font-medium text-neutral-500">Open issues by group</h3>
          <ul className="mt-2 space-y-2">
            {DOMAINS.map((domain) => {
              const count = data.by_domain[domain.value] ?? 0
              return (
                <li key={domain.value}>
                  <Link to={`/area-checks/issues?domain=${domain.value}`} className="block text-sm">
                    <span className="flex justify-between text-neutral-800">
                      {domain.label}
                      <span className="font-semibold tabular-nums">{count}</span>
                    </span>
                    <span className="mt-1 block h-1.5 overflow-hidden rounded-full bg-neutral-100">
                      <span
                        className="block h-full rounded-full bg-primary-600"
                        style={{ width: `${(count / most) * 100}%` }}
                      />
                    </span>
                  </Link>
                </li>
              )
            })}
          </ul>
        </div>
        <div className="lg:col-span-3">
          <h3 className="text-xs font-medium text-neutral-500">Keeps coming back (30 days)</h3>
          {data.top_recurring.length === 0 ? (
            <p className="mt-2 text-sm text-neutral-500">Nothing has recurred.</p>
          ) : (
            <ol className="mt-2 space-y-1.5 text-sm">
              {data.top_recurring.map((issue) => (
                <li key={issue.code} className="flex justify-between gap-2 text-neutral-800">
                  <span className="min-w-0 truncate">{issue.title}</span>
                  <span className="font-semibold tabular-nums">{issue.times}×</span>
                </li>
              ))}
            </ol>
          )}
        </div>
      </div>
    </section>
  )
}
