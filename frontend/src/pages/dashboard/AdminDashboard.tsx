import { AreaChecksCard } from '@/pages/dashboard/AreaChecksCard'
import { type ReactNode, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'

import { AuthImage } from '@/components/AuthImage'
import {
  AreaChart,
  Donut,
  type DonutSlice,
  HeatStrip,
  RankedBars,
  useCountUp,
} from '@/components/dashboardCharts'
import { ErrorNote } from '@/components/ui'
import { alertTitle, dueText } from '@/features/alerts/api'
import { useAuth } from '@/features/auth/useAuth'
import { formatDate, formatMoney, formatMoneyCompact, STATUS_LABELS } from '@/features/items/format'
import type { ItemStatus } from '@/features/items/types'
import { useCategories, useDepartments } from '@/features/reference/api'
import { type Dashboard, queryString, type ReportScope, useDashboard } from '@/features/reports/api'
import { errorMessage } from '@/lib/api/client'

const LONG_DATE = new Intl.DateTimeFormat('en-GB', {
  weekday: 'long',
  day: 'numeric',
  month: 'long',
  year: 'numeric',
})
const MONTH = new Intl.DateTimeFormat('en-GB', { month: 'short' })
const MONTH_LONG = new Intl.DateTimeFormat('en-GB', { month: 'long', year: 'numeric' })

// Status colours carry meaning; they are the semantic tokens, never brand ones.
const STATUS_COLOURS: Record<ItemStatus, { stroke: string; dot: string }> = {
  in_use: { stroke: 'stroke-success-500', dot: 'bg-success-500' },
  in_store: { stroke: 'stroke-info-500', dot: 'bg-info-500' },
  under_repair: { stroke: 'stroke-warning-500', dot: 'bg-warning-500' },
  condemned: { stroke: 'stroke-danger-500', dot: 'bg-danger-500' },
  disposed: { stroke: 'stroke-neutral-500', dot: 'bg-neutral-500' },
}

/** "Dr Imran Qureshi" -> "Dr Imran": a title alone is not a name. */
function firstName(fullName: string): string {
  const words = fullName.trim().split(/\s+/)
  return /^(dr|prof|mr|mrs|ms|miss)\.?$/i.test(words[0]) && words[1] ? `${words[0]} ${words[1]}` : words[0]
}

function greeting(now = new Date()): string {
  const hour = now.getHours()
  return hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
}

// --- hero ---------------------------------------------------------------------------

/** "up 6 since 31 Oct". `worseWhenUp` colours a rise as a warning (repairs). */
function Change({
  now,
  before,
  since,
  worseWhenUp = false,
}: {
  now: number
  before: number | undefined
  since: string | undefined
  worseWhenUp?: boolean
}) {
  if (before === undefined || !since) return <span className="text-primary-300">No earlier figure</span>
  const difference = now - before
  if (difference === 0) return <span className="text-primary-200">No change since {since}</span>
  const up = difference > 0
  return (
    <span className={up && worseWhenUp ? 'text-warning-300' : 'text-accent'}>
      <span aria-hidden="true">{up ? '↑' : '↓'}</span>{' '}
      <span className="sr-only">{up ? 'up' : 'down'}</span>
      {Math.abs(difference).toLocaleString()} since {since}
    </span>
  )
}

function Figure({
  label,
  value,
  to,
  children,
}: {
  label: string
  value: number
  to: string
  children: ReactNode
}) {
  const shown = useCountUp(value)
  return (
    <Link
      to={to}
      className="group block rounded-xl px-3 py-3 outline-offset-2 hover:bg-primary-700/60 focus-visible:outline-2 focus-visible:outline-accent sm:px-4"
    >
      <div className="text-xs font-medium tracking-wide text-primary-200 uppercase">{label}</div>
      <div className="mt-1 text-4xl leading-none font-semibold text-white tabular-nums sm:text-5xl">
        {shown.toLocaleString()}
      </div>
      <div className="mt-2 text-xs">{children}</div>
    </Link>
  )
}

const HERO_SELECT =
  'w-full min-w-0 rounded-lg border border-primary-600 bg-primary-900 px-3 py-2 text-sm text-white focus:border-accent focus:outline-2 focus:outline-accent/40'

// --- cards --------------------------------------------------------------------------

function Card({
  title,
  description,
  action,
  className = '',
  id,
  children,
}: {
  title: string
  description: string
  action?: ReactNode
  className?: string
  id?: string
  children: ReactNode
}) {
  return (
    <section id={id} className={`flex flex-col rounded-xl border border-neutral-200 bg-white ${className}`}>
      <header className="flex items-start justify-between gap-3 px-5 pt-4">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-neutral-900">{title}</h2>
          <p className="mt-0.5 text-xs text-neutral-500">{description}</p>
        </div>
        {action}
      </header>
      <div className="flex-1 px-5 pt-4 pb-5">{children}</div>
    </section>
  )
}

const MORE = 'shrink-0 text-xs font-medium text-primary-600 hover:underline'

function Empty({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-lg border border-dashed border-neutral-300 px-4 py-6 text-center text-sm text-neutral-500">
      {children}
    </p>
  )
}

/** A small coloured badge: red 1-3, amber 4-6, green 7-10. */
function ConditionBadge({ rating }: { rating: number | null }) {
  if (rating === null) return <span className="text-xs text-neutral-400">Not rated</span>
  const style =
    rating >= 7
      ? 'bg-success-50 text-success-800'
      : rating >= 4
        ? 'bg-warning-100 text-warning-900'
        : 'bg-danger-50 text-danger-700'
  return (
    <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-semibold tabular-nums ${style}`}>
      {rating}/10
    </span>
  )
}

function StatusCard({ data, inventory }: { data: Dashboard; inventory: (extra: Record<string, string>) => string }) {
  const [highlight, setHighlight] = useState<string | null>(null)
  const slices: DonutSlice[] = data.by_status.map((row) => ({
    key: row.status,
    label: STATUS_LABELS[row.status],
    value: row.count,
    ...STATUS_COLOURS[row.status],
  }))
  return (
    <Card title="Assets by status" description="Where every item on record stands today.">
      {data.total_items === 0 ? (
        <Empty>No items yet. Register the first one from Add item.</Empty>
      ) : (
        <div className="flex flex-col items-center gap-5 sm:flex-row">
          <Donut slices={slices} total={data.total_items} caption="assets" highlight={highlight} />
          <ul className="w-full min-w-0 flex-1 divide-y divide-neutral-100" onPointerLeave={() => setHighlight(null)}>
            {slices.map((slice) => (
              <li key={slice.key}>
                <Link
                  to={inventory({ status: slice.key })}
                  onPointerEnter={() => setHighlight(slice.key)}
                  onFocus={() => setHighlight(slice.key)}
                  onBlur={() => setHighlight(null)}
                  className="flex items-center gap-2.5 py-1.5 text-sm hover:bg-neutral-50"
                >
                  <span className={`size-2.5 shrink-0 rounded-full ${slice.dot}`} />
                  <span className="flex-1 text-neutral-700">{slice.label}</span>
                  <span className="font-semibold text-neutral-900 tabular-nums">{slice.value.toLocaleString()}</span>
                  <span className="w-10 text-right text-xs text-neutral-500 tabular-nums">
                    {Math.round((slice.value / data.total_items) * 100)}%
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  )
}

function ConditionCard({ data, inventory }: { data: Dashboard; inventory: (extra: Record<string, string>) => string }) {
  const navigate = useNavigate()
  const { by_rating, average, unrated } = data.condition
  const rated = by_rating.reduce((sum, row) => sum + row.count, 0)
  return (
    <Card title="Condition overview" description="Items in service by condition rating, worst to best.">
      {rated === 0 ? (
        <Empty>No items have a condition rating yet. Rate them when registering.</Empty>
      ) : (
        <>
          <HeatStrip
            ratings={by_rating}
            onPick={(rating) =>
              navigate(inventory({ condition_min: String(rating), condition_max: String(rating) }))
            }
          />
          <div className="mt-3 flex items-end justify-between gap-4 border-t border-neutral-100 pt-3">
            <div>
              <div className="text-xs text-neutral-500">Average condition</div>
              <div className="text-2xl font-semibold text-neutral-900 tabular-nums">
                {average?.toFixed(1)}
                <span className="text-sm font-normal text-neutral-500"> / 10</span>
              </div>
            </div>
            <p className="text-right text-xs text-neutral-500">
              {rated.toLocaleString()} rated
              {unrated > 0 && (
                <>
                  {' · '}
                  <span className="text-neutral-700">{unrated.toLocaleString()} not rated</span>
                </>
              )}
            </p>
          </div>
        </>
      )}
    </Card>
  )
}

/** Enough rows to act on; the Alerts page has the rest. */
const ATTENTION_ROWS = 7

function AttentionCard({
  data,
  waiting,
  alertsPage,
}: {
  data: Dashboard
  waiting: number
  /** The Alerts page is the administration's; others just get the list. */
  alertsPage: boolean
}) {
  const edge = (days: number) =>
    days < 0 ? 'border-l-danger-500' : days <= 30 ? 'border-l-warning-500' : 'border-l-info-500'
  const when = (days: number) =>
    days < 0 ? 'text-danger-700' : days <= 30 ? 'text-warning-800' : 'text-info-700'
  return (
    <Card
      id="attention"
      title="Needs attention"
      description="Warranty, calibration, maintenance contract and service dates, most urgent first."
      action={
        alertsPage ? (
          <Link to="/alerts" className={MORE}>
            All alerts
          </Link>
        ) : undefined
      }
      className="lg:row-span-2"
    >
      {data.due_items.length === 0 ? (
        <Empty>Nothing is due in the next 90 days.</Empty>
      ) : (
        <>
          <ul className="space-y-2">
            {data.due_items.slice(0, ATTENTION_ROWS).map((due) => (
              <li key={`${due.item.id}-${due.alert_type}-${due.due_date}`}>
                <Link
                  to={`/inventory/${due.item.id}`}
                  className={`grid gap-x-3 gap-y-1 rounded-lg border border-l-4 border-neutral-200 py-2 pr-3 pl-3 hover:bg-neutral-50 sm:grid-cols-[1fr_auto] ${edge(due.days_left)}`}
                >
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium text-neutral-900">{due.item.name}</span>
                    <span className="block truncate text-xs text-neutral-500">
                      <span className="font-mono">{due.item.asset_id}</span> · {due.item.department.name}
                    </span>
                  </span>
                  <span className="flex flex-wrap items-baseline gap-x-2 sm:block sm:text-right">
                    <span className={`block text-sm font-semibold ${when(due.days_left)}`}>
                      {dueText(due.days_left, due.alert_type)}
                    </span>
                    <span className="block text-xs text-neutral-500">
                      {alertTitle(due.alert_type, due.days_left)} · {formatDate(due.due_date)}
                    </span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
          <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-neutral-500">
            {waiting > ATTENTION_ROWS &&
              (alertsPage ? (
                <Link to="/alerts" className="mr-auto font-medium text-primary-600 hover:underline">
                  {(waiting - ATTENTION_ROWS).toLocaleString()} more in Alerts
                </Link>
              ) : (
                <span className="mr-auto">{(waiting - ATTENTION_ROWS).toLocaleString()} more due</span>
              ))}
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-1 rounded bg-danger-500" /> Overdue
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-1 rounded bg-warning-500" /> Within 30 days
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-1 rounded bg-info-500" /> Within 90 days
            </span>
          </p>
        </>
      )}
    </Card>
  )
}

function RepairCostCard({ repairs }: { repairs: Dashboard['repairs'] }) {
  const points = repairs.months.map((row) => {
    const date = new Date(`${row.month}-01T00:00:00`)
    return {
      key: row.month,
      label: MONTH.format(date),
      title: MONTH_LONG.format(date),
      value: Number(row.cost),
      detail: `${row.repairs} ${row.repairs === 1 ? 'repair' : 'repairs'}`,
    }
  })
  return (
    <Card
      title="Repair cost over time"
      description="What repairs cost each month, last 12 months."
      action={
        repairs.total_repairs > 0 ? (
          <div className="shrink-0 text-right whitespace-nowrap">
            <div className="text-sm font-semibold text-neutral-900">{formatMoneyCompact(Number(repairs.total_cost))}</div>
            <div className="text-xs text-neutral-500">{repairs.total_repairs.toLocaleString()} repairs</div>
          </div>
        ) : undefined
      }
    >
      {repairs.total_repairs === 0 ? (
        <Empty>No repairs logged yet. Use Log repair on an item when something breaks.</Empty>
      ) : (
        <AreaChart points={points} format={(value) => formatMoney(String(value))} formatAxis={(value) => formatMoneyCompact(value).replace('PKR ', '')} />
      )}
    </Card>
  )
}

interface WatchRow {
  item: Dashboard['repairs']['top_by_cost'][number]['item']
  repairs: number
  cost: number
  condition: number | null
  reasons: string[]
}

/** Costliest repairs and replacement candidates, merged into one list by item. */
function watchList(data: Dashboard): WatchRow[] {
  const rows = new Map<number, WatchRow>()
  for (const leader of [...data.repairs.top_by_cost, ...data.repairs.top_by_count]) {
    rows.set(leader.item.id, {
      item: leader.item,
      repairs: leader.repairs,
      cost: Number(leader.cost),
      condition: leader.condition_rating,
      reasons: [],
    })
  }
  for (const candidate of data.replacement.items) {
    const row = rows.get(candidate.item.id) ?? {
      item: candidate.item,
      repairs: candidate.recent_repairs,
      cost: Number.NaN, // not among the costliest: the figure is not in this report
      condition: candidate.condition_rating,
      reasons: [],
    }
    row.reasons = candidate.reasons.map((reason) => (reason === 'frequent_repairs' ? 'Repaired often' : 'Poor condition'))
    rows.set(candidate.item.id, row)
  }
  return [...rows.values()]
    .sort((a, b) => (b.cost || 0) - (a.cost || 0) || b.repairs - a.repairs)
    .slice(0, 8)
}

function WatchCard({ data }: { data: Dashboard }) {
  const rows = watchList(data)
  return (
    <Card
      id="replacement"
      title="Costly repairs and replacement candidates"
      description={`Items costing the most to keep running, and the ${data.replacement.total} flagged for replacement.`}
    >
      {rows.length === 0 ? (
        <Empty>No repairs logged and nothing flagged for replacement yet.</Empty>
      ) : (
        <div className="-mx-5 overflow-x-auto">
          <table className="w-full min-w-[34rem] text-left text-sm">
            <thead>
              <tr className="border-y border-neutral-200 bg-neutral-50 text-xs text-neutral-500">
                <th className="py-2 pr-3 pl-5 font-medium">Item</th>
                <th className="px-3 py-2 font-medium">Department</th>
                <th className="px-3 py-2 text-right font-medium">Repairs</th>
                <th className="px-3 py-2 text-right font-medium">Repair cost</th>
                <th className="px-3 py-2 font-medium">Condition</th>
                <th className="py-2 pr-5 pl-3 font-medium">Flag</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {rows.map((row) => (
                <tr key={row.item.id} className="hover:bg-neutral-50">
                  <td className="min-w-44 py-2 pr-3 pl-5">
                    <Link to={`/inventory/${row.item.id}`} className="font-medium text-neutral-900 hover:underline">
                      {row.item.name}
                    </Link>
                    <div className="font-mono text-xs text-neutral-500">{row.item.asset_id}</div>
                  </td>
                  <td className="px-3 py-2 text-neutral-700">{row.item.department.name}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{row.repairs}</td>
                  <td className="px-3 py-2 text-right tabular-nums">
                    {Number.isNaN(row.cost) ? '–' : formatMoney(String(row.cost))}
                  </td>
                  <td className="px-3 py-2">
                    <ConditionBadge rating={row.condition} />
                  </td>
                  <td className="py-2 pr-5 pl-3">
                    {row.reasons.length > 0 ? (
                      <span className="rounded-full bg-attention-100 px-2 py-0.5 text-xs font-medium whitespace-nowrap text-attention-800">
                        {row.reasons.join(' · ')}
                      </span>
                    ) : (
                      <span className="text-xs text-neutral-400">–</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

function RecentCard({ data, to }: { data: Dashboard; to: string }) {
  return (
    <Card
      title="Recently added"
      description="The newest items on record."
      action={
        <Link to={to} className={MORE}>
          Inventory
        </Link>
      }
    >
      {data.recent_items.length === 0 ? (
        <Empty>No items yet. Register the first one from Add item.</Empty>
      ) : (
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {data.recent_items.slice(0, 6).map((item) => (
            <li key={item.id}>
              <Link to={`/inventory/${item.id}`} className="group block">
                <div className="aspect-[4/3] overflow-hidden rounded-lg border border-neutral-200 bg-primary-50">
                  {item.primary_photo_id ? (
                    <AuthImage
                      path={`/photos/${item.primary_photo_id}/thumbnail`}
                      alt=""
                      className="size-full object-cover"
                    />
                  ) : (
                    <div className="flex size-full flex-col items-center justify-center text-primary-400">
                      <span className="text-lg font-semibold">{item.category.code}</span>
                      <span className="text-[11px]">No photo yet</span>
                    </div>
                  )}
                </div>
                <div className="mt-1.5 truncate text-sm font-medium text-neutral-900 group-hover:underline">
                  {item.name}
                </div>
                <div className="truncate font-mono text-[11px] text-neutral-500">{item.asset_id}</div>
                <div className="truncate text-xs text-neutral-500">{item.category.name}</div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

// --- page ---------------------------------------------------------------------------

/**
 * The dashboard, for every role. An administrator sees the whole hospital and
 * can narrow it to a department; a manager or member of staff sees their own
 * department (the API decides - this page only hides what would not work).
 */
export function AdminDashboard() {
  const { user, can } = useAuth()
  const everyDepartment = can('inventory:view_all')
  const ownDepartment = user?.department ?? null
  const [params, setParams] = useSearchParams()
  const scope: ReportScope = {
    department_id: params.get('department_id') ?? undefined,
    category_id: params.get('category_id') ?? undefined,
  }
  const { data: departments } = useDepartments()
  const { data: categories } = useCategories()
  const { data, isPending, isError, error, isPlaceholderData } = useDashboard(scope)
  const scopeQuery = queryString({ ...scope })
  const inventory = (extra: Record<string, string>) => `/inventory${queryString({ ...scope, ...extra })}`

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

  const count = (status: ItemStatus) => data?.by_status.find((row) => row.status === status)?.count ?? 0
  const dueSoon = data?.due.reduce((sum, row) => sum + row.within_30, 0) ?? 0
  const overdue = data?.due.reduce((sum, row) => sum + row.overdue, 0) ?? 0
  const before = data?.previous_month ?? undefined
  const since = before ? formatDate(before.as_of).replace(/\s\d{4}$/, '') : undefined
  const department = departments?.find((row) => String(row.id) === scope.department_id)
  const category = categories?.find((row) => String(row.id) === scope.category_id)
  const scopeText = [
    everyDepartment ? (department?.name ?? 'All departments') : (ownDepartment?.name ?? 'No department'),
    category?.name ?? 'All categories',
  ].join(' · ')

  return (
    <div className={isPlaceholderData ? 'opacity-70 transition-opacity' : ''}>
      {/* The one bold element: the sidebar's navy, running edge to edge. */}
      <section className="page-bleed bg-primary-800 px-4 pt-6 pb-5 text-white sm:px-6 lg:px-8">
        <div className="mx-auto max-w-6xl">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              {/* Staff and managers: say plainly which department they belong to. */}
              {!everyDepartment && (
                <p className="mb-3 inline-flex items-center gap-2 rounded-full border border-accent/40 bg-primary-900 py-1 pr-3.5 pl-1.5 text-sm">
                  <span className="rounded-full bg-accent px-2 py-0.5 text-[11px] font-semibold tracking-wide text-accent-ink uppercase">
                    {can('users:manage_department') ? 'Manager' : 'Staff'}
                  </span>
                  {ownDepartment ? (
                    <span className="text-primary-100">
                      You belong to the <strong className="font-semibold text-white">{ownDepartment.name}</strong>{' '}
                      department
                    </span>
                  ) : (
                    <span className="text-warning-300">
                      You are not assigned to a department yet. Ask an administrator.
                    </span>
                  )}
                </p>
              )}
              <h1 className="text-2xl font-semibold tracking-tight">
                {greeting()}
                {user ? `, ${firstName(user.full_name)}` : ''}
              </h1>
              <p className="mt-1 text-sm text-primary-200">
                {LONG_DATE.format(new Date())} ·{' '}
                {everyDepartment
                  ? scopeText
                  : `Showing ${ownDepartment?.name ?? 'no'} items only${category ? ` · ${category.name}` : ''}`}
              </p>
            </div>
            <div className="grid w-full grid-cols-2 gap-2 sm:flex sm:w-auto">
              {can('items:create') && !everyDepartment && (
                <Link
                  to="/inventory/new"
                  className="rounded-lg bg-accent px-4 py-2 text-center text-sm font-semibold whitespace-nowrap text-accent-ink hover:bg-secondary-300"
                >
                  Add item
                </Link>
              )}
              <select
                hidden={!everyDepartment}
                aria-label="Department"
                className={HERO_SELECT}
                value={scope.department_id ?? ''}
                onChange={(event) => setScope('department_id', event.target.value)}
              >
                <option value="">All departments</option>
                {departments?.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.name}
                  </option>
                ))}
              </select>
              <select
                aria-label="Category"
                className={HERO_SELECT}
                value={scope.category_id ?? ''}
                onChange={(event) => setScope('category_id', event.target.value)}
              >
                <option value="">All categories</option>
                {categories?.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {data && (
            <div className="mt-5 -mx-3 grid grid-cols-2 gap-x-1 gap-y-2 sm:-mx-4 md:grid-cols-3 lg:grid-cols-5">
              <Figure label="Total assets" value={data.total_items} to={inventory({})}>
                <Change now={data.total_items} before={before?.total_items} since={since} />
              </Figure>
              <Figure label="In use" value={count('in_use')} to={inventory({ status: 'in_use' })}>
                <Change now={count('in_use')} before={before?.in_use} since={since} />
              </Figure>
              <Figure label="Under repair" value={count('under_repair')} to={inventory({ status: 'under_repair' })}>
                <Change now={count('under_repair')} before={before?.under_repair} since={since} worseWhenUp />
              </Figure>
              <Figure label="Due in 30 days" value={dueSoon} to={can('alerts:manage') ? '/alerts' : '#attention'}>
                {overdue > 0 ? (
                  <span className="text-warning-300">plus {overdue.toLocaleString()} overdue</span>
                ) : (
                  <span className="text-primary-200">Nothing overdue</span>
                )}
              </Figure>
              <Figure label="Replacement candidates" value={data.replacement.total} to="#replacement">
                <span className="text-primary-200">Repaired often or in poor condition</span>
              </Figure>
            </div>
          )}
        </div>
      </section>

      <div className="mt-5 space-y-4">
        {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
        {isPending && <p className="text-sm text-neutral-500">Loading the dashboard…</p>}

        {data && (
          <>
            <div className="grid gap-4 lg:grid-cols-12 lg:grid-rows-[auto_auto]">
              <div className="lg:col-span-7 lg:row-span-2 lg:grid">
                <AttentionCard data={data} waiting={dueSoon + overdue} alertsPage={can('alerts:manage')} />
              </div>
              <div className="lg:col-span-5 lg:grid">
                <StatusCard data={data} inventory={inventory} />
              </div>
              <div className="lg:col-span-5 lg:grid">
                <ConditionCard data={data} inventory={inventory} />
              </div>
            </div>

            {can('area_checks:review') && <AreaChecksCard />}

            <div className="grid gap-4 lg:grid-cols-12">
              <div className="lg:col-span-8 lg:grid">
                <RepairCostCard repairs={data.repairs} />
              </div>
              <div className="lg:col-span-4 lg:grid">
                {everyDepartment && !scope.department_id ? (
                  <Card title="Assets by department" description="Which departments hold the most.">
                    {data.by_department.length === 0 ? (
                      <Empty>No items yet.</Empty>
                    ) : (
                      <RankedBars
                        rows={data.by_department.slice(0, 9).map((row) => ({
                          key: row.department.id,
                          label: row.department.name,
                          value: row.count,
                        }))}
                      />
                    )}
                  </Card>
                ) : (
                  // One department: comparing departments says nothing, so show what it holds.
                  <Card title="Assets by category" description="What this department holds.">
                    {data.by_category.length === 0 ? (
                      <Empty>No items yet.</Empty>
                    ) : (
                      <RankedBars
                        rows={data.by_category.slice(0, 9).map((row) => ({
                          key: row.category.id,
                          label: row.category.name,
                          value: row.count,
                        }))}
                      />
                    )}
                  </Card>
                )}
              </div>
            </div>

            <WatchCard data={data} />
            <RecentCard data={data} to={inventory({})} />

            <p className="text-xs text-neutral-500">
              Deleted items are never counted. Figures as of {formatDate(data.generated_at)}.{' '}
              {can('exports:create') && (
                <Link to={`/admin/reports${scopeQuery}`} className="font-medium text-primary-600 hover:underline">
                  Export or print reports
                </Link>
              )}
            </p>
          </>
        )}
      </div>
    </div>
  )
}
