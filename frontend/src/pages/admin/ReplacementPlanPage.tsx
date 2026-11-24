import { useState } from 'react'
import { Link } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, TextField } from '@/components/ui'
import { formatMoney } from '@/features/items/format'
import { Check } from '@/features/reference/FieldForm'
import {
  queryString,
  type ReplacementReason,
  type ReplacementRow,
  useReplacementPlan,
} from '@/features/reports/api'
import {
  DownloadButtons,
  ScopeFields,
  TD,
  TH,
  Tile,
  useParamState,
} from '@/features/reports/planningUi'
import { errorMessage } from '@/lib/api/client'
import { msg, useTr } from '@/lib/i18n/tr'

const REASONS: Record<ReplacementReason, string> = {
  past_useful_life: msg('Past useful life'),
  poor_condition: msg('Poor condition'),
  frequent_repairs: msg('Frequent repairs'),
  costly_repairs: msg('Costly repairs'),
}

const BASIS: Record<ReplacementRow['cost_basis'], string> = {
  category_estimate: msg('Category estimate'),
  purchase_cost_inflated: msg('Purchase cost + inflation'),
  unknown: msg('Needs an estimate'),
}

const MISSING: Record<string, string> = {
  'purchase date': msg('purchase date'),
  'useful life': msg('useful life'),
  condition: msg('condition'),
  'purchase cost': msg('purchase cost'),
}

const WEIGHT_LABELS: Record<string, string> = {
  useful_life: msg('useful life used'),
  condition: msg('condition'),
  repair_cost: msg('repair cost'),
  repair_frequency: msg('repair frequency'),
  critical: msg('critical equipment'),
}

