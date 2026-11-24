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
import { msg, useTr } from '@/lib/i18n/tr'

const longDate = (locale: string) =>
  new Intl.DateTimeFormat(locale, {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  })
const monthShort = (locale: string) => new Intl.DateTimeFormat(locale, { month: 'short' })
const monthLong = (locale: string) =>
  new Intl.DateTimeFormat(locale, { month: 'long', year: 'numeric' })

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
  return hour < 12 ? msg('Good morning') : hour < 17 ? msg('Good afternoon') : msg('Good evening')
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
  const { tr } = useTr()
  if (before === undefined || !since)
    return <span className="text-primary-300">{tr('No earlier figure')}</span>
  const difference = now - before
  if (difference === 0)
    return <span className="text-primary-200">{tr('No change since {since}', { since })}</span>
  const up = difference > 0
  return (
    <span className={up && worseWhenUp ? 'text-warning-300' : 'text-accent'}>
      <span aria-hidden="true">{up ? '↑' : '↓'}</span>{' '}
      <span className="sr-only">{up ? tr('up') : tr('down')}</span>
      {tr('{count} since {since}', { count: Math.abs(difference).toLocaleString(), since })}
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
  const { tr } = useTr()
  if (rating === null) return <span className="text-xs text-neutral-400">{tr('Not rated')}</span>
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
  const { tr } = useTr()
  const [highlight, setHighlight] = useState<string | null>(null)
  const slices: DonutSlice[] = data.by_status.map((row) => ({
    key: row.status,
    label: tr(STATUS_LABELS[row.status]),
    value: row.count,
    ...STATUS_COLOURS[row.status],
  }))
  return (
    <Card
      title={tr('Assets by status')}
      description={tr('Where every item on record stands today.')}
    >
      {data.total_items === 0 ? (
        <Empty>{tr('No items yet. Register the first one from Add item.')}</Empty>
      ) : (
        <div className="flex flex-col items-center gap-5 sm:flex-row">
          <Donut slices={slices} total={data.total_items} caption={tr('assets')} highlight={highlight} />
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
                  <span className="w-10 text-end text-xs text-neutral-500 tabular-nums">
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
  const { tr } = useTr()
  const navigate = useNavigate()
  const { by_rating, average, unrated } = data.condition
  const rated = by_rating.reduce((sum, row) => sum + row.count, 0)
  return (
    <Card
      title={tr('Condition overview')}
      description={tr('Items in service by condition rating, worst to best.')}
    >
      {rated === 0 ? (
        <Empty>{tr('No items have a condition rating yet. Rate them when registering.')}</Empty>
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
              <div className="text-xs text-neutral-500">{tr('Average condition')}</div>
              <div className="text-2xl font-semibold text-neutral-900 tabular-nums">
                {average?.toFixed(1)}
                <span className="text-sm font-normal text-neutral-500"> / 10</span>
              </div>
            </div>
            <p className="text-end text-xs text-neutral-500">
              {tr('{count} rated', { count: rated.toLocaleString() })}
              {unrated > 0 && (
                <>
                  {' · '}
                  <span className="text-neutral-700">
                    {tr('{count} not rated', { count: unrated.toLocaleString() })}
                  </span>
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
  const { tr } = useTr()
  const edge = (days: number) =>
    days < 0 ? 'border-s-danger-500' : days <= 30 ? 'border-s-warning-500' : 'border-s-info-500'
  const when = (days: number) =>
    days < 0 ? 'text-danger-700' : days <= 30 ? 'text-warning-800' : 'text-info-700'
  return (
    <Card
      id="attention"
      title={tr('Needs attention')}
      description={tr(
        'Warranty, calibration, maintenance contract and service dates, most urgent first.',
      )}
      action={
        alertsPage ? (
          <Link to="/alerts" className={MORE}>
            {tr('All alerts')}
          </Link>
        ) : undefined
      }
      className="lg:row-span-2"
    >
      {data.due_items.length === 0 ? (
        <Empty>{tr('Nothing is due in the next 90 days.')}</Empty>
      ) : (
        <>
          <ul className="space-y-2">
            {data.due_items.slice(0, ATTENTION_ROWS).map((due) => (
              <li key={`${due.item.id}-${due.alert_type}-${due.due_date}`}>
                <Link
                  to={`/inventory/${due.item.id}`}
                  className={`grid gap-x-3 gap-y-1 rounded-lg border border-s-4 border-neutral-200 py-2 pe-3 ps-3 hover:bg-neutral-50 sm:grid-cols-[1fr_auto] ${edge(due.days_left)}`}
                >
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium text-neutral-900">{due.item.name}</span>
                    <span className="block truncate text-xs text-neutral-500">
                      <span className="font-mono" dir="ltr">
                        {due.item.asset_id}
                      </span>{' '}
                      · {due.item.department.name}
                    </span>
                  </span>
                  <span className="flex flex-wrap items-baseline gap-x-2 sm:block sm:text-end">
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
                <Link to="/alerts" className="me-auto font-medium text-primary-600 hover:underline">
                  {tr('{count} more in Alerts', {
                    count: (waiting - ATTENTION_ROWS).toLocaleString(),
                  })}
                </Link>
              ) : (
                <span className="me-auto">
                  {tr('{count} more due', { count: (waiting - ATTENTION_ROWS).toLocaleString() })}
                </span>
              ))}
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-1 rounded bg-danger-500" /> {tr('Overdue')}
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-1 rounded bg-warning-500" /> {tr('Within 30 days')}
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-1 rounded bg-info-500" /> {tr('Within 90 days')}
            </span>
          </p>
        </>
      )}
    </Card>
  )
}

function RepairCostCard({ repairs }: { repairs: Dashboard['repairs'] }) {
  const { tr, locale } = useTr()
  const points = repairs.months.map((row) => {
    const date = new Date(`${row.month}-01T00:00:00`)
    return {
      key: row.month,
      label: monthShort(locale).format(date),
      title: monthLong(locale).format(date),
      value: Number(row.cost),
      detail: row.repairs === 1 ? tr('1 repair') : tr('{count} repairs', { count: row.repairs }),
    }
  })
  return (
    <Card
      title={tr('Repair cost over time')}
      description={tr('What repairs cost each month, last 12 months.')}
      action={
        repairs.total_repairs > 0 ? (
          <div className="shrink-0 text-end whitespace-nowrap">
            <div className="text-sm font-semibold text-neutral-900">{formatMoneyCompact(Number(repairs.total_cost))}</div>
            <div className="text-xs text-neutral-500">
              {tr('{count} repairs', { count: repairs.total_repairs.toLocaleString() })}
            </div>
          </div>
        ) : undefined
      }
    >
      {repairs.total_repairs === 0 ? (
        <Empty>{tr('No repairs logged yet. Use Log repair on an item when something breaks.')}</Empty>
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
    row.reasons = candidate.reasons.map((reason) => (reason === 'frequent_repairs' ? msg('Repaired often') : msg('Poor condition')))
    rows.set(candidate.item.id, row)
  }
  return [...rows.values()]
    .sort((a, b) => (b.cost || 0) - (a.cost || 0) || b.repairs - a.repairs)
    .slice(0, 8)
}

function WatchCard({ data }: { data: Dashboard }) {
  const { tr } = useTr()
  const rows = watchList(data)
  return (
    <Card
      id="replacement"
      title={tr('Costly repairs and replacement candidates')}
      description={tr(
        'Items costing the most to keep running, and the {count} flagged for replacement.',
        { count: data.replacement.total },
      )}
    >
      {rows.length === 0 ? (
        <Empty>{tr('No repairs logged and nothing flagged for replacement yet.')}</Empty>
      ) : (
        <div className="-mx-5 overflow-x-auto">
          <table className="w-full min-w-[34rem] text-start text-sm">
            <thead>
              <tr className="border-y border-neutral-200 bg-neutral-50 text-xs text-neutral-500">
                <th className="py-2 ps-5 pe-3 font-medium">{tr('Item')}</th>
                <th className="px-3 py-2 font-medium">{tr('Department')}</th>
                <th className="px-3 py-2 text-end font-medium">{tr('Repairs')}</th>
                <th className="px-3 py-2 text-end font-medium">{tr('Repair cost')}</th>
                <th className="px-3 py-2 font-medium">{tr('Condition')}</th>
                <th className="py-2 ps-3 pe-5 font-medium">{tr('Flag')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {rows.map((row) => (
                <tr key={row.item.id} className="hover:bg-neutral-50">
                  <td className="min-w-44 py-2 ps-5 pe-3">
                    <Link to={`/inventory/${row.item.id}`} className="font-medium text-neutral-900 hover:underline">
                      {row.item.name}
                    </Link>
                    <div className="font-mono text-xs text-neutral-500">
                      <span dir="ltr">{row.item.asset_id}</span>
                    </div>
                  </td>
                  <td className="px-3 py-2 text-neutral-700">{row.item.department.name}</td>
                  <td className="px-3 py-2 text-end tabular-nums">{row.repairs}</td>
                  <td className="px-3 py-2 text-end tabular-nums">
                    {Number.isNaN(row.cost) ? '–' : formatMoney(String(row.cost))}
                  </td>
                  <td className="px-3 py-2">
                    <ConditionBadge rating={row.condition} />
                  </td>
                  <td className="py-2 ps-3 pe-5">
                    {row.reasons.length > 0 ? (
                      <span className="rounded-full bg-attention-100 px-2 py-0.5 text-xs font-medium whitespace-nowrap text-attention-800">
                        {row.reasons.map((reason) => tr(reason)).join(' · ')}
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
  const { tr } = useTr()
  return (
    <Card
      title={tr('Recently added')}
      description={tr('The newest items on record.')}
      action={
        <Link to={to} className={MORE}>
          {tr('Inventory')}
        </Link>
      }
    >
      {data.recent_items.length === 0 ? (
        <Empty>{tr('No items yet. Register the first one from Add item.')}</Empty>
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
                      <span className="text-[11px]">{tr('No photo yet')}</span>
                    </div>
                  )}
                </div>
                <div className="mt-1.5 truncate text-sm font-medium text-neutral-900 group-hover:underline">
                  {item.name}
                </div>
                <div className="truncate font-mono text-[11px] text-neutral-500">
                  <span dir="ltr">{item.asset_id}</span>
                </div>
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
  const { tr, locale } = useTr()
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
  // The department's name goes in the middle, in bold.
  const belongs = tr('You belong to the {name} department', { name: '\u0000' }).split('\u0000')
  const scopeText = [
    everyDepartment
      ? (department?.name ?? tr('All departments'))
      : (ownDepartment?.name ?? tr('No department')),
    category?.name ?? tr('All categories'),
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
                <p className="mb-3 inline-flex items-center gap-2 rounded-full border border-accent/40 bg-primary-900 py-1 ps-1.5 pe-3.5 text-sm">
                  <span className="rounded-full bg-accent px-2 py-0.5 text-[11px] font-semibold tracking-wide text-accent-ink uppercase">
                    {can('users:manage_department') ? tr('Manager') : tr('Staff')}
                  </span>
                  {ownDepartment ? (
                    <span className="text-primary-100">
                      {belongs[0]}
                      <strong className="font-semibold text-white">{ownDepartment.name}</strong>
                      {belongs[1]}
                    </span>
                  ) : (
                    <span className="text-warning-300">
                      {tr('You are not assigned to a department yet. Ask an administrator.')}
                    </span>
                  )}
                </p>
              )}
              <h1 className="text-2xl font-semibold tracking-tight">
                {tr(greeting())}
                {user ? `, ${firstName(user.full_name)}` : ''}
              </h1>
              <p className="mt-1 text-sm text-primary-200">
                {longDate(locale).format(new Date())} ·{' '}
                {everyDepartment
                  ? scopeText
                  : `${
                      ownDepartment
                        ? tr('Showing {name} items only', { name: ownDepartment.name })
                        : tr('Showing no items only')
                    }${category ? ` · ${category.name}` : ''}`}
              </p>
            </div>
            <div className="grid w-full grid-cols-2 gap-2 sm:flex sm:w-auto">
              {can('items:create') && !everyDepartment && (
                <Link
                  to="/inventory/new"
                  className="rounded-lg bg-accent px-4 py-2 text-center text-sm font-semibold whitespace-nowrap text-accent-ink hover:bg-secondary-300"
                >
                  {tr('Add item')}
                </Link>
              )}
              <select
                hidden={!everyDepartment}
                aria-label={tr('Department')}
                className={HERO_SELECT}
                value={scope.department_id ?? ''}
                onChange={(event) => setScope('department_id', event.target.value)}
              >
                <option value="">{tr('All departments')}</option>
                {departments?.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.name}
                  </option>
                ))}
              </select>
              <select
                aria-label={tr('Category')}
                className={HERO_SELECT}
                value={scope.category_id ?? ''}
                onChange={(event) => setScope('category_id', event.target.value)}
              >
                <option value="">{tr('All categories')}</option>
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
              <Figure label={tr('Total assets')} value={data.total_items} to={inventory({})}>
                <Change now={data.total_items} before={before?.total_items} since={since} />
              </Figure>
              <Figure label={tr('In use')} value={count('in_use')} to={inventory({ status: 'in_use' })}>
                <Change now={count('in_use')} before={before?.in_use} since={since} />
              </Figure>
              <Figure
                label={tr('Under repair')}
                value={count('under_repair')}
                to={inventory({ status: 'under_repair' })}
              >
                <Change now={count('under_repair')} before={before?.under_repair} since={since} worseWhenUp />
              </Figure>
              <Figure
                label={tr('Due in 30 days')}
                value={dueSoon}
                to={can('alerts:manage') ? '/alerts' : '#attention'}
              >
                {overdue > 0 ? (
                  <span className="text-warning-300">
                    {tr('plus {count} overdue', { count: overdue.toLocaleString() })}
                  </span>
                ) : (
                  <span className="text-primary-200">{tr('Nothing overdue')}</span>
                )}
              </Figure>
              <Figure
                label={tr('Replacement candidates')}
                value={data.replacement.total}
                to="#replacement"
              >
                <span className="text-primary-200">
                  {tr('Repaired often or in poor condition')}
                </span>
              </Figure>
            </div>
          )}
        </div>
      </section>

      <div className="mt-5 space-y-4">
        {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
        {isPending && <p className="text-sm text-neutral-500">{tr('Loading the dashboard…')}</p>}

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
                  <Card
                    title={tr('Assets by department')}
                    description={tr('Which departments hold the most.')}
                  >
                    {data.by_department.length === 0 ? (
                      <Empty>{tr('No items yet.')}</Empty>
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
                  <Card
                    title={tr('Assets by category')}
                    description={tr('What this department holds.')}
                  >
                    {data.by_category.length === 0 ? (
                      <Empty>{tr('No items yet.')}</Empty>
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
              {tr('Deleted items are never counted. Figures as of {date}.', {
                date: formatDate(data.generated_at),
              })}{' '}
              {can('exports:create') && (
                <Link to={`/admin/reports${scopeQuery}`} className="font-medium text-primary-600 hover:underline">
                  {tr('Export or print reports')}
                </Link>
              )}
            </p>
          </>
        )}
      </div>
    </div>
  )
}
