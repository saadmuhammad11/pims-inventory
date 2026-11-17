import type { ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'

import { BarList, ColumnChart } from '@/components/charts'
import { PageHeader } from '@/components/PageHeader'
import { ErrorNote, SelectField } from '@/components/ui'
import { ALERT_LABELS, alertTitle, dueText, type ItemRef } from '@/features/alerts/api'
import { useAuth } from '@/features/auth/useAuth'
import { useReadiness } from '@/features/health/useReadiness'
import {
  CONDITION_RUBRIC,
  formatDate,
  formatMoney,
  formatMoneyCompact,
  STATUS_LABELS,
  STATUS_STYLES,
} from '@/features/items/format'
import { type Dashboard, queryString, type ReportScope, useDashboard } from '@/features/reports/api'
import { useCategories, useDepartments } from '@/features/reference/api'
import { errorMessage } from '@/lib/api/client'

function Card({
  title,
  note,
  action,
  children,
  className = '',
}: {
  title: string
  note?: string
  action?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={`min-w-0 rounded-xl border border-slate-200 bg-white p-4 sm:p-5 ${className}`}>
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
          {note && <p className="mt-0.5 text-xs text-slate-500">{note}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  )
}

function Tile({ label, value, note, to }: { label: string; value: string; note?: string; to?: string }) {
  const body = (
    <>
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold tracking-tight text-slate-900 tabular-nums">
        {value}
      </div>
      {note && <div className="mt-0.5 text-xs text-slate-500">{note}</div>}
    </>
  )
  const style = 'block rounded-xl border border-slate-200 bg-white p-4'
  return to ? (
    <Link to={to} className={`${style} hover:border-emerald-600`}>
      {body}
    </Link>
  ) : (
    <div className={style}>{body}</div>
  )
}

const MORE = 'shrink-0 text-xs font-medium text-emerald-700 hover:underline'

function ItemLine({ item, children }: { item: ItemRef; children: ReactNode }) {
  return (
    <li className="flex items-start justify-between gap-3 py-2">
      <div className="min-w-0">
        <Link
          to={`/inventory/${item.id}`}
          className="block truncate text-sm font-medium text-slate-900 hover:underline"
        >
          {item.name}
        </Link>
        <div className="truncate text-xs text-slate-500">
          <span className="font-mono">{item.asset_id}</span> · {item.department.name}
        </div>
      </div>
      <div className="shrink-0 text-right text-sm">{children}</div>
    </li>
  )
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="text-sm text-slate-500">{children}</p>
}

const MONTH = new Intl.DateTimeFormat('en-GB', { month: 'short' })
const MONTH_LONG = new Intl.DateTimeFormat('en-GB', { month: 'long', year: 'numeric' })

function RepairsCard({ repairs }: { repairs: Dashboard['repairs'] }) {
  const columns = repairs.months.map((month) => {
    const date = new Date(`${month.month}-01T00:00:00`)
    return {
      key: month.month,
      label: MONTH.format(date),
      title: MONTH_LONG.format(date),
      value: Number(month.cost),
      detail: `${month.repairs} ${month.repairs === 1 ? 'repair' : 'repairs'}`,
    }
  })
  return (
    <Card
      title="Repair cost by month"
      note={`${formatMoney(repairs.total_cost)} on ${repairs.total_repairs.toLocaleString()} repairs in the last ${repairs.months.length} months`}
      className="lg:col-span-2"
    >
      {repairs.total_repairs === 0 ? (
        <Empty>No repairs were logged in this period.</Empty>
      ) : (
        <>
          <ColumnChart columns={columns} format={formatMoneyCompact} label="Repair cost by month" />
          <details className="mt-3 text-sm">
            <summary className="cursor-pointer text-xs font-medium text-emerald-700">
              Show the figures
            </summary>
            <table className="mt-2 w-full text-left text-sm">
              <thead className="text-xs text-slate-500">
                <tr>
                  <th className="py-1 font-medium">Month</th>
                  <th className="py-1 text-right font-medium">Repairs</th>
                  <th className="py-1 text-right font-medium">Cost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 tabular-nums">
                {columns.map((column) => (
                  <tr key={column.key}>
                    <td className="py-1 text-slate-700">{column.title}</td>
                    <td className="py-1 text-right text-slate-700">{column.detail.split(' ')[0]}</td>
                    <td className="py-1 text-right text-slate-900">
                      {formatMoney(String(column.value))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        </>
      )}
    </Card>
  )
}

function Leaders({
  title,
  note,
  rows,
  by,
}: {
  title: string
  note: string
  rows: Dashboard['repairs']['top_by_cost']
  by: 'cost' | 'count'
}) {
  return (
    <Card title={title} note={note}>
      {rows.length === 0 ? (
        <Empty>Nothing to show yet.</Empty>
      ) : (
        <ul className="divide-y divide-slate-100">
          {rows.slice(0, 5).map((row) => (
            <ItemLine key={row.item.id} item={row.item}>
              <div className="font-medium text-slate-900 tabular-nums">
                {by === 'cost' ? formatMoney(row.cost) : `${row.repairs} repairs`}
              </div>
              <div className="text-xs text-slate-500 tabular-nums">
                {by === 'cost' ? `${row.repairs} repairs` : formatMoney(row.cost)}
              </div>
            </ItemLine>
          ))}
        </ul>
      )}
    </Card>
  )
}

function DueCard({ data, scope }: { data: Dashboard; scope: string }) {
  const cell = 'px-2 py-2 text-right tabular-nums'
  return (
    <Card
      title="Coming due"
      note="Items in service. The 30 / 60 / 90 day columns are cumulative."
      action={
        <Link to="/alerts" className={MORE}>
          Alerts
        </Link>
      }
      className="lg:col-span-2"
    >
      <div className="grid gap-5 lg:grid-cols-2">
        <table className="w-full self-start text-left text-sm">
          <thead className="text-xs text-slate-500">
            <tr>
              <th className="py-2 font-medium" />
              <th className={`${cell} font-medium`}>Overdue</th>
              <th className={`${cell} font-medium`}>30 days</th>
              <th className={`${cell} font-medium`}>60 days</th>
              <th className={`${cell} pr-0 font-medium`}>90 days</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {data.due.map((row) => (
              <tr key={row.alert_type}>
                <th className="py-2 pr-2 font-medium text-slate-700">
                  {row.alert_type === 'warranty_expiry' ? (
                    <Link
                      to={`/inventory?warranty_expiring_days=90${scope && `&${scope.slice(1)}`}`}
                      className="hover:underline"
                    >
                      {ALERT_LABELS[row.alert_type]}
                    </Link>
                  ) : (
                    ALERT_LABELS[row.alert_type]
                  )}
                </th>
                <td className={cell}>
                  {row.overdue > 0 ? (
                    <span className="rounded bg-red-50 px-1.5 py-0.5 font-semibold text-red-700">
                      {row.overdue}
                    </span>
                  ) : (
                    <span className="text-slate-400">0</span>
                  )}
                </td>
                {[row.within_30, row.within_60, row.within_90].map((count, index) => (
                  <td
                    key={index}
                    className={`${cell} ${index === 2 ? 'pr-0' : ''} ${
                      count ? 'font-medium text-slate-900' : 'text-slate-400'
                    }`}
                  >
                    {count}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>

        <div>
          <h3 className="text-xs font-medium text-slate-500">Most urgent</h3>
          {data.due_items.length === 0 ? (
            <Empty>Nothing is due in the next 90 days.</Empty>
          ) : (
            <ul className="divide-y divide-slate-100">
              {data.due_items.slice(0, 6).map((row) => (
                <ItemLine key={`${row.item.id}-${row.alert_type}`} item={row.item}>
                  <div className="text-slate-700">{alertTitle(row.alert_type, row.days_left)}</div>
                  <div
                    className={`text-xs ${row.days_left < 0 ? 'font-semibold text-red-700' : 'text-slate-500'}`}
                  >
                    {formatDate(row.due_date)} · {dueText(row.days_left, row.alert_type)}
                  </div>
                </ItemLine>
              ))}
            </ul>
          )}
        </div>
      </div>
    </Card>
  )
}

function AdminDashboard() {
  const [params, setParams] = useSearchParams()
  const scope: ReportScope = {
    department_id: params.get('department_id') ?? undefined,
    category_id: params.get('category_id') ?? undefined,
  }
  const { data: departments } = useDepartments()
  const { data: categories } = useCategories()
  const { data, isPending, isError, error, isPlaceholderData } = useDashboard(scope)
  const scopeQuery = queryString({ ...scope })
  const inventory = (extra: Record<string, string>) =>
    `/inventory${queryString({ ...scope, ...extra })}`

  function setScope(key: keyof ReportScope, value: string) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (value) next.set(key, value)
        else next.delete(key)
        return next
      },
      { replace: true },
    )
  }

  const dueSoon = data?.due.reduce((sum, row) => sum + row.within_30, 0) ?? 0
  const overdue = data?.due.reduce((sum, row) => sum + row.overdue, 0) ?? 0
  const rated = data?.condition.bands.reduce((sum, band) => sum + band.count, 0) ?? 0

  return (
    <>
      <PageHeader title="Dashboard" description="Hospital asset inventory at a glance." />

      {/* One filter row above everything it scopes. */}
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:max-w-2xl">
        <SelectField
          label="Department"
          value={scope.department_id ?? ''}
          onChange={(e) => setScope('department_id', e.target.value)}
        >
          <option value="">All departments</option>
          {departments?.map((department) => (
            <option key={department.id} value={department.id}>
              {department.name}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Category"
          value={scope.category_id ?? ''}
          onChange={(e) => setScope('category_id', e.target.value)}
        >
          <option value="">All categories</option>
          {categories?.map((category) => (
            <option key={category.id} value={category.id}>
              {category.name}
            </option>
          ))}
        </SelectField>
      </div>

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-slate-500">Loading…</p>}

      {data && (
        <div className={`space-y-4 ${isPlaceholderData ? 'opacity-60' : ''}`}>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Tile
              label="Items on record"
              value={data.total_items.toLocaleString()}
              note={`${data.in_service_items.toLocaleString()} in service`}
              to={inventory({})}
            />
            <Tile
              label="Repair cost, 12 months"
              value={formatMoneyCompact(Number(data.repairs.total_cost))}
              note={`${data.repairs.total_repairs.toLocaleString()} repairs`}
            />
            <Tile
              label="Due within 30 days"
              value={dueSoon.toLocaleString()}
              note={overdue > 0 ? `plus ${overdue.toLocaleString()} overdue` : 'nothing overdue'}
              to="/alerts"
            />
            <Tile
              label="Replacement candidates"
              value={data.replacement.total.toLocaleString()}
              note="poor condition or repaired often"
            />
          </div>

          <Card title="By status">
            <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
              {data.by_status.map((row) => (
                <li key={row.status}>
                  <Link
                    to={inventory({ status: row.status })}
                    className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 px-3 py-2 hover:border-emerald-600"
                  >
                    <span
                      className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLES[row.status]}`}
                    >
                      {STATUS_LABELS[row.status]}
                    </span>
                    <span className="text-base font-semibold text-slate-900 tabular-nums">
                      {row.count.toLocaleString()}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </Card>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="By category">
              <BarList
                emptyText="No items yet."
                rows={data.by_category.map((row) => ({
                  key: row.category.id,
                  value: row.count,
                  label: (
                    <Link
                      to={inventory({ category_id: String(row.category.id) })}
                      className="hover:underline"
                    >
                      {row.category.name}
                    </Link>
                  ),
                }))}
              />
            </Card>
            <Card title="By department">
              <BarList
                emptyText="No items yet."
                rows={data.by_department.map((row) => ({
                  key: row.department.id,
                  value: row.count,
                  label: (
                    <Link
                      to={inventory({ department_id: String(row.department.id) })}
                      className="hover:underline"
                    >
                      {row.department.name}
                    </Link>
                  ),
                }))}
              />
            </Card>

            <Card title="Condition" note="Items in service, by condition rating (10 = new).">
              <BarList
                emptyText="No items yet."
                rows={[
                  ...data.condition.bands.map((band) => {
                    const rubric = CONDITION_RUBRIC.find((entry) => entry.min === band.min)
                    return {
                      key: band.min,
                      value: band.count,
                      color: rubric?.style,
                      note: rated ? `${Math.round((band.count / rated) * 100)}%` : undefined,
                      label: (
                        <Link
                          to={inventory({
                            condition_min: String(band.min),
                            condition_max: String(band.max),
                          })}
                          className="hover:underline"
                        >
                          <span className="font-medium text-slate-900">
                            {rubric?.label ?? `${band.min}–${band.max}`}
                          </span>{' '}
                          {rubric?.description}
                        </Link>
                      ),
                    }
                  }),
                  {
                    key: 'unrated',
                    value: data.condition.unrated,
                    color: 'bg-slate-400',
                    label: 'Not rated',
                  },
                ]}
              />
            </Card>

            <Card
              title="Replacement candidates"
              note={`In service and rated ${data.replacement.condition_max} or lower, or repaired ${data.replacement.repair_threshold}+ times in ${data.replacement.repair_window_months} months.`}
              action={
                <Link to={inventory({ replacement_candidate: 'true' })} className={MORE}>
                  Repaired often
                </Link>
              }
            >
              {data.replacement.items.length === 0 ? (
                <Empty>No items are flagged.</Empty>
              ) : (
                <>
                  <ul className="divide-y divide-slate-100">
                    {data.replacement.items.slice(0, 6).map((row) => (
                      <ItemLine key={row.item.id} item={row.item}>
                        <div className="text-slate-700 tabular-nums">
                          {row.condition_rating === null
                            ? 'Not rated'
                            : `Condition ${row.condition_rating}`}
                        </div>
                        <div className="text-xs text-slate-500 tabular-nums">
                          {row.recent_repairs} recent {row.recent_repairs === 1 ? 'repair' : 'repairs'}
                        </div>
                      </ItemLine>
                    ))}
                  </ul>
                  {data.replacement.total > 6 && (
                    <p className="mt-2 text-xs text-slate-500">
                      Showing 6 of {data.replacement.total.toLocaleString()}, worst first.
                    </p>
                  )}
                </>
              )}
            </Card>

            <DueCard data={data} scope={scopeQuery} />
            <RepairsCard repairs={data.repairs} />

            <Leaders
              title="Highest repair cost"
              note="Last 12 months."
              rows={data.repairs.top_by_cost}
              by="cost"
            />
            <Leaders
              title="Repaired most often"
              note="Last 12 months."
              rows={data.repairs.top_by_count}
              by="count"
            />

            <Card
              title="Recently added"
              action={
                <Link to={inventory({})} className={MORE}>
                  Inventory
                </Link>
              }
              className="lg:col-span-2"
            >
              {data.recent_items.length === 0 ? (
                <Empty>No items yet.</Empty>
              ) : (
                <ul className="grid gap-x-8 divide-y divide-slate-100 lg:grid-cols-2 lg:divide-y-0">
                  {data.recent_items.slice(0, 8).map((item) => (
                    <ItemLine key={item.id} item={item}>
                      <div className="text-slate-700">{item.category.name}</div>
                      <div className="text-xs text-slate-500">{formatDate(item.created_at)}</div>
                    </ItemLine>
                  ))}
                </ul>
              )}
            </Card>
          </div>

          <p className="text-xs text-slate-500">
            Deleted items are never counted. Figures as of {formatDate(data.generated_at)}.{' '}
            <Link to={`/admin/reports${scopeQuery}`} className="font-medium text-emerald-700 hover:underline">
              Export or print reports
            </Link>
          </p>
        </div>
      )}
    </>
  )
}

function StatusRow({ label, state }: { label: string; state: 'ok' | 'down' | 'checking' }) {
  const styles = {
    ok: { dot: 'bg-emerald-500', text: 'text-emerald-700', label: 'Online' },
    down: { dot: 'bg-red-500', text: 'text-red-700', label: 'Unavailable' },
    checking: { dot: 'bg-slate-300', text: 'text-slate-500', label: 'Checking…' },
  }[state]

  return (
    <div className="flex items-center justify-between py-3">
      <span className="text-sm text-slate-700">{label}</span>
      <span className={`flex items-center gap-2 text-sm font-medium ${styles.text}`}>
        <span className={`size-2 rounded-full ${styles.dot}`} />
        {styles.label}
      </span>
    </div>
  )
}

/** What staff see: shortcuts and whether the system is up. */
function StaffDashboard() {
  const { can } = useAuth()
  const { data, isPending, isError } = useReadiness()
  const api = isPending ? 'checking' : isError ? 'down' : 'ok'
  const database = isPending ? 'checking' : data?.database === 'ok' ? 'ok' : 'down'
  const link =
    'rounded-xl border border-slate-200 bg-white p-5 text-sm font-medium text-slate-900 hover:border-emerald-600'

  return (
    <>
      <PageHeader title="Dashboard" description="Hospital asset inventory." />
      <div className="grid gap-4 md:grid-cols-2">
        {can('items:create') && (
          <Link to="/inventory/new" className={link}>
            Add an item
            <span className="mt-1 block font-normal text-slate-600">
              Photograph it and fill in the details.
            </span>
          </Link>
        )}
        {can('inventory:view') && (
          <Link to="/inventory" className={link}>
            Search the inventory
            <span className="mt-1 block font-normal text-slate-600">
              By asset ID, serial number, make or name.
            </span>
          </Link>
        )}
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="text-sm font-semibold text-slate-900">System status</h2>
          <div className="mt-2 divide-y divide-slate-100" aria-live="polite">
            <StatusRow label="API" state={api} />
            <StatusRow label="Database" state={database} />
          </div>
        </section>
      </div>
    </>
  )
}

export function DashboardPage() {
  const { can } = useAuth()
  return can('reports:view') ? <AdminDashboard /> : <StaffDashboard />
}