export function ReplacementPlanPage() {
  const { tr } = useTr()
  const [params, set] = useParamState()
  const nextYear = new Date().getFullYear() + 1
  const query = {
    budget_year: params.get('budget_year') ?? undefined,
    inflation_percent: params.get('inflation_percent') ?? undefined,
    department_id: params.get('department_id') ?? undefined,
    category_id: params.get('category_id') ?? undefined,
    critical_only: params.get('critical_only') === 'true' ? 'true' : undefined,
  }
  const plan = useReplacementPlan(query)
  const [showAll, setShowAll] = useState(false)
  const data = plan.data
  const rows = data ? (showAll ? data.rows : data.rows.slice(0, 50)) : []

  return (
    <>
      <PageHeader
        title={tr('Replacement plan')}
        description={tr(
          'What to replace in the budget year, most urgent first, with an estimated cost for the budget request.',
        )}
      />

      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <TextField
          label={tr('Budget year')}
          type="number"
          inputMode="numeric"
          min={2000}
          max={2100}
          placeholder={String(nextYear)}
          value={params.get('budget_year') ?? ''}
          onChange={(e) => set('budget_year', e.target.value)}
        />
        <TextField
          label={tr('Inflation per year (%)')}
          type="number"
          inputMode="decimal"
          min={0}
          max={100}
          step="0.5"
          placeholder={data ? String(data.inflation_percent) : ''}
          value={params.get('inflation_percent') ?? ''}
          onChange={(e) => set('inflation_percent', e.target.value)}
          hint={tr('Raises old purchase costs to today’s prices.')}
        />
        <ScopeFields params={params} set={set} />
      </div>
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <Check
          label={tr('Critical equipment only')}
          checked={query.critical_only === 'true'}
          onChange={(checked) => set('critical_only', checked ? 'true' : '')}
        />
        <DownloadButtons
          name="replacement-plan"
          base="/exports/replacement-plan"
          query={queryString(query)}
        />
      </div>

      {plan.isError && <ErrorNote>{errorMessage(plan.error)}</ErrorNote>}
      {plan.isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}

      {data && (
        <>
          <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Tile label={tr('To replace in {year}', { year: data.budget_year })} value={String(data.totals.items)} />
            <Tile label={tr('Critical equipment')} value={String(data.totals.critical_items)} />
            <Tile label={tr('Estimated total')} value={formatMoney(data.totals.estimated_cost)} />
            <Tile
              label={tr('Need an estimate')}
              value={String(data.totals.without_estimate)}
              note={tr('Not in the total')}
            />
          </div>

          {data.rows.length === 0 ? (
            <p className="rounded-xl border border-dashed border-neutral-300 bg-white p-6 text-center text-sm text-neutral-600">
              {tr('Nothing needs replacing on these rules.')}{' '}
              <Link to="/admin/categories" className="font-medium text-primary-600 hover:underline">
                {tr('Set useful life and replacement cost in Categories & fields.')}
              </Link>
            </p>
          ) : (
            <section className="mb-4">
              <div className="overflow-x-auto rounded-xl border border-neutral-200 bg-white">
                <table className="min-w-full divide-y divide-neutral-200">
                  <thead className="bg-neutral-50">
                    <tr>
                      <th className={`${TH} text-end`}>#</th>
                      <th className={TH}>{tr('Item')}</th>
                      <th className={TH}>{tr('Score')}</th>
                      <th className={TH}>{tr('Why')}</th>
                      <th className={`${TH} text-end`}>{tr('Age / life (years)')}</th>
                      <th className={`${TH} text-end`}>{tr('Condition')}</th>
                      <th className={`${TH} text-end`}>{tr('Repairs, 3 years')}</th>
                      <th className={`${TH} text-end`}>{tr('Estimated cost')}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-neutral-100">
                    {rows.map((row) => (
                      <tr key={row.item.id}>
                        <td className={`${TD} text-end tabular-nums`}>{row.rank}</td>
                        <td className={TD}>
                          <Link to={`/inventory/${row.item.id}`} className="font-medium text-primary-700 hover:underline">
                            {row.item.name}
                          </Link>
                          {row.critical && (
                            <span className="ms-2 rounded bg-attention-50 px-1.5 py-0.5 text-xs font-medium text-attention-800">
                              {tr('Critical')}
                            </span>
                          )}
                          <div className="font-mono text-xs text-neutral-500">{row.item.asset_id}</div>
                          <div className="text-xs text-neutral-500">
                            {row.item.category} · {row.item.department}
                          </div>
                          {row.missing.length > 0 && (
                            <div className="mt-1 text-xs text-warning-800">
                              {tr('Missing: {fields}', {
                                fields: row.missing.map((name) => tr(MISSING[name] ?? name)).join(', '),
                              })}
                            </div>
                          )}
                        </td>
                        <td className={TD}>
                          <div className="flex items-center gap-2">
                            <div className="h-2 w-16 overflow-hidden rounded-full bg-neutral-100" aria-hidden>
                              <div className="h-full bg-attention-500" style={{ width: `${row.score}%` }} />
                            </div>
                            <span className="text-xs tabular-nums">{row.score.toFixed(1)}</span>
                          </div>
                        </td>
                        <td className={TD}>
                          <div className="flex flex-wrap gap-1">
                            {row.reasons.map((reason) => (
                              <span key={reason} className="rounded bg-neutral-100 px-1.5 py-0.5 text-xs text-neutral-700">
                                {tr(REASONS[reason])}
                              </span>
                            ))}
                          </div>
                        </td>
                        <td className={`${TD} text-end tabular-nums`}>
                          {row.age_years === null ? '—' : row.age_years.toFixed(1)} /{' '}
                          {row.useful_life_years ?? '—'}
                        </td>
                        <td className={`${TD} text-end tabular-nums`}>{row.condition_rating ?? '—'}</td>
                        <td className={`${TD} text-end tabular-nums`}>
                          {row.repairs_3y} · {formatMoney(row.repair_cost_3y)}
                        </td>
                        <td className={`${TD} text-end`}>
                          <div className="font-medium tabular-nums">
                            {row.estimated_cost === null ? '—' : formatMoney(row.estimated_cost)}
                          </div>
                          <div className="text-xs text-neutral-500">{tr(BASIS[row.cost_basis])}</div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {data.rows.length > rows.length && (
                <Button variant="secondary" className="mt-2" onClick={() => setShowAll(true)}>
                  {tr('Show all {count}', { count: data.rows.length })}
                </Button>
              )}
            </section>
          )}

          <div className="space-y-1 text-xs text-neutral-500">
            <p>
              {tr(
                'Listed when, by the end of the budget year, an item is past its useful life, or it is in poor condition, repaired often, or its repairs in three years cost half its price or more.',
              )}
            </p>
            <p>
              {tr('Score out of 100: {weights}. Missing data adds nothing.', {
                weights: Object.entries(data.weights)
                  .map(([name, weight]) => `${tr(WEIGHT_LABELS[name] ?? name)} ${weight}`)
                  .join(', '),
              })}
            </p>
            <p>
              {tr(
                'Estimate: the category’s replacement cost if set; otherwise the purchase cost raised by {rate}% a year since purchase.',
                { rate: data.inflation_percent },
              )}
            </p>
          </div>
        </>
      )}
    </>
  )
}
