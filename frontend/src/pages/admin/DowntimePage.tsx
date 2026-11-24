import { useState } from 'react'
import { Link } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, TextField } from '@/components/ui'
import { formatDate, formatMoney } from '@/features/items/format'
import { Check } from '@/features/reference/FieldForm'
import { queryString, useDowntimeReport } from '@/features/reports/api'
import {
  DownloadButtons,
  ScopeFields,
  TD,
  TH,
  Tile,
  useParamState,
} from '@/features/reports/planningUi'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

export function DowntimePage() {
  const { tr, locale } = useTr()
  const [params, set] = useParamState()
  const criticalOnly = params.get('critical_only') !== 'false'
  const query = {
    date_from: params.get('date_from') ?? undefined,
    date_to: params.get('date_to') ?? undefined,
    department_id: params.get('department_id') ?? undefined,
    category_id: params.get('category_id') ?? undefined,
    critical_only: criticalOnly ? undefined : 'false',
  }
  const report = useDowntimeReport(query)
  const [showAll, setShowAll] = useState(false)
  const data = report.data
  const rows = data ? (showAll ? data.items : data.items.slice(0, 50)) : []

  return (
    <>
      <PageHeader
        title={tr('Equipment downtime')}
        description={tr(
          'How many days each machine was out of service, and how quickly vendors came and fixed it.',
        )}
      />

      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <TextField
          label={tr('From')}
          type="date"
          value={params.get('date_from') ?? ''}
          max={params.get('date_to') ?? undefined}
          onChange={(e) => set('date_from', e.target.value)}
          hint={tr('Empty: 1 January this year.')}
        />
        <TextField
          label={tr('To')}
          type="date"
          value={params.get('date_to') ?? ''}
          min={params.get('date_from') ?? undefined}
          onChange={(e) => set('date_to', e.target.value)}
          hint={tr('Empty: today.')}
        />
        <ScopeFields params={params} set={set} />
      </div>
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <Check
          label={tr('Critical equipment only')}
          hint={tr('Categories marked as critical in Categories & fields.')}
          checked={criticalOnly}
          onChange={(checked) => set('critical_only', checked ? '' : 'false')}
        />
        <DownloadButtons name="downtime" base="/exports/downtime" query={queryString(query)} />
      </div>

      {report.isError && <ErrorNote>{errorMessage(report.error)}</ErrorNote>}
      {report.isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}

      {data && (
        <>
          <p className="mb-3 text-sm text-neutral-600">
            {tr('{from} to {to} ({days} days)', {
              from: formatDate(data.period_start, locale),
              to: formatDate(data.period_end, locale),
              days: data.period_days,
            })}
          </p>
          <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Tile label={tr('Machines tracked')} value={String(data.totals.items)} />
            <Tile
              label={tr('Days out of service')}
              value={String(data.totals.days_down)}
              note={tr('{count} machine(s) had downtime', { count: data.totals.items_with_downtime })}
            />
            <Tile label={tr('Out of service now')} value={String(data.totals.down_now)} />
            <Tile
              label={tr('Average availability')}
              value={
                data.totals.availability_percent === null
                  ? '—'
                  : `${data.totals.availability_percent.toFixed(1)}%`
              }
            />
          </div>

          {data.items.length === 0 ? (
            <p className="rounded-xl border border-dashed border-neutral-300 bg-white p-6 text-center text-sm text-neutral-600">
              {criticalOnly ? (
                <>
                  {tr('No category is marked as critical equipment yet.')}{' '}
                  <Link to="/admin/categories" className="font-medium text-primary-600 hover:underline">
                    {tr('Mark them in Categories & fields.')}
                  </Link>
                </>
              ) : (
                tr('No equipment matches these filters.')
              )}
            </p>
          ) : (
            <section className="mb-6">
              <h2 className="mb-2 text-sm font-semibold text-neutral-900">{tr('Machines, worst first')}</h2>
              <div className="overflow-x-auto rounded-xl border border-neutral-200 bg-white">
                <table className="min-w-full divide-y divide-neutral-200">
                  <thead className="bg-neutral-50">
                    <tr>
                      <th className={TH}>{tr('Item')}</th>
                      <th className={TH}>{tr('Department')}</th>
                      <th className={`${TH} text-end`}>{tr('Days down')}</th>
                      <th className={TH}>{tr('Availability')}</th>
                      <th className={`${TH} text-end`}>{tr('Repairs')}</th>
                      <th className={`${TH} text-end`}>{tr('Repair cost')}</th>
                      <th className={TH}>{tr('Now')}</th>
                      <th className={TH}>{tr('Vendor(s)')}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-neutral-100">
                    {rows.map((row) => (
                      <tr key={row.item.id}>
                        <td className={TD}>
                          <Link to={`/inventory/${row.item.id}`} className="font-medium text-primary-700 hover:underline">
                            {row.item.name}
                          </Link>
                          <div className="font-mono text-xs text-neutral-500">{row.item.asset_id}</div>
                          <div className="text-xs text-neutral-500">{row.item.category}</div>
                        </td>
                        <td className={TD}>{row.item.department}</td>
                        <td className={`${TD} text-end font-semibold tabular-nums`}>{row.days_down}</td>
                        <td className={TD}>
                          <div className="flex items-center gap-2">
                            <div className="h-2 w-20 overflow-hidden rounded-full bg-danger-100" aria-hidden>
                              <div
                                className="h-full bg-success-600"
                                style={{ width: `${row.availability_percent}%` }}
                              />
                            </div>
                            <span className="text-xs tabular-nums">{row.availability_percent.toFixed(1)}%</span>
                          </div>
                        </td>
                        <td className={`${TD} text-end tabular-nums`}>{row.repairs}</td>
                        <td className={`${TD} text-end tabular-nums`}>{formatMoney(row.repair_cost)}</td>
                        <td className={TD}>
                          {row.down_now ? (
                            <span className="rounded-full bg-danger-50 px-2 py-0.5 text-xs font-medium text-danger-700">
                              {tr('Down since {date}', { date: formatDate(row.down_since, locale) })}
                            </span>
                          ) : (
                            <span className="text-xs text-neutral-500">{tr('In service')}</span>
                          )}
                        </td>
                        <td className={TD}>{row.vendors.join(', ') || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {data.items.length > rows.length && (
                <Button variant="secondary" className="mt-2" onClick={() => setShowAll(true)}>
                  {tr('Show all {count}', { count: data.items.length })}
                </Button>
              )}
            </section>
          )}

          <section className="mb-4">
            <h2 className="mb-2 text-sm font-semibold text-neutral-900">{tr('Vendor turnaround')}</h2>
            {data.vendors.length === 0 ? (
              <p className="text-sm text-neutral-600">
                {tr('No vendor was recorded on a repair in this period. Add the vendor and the day it was called on each repair.')}
              </p>
            ) : (
              <div className="overflow-x-auto rounded-xl border border-neutral-200 bg-white">
                <table className="min-w-full divide-y divide-neutral-200">
                  <thead className="bg-neutral-50">
                    <tr>
                      <th className={TH}>{tr('Vendor')}</th>
                      <th className={`${TH} text-end`}>{tr('Repairs')}</th>
                      <th className={`${TH} text-end`}>{tr('Days to come (average / longest)')}</th>
                      <th className={`${TH} text-end`}>{tr('Days to fix (average / longest)')}</th>
                      <th className={`${TH} text-end`}>{tr('Waiting for a visit')}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-neutral-100">
                    {data.vendors.map((vendor) => (
                      <tr key={vendor.vendor}>
                        <td className={`${TD} font-medium`}>{vendor.vendor}</td>
                        <td className={`${TD} text-end tabular-nums`}>{vendor.repairs}</td>
                        <td className={`${TD} text-end tabular-nums`}>
                          {pair(vendor.response_days_average, vendor.response_days_longest)}
                        </td>
                        <td className={`${TD} text-end tabular-nums`}>
                          {pair(vendor.fix_days_average, vendor.fix_days_longest)}
                        </td>
                        <td className={`${TD} text-end tabular-nums`}>{vendor.awaiting_visit}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <p className="text-xs text-neutral-500">
            {tr(
              'Counted from the repair log: a repair runs from the day it was logged to the day it was fixed (still open: to today). Repairs of one machine that overlap are counted once.',
            )}
          </p>
        </>
      )}
    </>
  )
}

function pair(average: number | null, longest: number | null): string {
  return average === null ? '—' : `${average.toFixed(1)} / ${longest ?? '—'}`
}
