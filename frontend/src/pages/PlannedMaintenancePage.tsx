import { Link } from 'react-router'

import { placeLabel } from '@/features/reference/api'
import { PageHeader } from '@/components/PageHeader'
import { ErrorNote, TextField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { formatDate } from '@/features/items/format'
import { type PmComplianceRow, usePmCompliance, usePmDue } from '@/features/pm/api'
import { PmStatusPill } from '@/features/pm/components'
import { ScopeFields, TD, TH, Tile, useParamState } from '@/features/reports/planningUi'
import { errorMessage } from '@/lib/api/client'
import { msg, useTr } from '@/lib/i18n/tr'

const FILTERS = [
  ['', msg('Overdue and due soon')],
  ['overdue', msg('Overdue')],
  ['due_soon', msg('Due soon')],
] as const

export function PlannedMaintenancePage() {
  const { tr, locale } = useTr()
  const { can } = useAuth()
  const admin = can('reports:view')
  const [params, set] = useParamState()
  const scope = {
    department_id: params.get('department_id') ?? undefined,
    category_id: params.get('category_id') ?? undefined,
  }
  const status = params.get('status') ?? ''
  const due = usePmDue({ ...scope, status: status || undefined })
  const compliance = usePmCompliance(
    {
      ...scope,
      date_from: params.get('date_from') ?? undefined,
      date_to: params.get('date_to') ?? undefined,
    },
    admin,
  )

  function when(days: number): string {
    if (days === 0) return tr('Due today')
    if (days < 0)
      return days === -1 ? tr('1 day overdue') : tr('{count} days overdue', { count: -days })
    return days === 1 ? tr('In 1 day') : tr('In {count} days', { count: days })
  }

  return (
    <>
      <PageHeader
        title={tr('Planned maintenance')}
        description={tr(
          'Scheduled service, calibration and checks set for each category: what is overdue and what is coming up.',
        )}
      />

      <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label={tr('Show')}>
        {FILTERS.map(([value, label]) => (
          <button
            key={value}
            type="button"
            aria-pressed={status === value}
            onClick={() => set('status', value)}
            className={`rounded-full border px-3 py-1.5 text-sm ${
              status === value
                ? 'border-secondary-600 bg-secondary-50 text-secondary-800'
                : 'border-neutral-300 bg-white text-neutral-700'
            }`}
          >
            {tr(label)}
          </button>
        ))}
      </div>
      {admin && (
        <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:max-w-2xl">
          <ScopeFields params={params} set={set} />
        </div>
      )}

      {due.isError && <ErrorNote>{errorMessage(due.error)}</ErrorNote>}
      {due.data && due.data.items.length === 0 && (
        <p className="rounded-xl border border-dashed border-neutral-300 bg-white p-6 text-center text-sm text-neutral-600">
          {tr('Nothing is overdue or due soon.')}{' '}
          {admin && (
            <Link to="/admin/categories" className="font-medium text-primary-600 hover:underline">
              {tr('Set maintenance schedules in Categories & fields.')}
            </Link>
          )}
        </p>
      )}
      {due.data && due.data.items.length > 0 && (
        <ul className="mb-6 space-y-2">
          {due.data.items.map((row) => (
            <li
              key={`${row.item.id}-${row.task_id}`}
              className={`rounded-xl border border-s-4 border-neutral-200 bg-white p-3 ${
                row.status === 'overdue' ? 'border-s-danger-500' : 'border-s-warning-500'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Link
                  to={`/inventory/${row.item.id}`}
                  className="font-medium text-primary-700 hover:underline"
                >
                  {row.item.name}
                </Link>
                <PmStatusPill status={row.status} />
              </div>
              <div className="mt-0.5 text-sm text-neutral-800">
                {row.task_name} · {when(row.days_left)} ({formatDate(row.next_due_on, locale)})
              </div>
              <div className="text-xs text-neutral-500">
                <span dir="ltr" className="font-mono">
                  {row.item.asset_id}
                </span>{' '}
                · {row.item.department}
                {` · ${placeLabel(row.item.location, tr)}`} ·{' '}
                {row.last_done_on
                  ? tr('last done {date}', { date: formatDate(row.last_done_on, locale) })
                  : tr('never recorded')}
              </div>
            </li>
          ))}
        </ul>
      )}
      {due.data && due.data.total > due.data.items.length && (
        <p className="mb-6 text-xs text-neutral-500">
          {tr('Showing {shown} of {total}. Narrow the list with the filters.', {
            shown: due.data.items.length,
            total: due.data.total,
          })}
        </p>
      )}

      {admin && (
        <section className="mt-8">
          <h2 className="mb-1 text-base font-semibold text-neutral-900">{tr('Compliance')}</h2>
          <p className="mb-3 text-sm text-neutral-600">
            {tr(
              'Tasks done on time (within {days} days of the due date), done late, and overdue now.',
              { days: compliance.data?.grace_days ?? 7 },
            )}
          </p>
          <div className="mb-4 grid grid-cols-2 gap-3 sm:max-w-md">
            <TextField
              label={tr('From')}
              type="date"
              value={params.get('date_from') ?? ''}
              onChange={(e) => set('date_from', e.target.value)}
              hint={tr('Empty: 12 months ago.')}
            />
            <TextField
              label={tr('To')}
              type="date"
              value={params.get('date_to') ?? ''}
              onChange={(e) => set('date_to', e.target.value)}
              hint={tr('Empty: today.')}
            />
          </div>
          {compliance.isError && <ErrorNote>{errorMessage(compliance.error)}</ErrorNote>}
          {compliance.data && (
            <>
              <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Tile
                  label={tr('Compliance')}
                  value={
                    compliance.data.totals.compliance_percent === null
                      ? '—'
                      : `${compliance.data.totals.compliance_percent.toFixed(1)}%`
                  }
                />
                <Tile label={tr('Done on time')} value={String(compliance.data.totals.on_time)} />
                <Tile label={tr('Done late')} value={String(compliance.data.totals.late)} />
                <Tile label={tr('Overdue now')} value={String(compliance.data.totals.overdue_now)} />
              </div>
              <ComplianceTable title={tr('By category')} rows={compliance.data.by_category} />
              <ComplianceTable title={tr('By department')} rows={compliance.data.by_department} />
            </>
          )}
        </section>
      )}
    </>
  )
}

function ComplianceTable({ title, rows }: { title: string; rows: PmComplianceRow[] }) {
  const { tr } = useTr()
  if (rows.length === 0) return null
  return (
    <div className="mb-4">
      <h3 className="mb-2 text-sm font-semibold text-neutral-800">{title}</h3>
      <div className="overflow-x-auto rounded-xl border border-neutral-200 bg-white">
        <table className="min-w-full divide-y divide-neutral-200">
          <thead className="bg-neutral-50">
            <tr>
              <th className={TH}>{tr('Name')}</th>
              <th className={`${TH} text-end`}>{tr('Done on time')}</th>
              <th className={`${TH} text-end`}>{tr('Done late')}</th>
              <th className={`${TH} text-end`}>{tr('Overdue now')}</th>
              <th className={`${TH} text-end`}>{tr('Compliance')}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-neutral-100">
            {rows.map((row) => (
              <tr key={row.name}>
                <td className={`${TD} font-medium`}>{row.name}</td>
                <td className={`${TD} text-end tabular-nums`}>{row.on_time}</td>
                <td className={`${TD} text-end tabular-nums`}>{row.late}</td>
                <td className={`${TD} text-end tabular-nums`}>{row.overdue_now}</td>
                <td className={`${TD} text-end tabular-nums`}>
                  {row.compliance_percent === null ? '—' : `${row.compliance_percent.toFixed(1)}%`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
