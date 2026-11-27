import { useState } from 'react'
import { Link } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, SelectField, TextField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import {
  canRate,
  useRateableItems,
  useRatingRequests,
} from '@/features/conditionRatings/api'
import { RateDialog } from '@/features/conditionRatings/RateDialog'
import { conditionBand, formatDate } from '@/features/items/format'
import { placeLabel, useCategories } from '@/features/reference/api'
import type { PlanningItem } from '@/features/reports/api'
import { useParamState } from '@/features/reports/planningUi'
import { errorMessage } from '@/lib/api/client'
import { msg, useTr } from '@/lib/i18n/tr'

type Target = { item: PlanningItem; current: number | null }

function ItemTitle({ item, canOpen }: { item: PlanningItem; canOpen: boolean }) {
  const { tr } = useTr()
  return (
    <div className="min-w-0">
      {canOpen ? (
        <Link
          to={`/inventory/${item.id}`}
          className="font-medium break-words text-neutral-900 hover:underline"
        >
          {item.name}
        </Link>
      ) : (
        <span className="font-medium break-words text-neutral-900">{item.name}</span>
      )}
      <div className="text-xs text-neutral-500">
        <span dir="ltr" className="font-mono">
          {item.asset_id}
        </span>{' '}
        · {item.category} · {item.department}
        {` · ${placeLabel(item.location, tr)}`}
      </div>
    </div>
  )
}

function Rating({ value }: { value: number | null }) {
  const { tr } = useTr()
  if (value === null) return <span className="text-neutral-500">{tr('Not rated')}</span>
  return (
    <span>
      <span dir="ltr" className="font-semibold text-neutral-900">
        {value}/10
      </span>{' '}
      <span className="text-neutral-600">— {tr(conditionBand(value).description)}</span>
    </span>
  )
}

function Empty({ children }: { children: string }) {
  return (
    <p className="rounded-xl border border-dashed border-neutral-300 bg-white p-6 text-center text-sm text-neutral-600">
      {children}
    </p>
  )
}

function Requests({ onRate }: { onRate: (target: Target) => void }) {
  const { tr, locale } = useTr()
  const requests = useRatingRequests('pending')
  return (
    <>
      {requests.isError && <ErrorNote>{errorMessage(requests.error)}</ErrorNote>}
      {requests.data?.items.length === 0 && <Empty>{tr('No new items waiting for a rating.')}</Empty>}
      <ul className="space-y-2">
        {requests.data?.items.map((request) => (
          <li
            key={request.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-neutral-200 bg-white p-3"
          >
            <div className="min-w-0">
              <ItemTitle item={request.item} canOpen={request.can_open_item} />
              <div className="text-xs text-neutral-500">
                {request.requested_by
                  ? tr('Registered by {name} on {date}', {
                      name: request.requested_by.full_name,
                      date: formatDate(request.requested_at, locale),
                    })
                  : formatDate(request.requested_at, locale)}
              </div>
            </div>
            {request.can_rate && (
              <Button onClick={() => onRate({ item: request.item, current: request.previous_rating })}>
                {tr('Rate')}
              </Button>
            )}
          </li>
        ))}
      </ul>
    </>
  )
}

function AllItems({ onRate }: { onRate: (target: Target) => void }) {
  const { tr, locale } = useTr()
  const { user, can } = useAuth()
  const categories = (useCategories().data ?? []).filter((c) => canRate(user, can, c.id))
  const [q, setQ] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [unrated, setUnrated] = useState(false)
  const items = useRateableItems({
    q: q.trim() || undefined,
    category_id: categoryId || undefined,
    unrated: unrated ? 'true' : undefined,
  })
  return (
    <>
      <div className="mb-4 grid gap-3 sm:grid-cols-[2fr_1fr]">
        <TextField
          label={tr('Search')}
          placeholder={tr('Name, asset ID or serial number')}
          value={q}
          onChange={(event) => setQ(event.target.value)}
        />
        <SelectField
          label={tr('Category')}
          value={categoryId}
          onChange={(event) => setCategoryId(event.target.value)}
        >
          <option value="">{tr('All my categories')}</option>
          {categories.map((category) => (
            <option key={category.id} value={category.id}>
              {category.name}
            </option>
          ))}
        </SelectField>
      </div>
      <label className="mb-4 flex items-center gap-2 text-sm text-neutral-700">
        <input
          type="checkbox"
          checked={unrated}
          onChange={(event) => setUnrated(event.target.checked)}
          className="size-4 accent-secondary-600"
        />
        {tr('Only items never rated')}
      </label>
      {items.isError && <ErrorNote>{errorMessage(items.error)}</ErrorNote>}
      {items.data?.items.length === 0 && <Empty>{tr('No items found.')}</Empty>}
      {items.data && items.data.total > items.data.items.length && (
        <p className="mb-2 text-xs text-neutral-500">
          {tr('Showing {shown} of {total} - search to narrow it down.', {
            shown: items.data.items.length,
            total: items.data.total,
          })}
        </p>
      )}
      <ul className="space-y-2">
        {items.data?.items.map((row) => (
          <li
            key={row.item.id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-neutral-200 bg-white p-3"
          >
            <div className="min-w-0">
              <ItemTitle item={row.item} canOpen={row.can_open_item} />
              <div className="text-sm">
                <Rating value={row.condition_rating} />
                {row.pending && (
                  <span className="ms-2 rounded-full bg-warning-100 px-2 py-0.5 text-xs font-medium text-warning-900">
                    {tr('Waiting for a rating')}
                  </span>
                )}
              </div>
              {row.rated_by && row.rated_at && (
                <div className="text-xs text-neutral-500">
                  {tr('Rated by {name} on {date}', {
                    name: row.rated_by.full_name,
                    date: formatDate(row.rated_at, locale),
                  })}
                </div>
              )}
            </div>
            <Button
              variant={row.condition_rating === null ? 'primary' : 'secondary'}
              onClick={() => onRate({ item: row.item, current: row.condition_rating })}
            >
              {row.condition_rating === null ? tr('Rate') : tr('Rate again')}
            </Button>
          </li>
        ))}
      </ul>
    </>
  )
}

function Rated() {
  const { tr, locale } = useTr()
  const rated = useRatingRequests('rated')
  return (
    <>
      {rated.isError && <ErrorNote>{errorMessage(rated.error)}</ErrorNote>}
      {rated.data?.items.length === 0 && <Empty>{tr('No ratings yet.')}</Empty>}
      <ul className="space-y-2">
        {rated.data?.items.map((row) => (
          <li key={row.id} className="rounded-xl border border-neutral-200 bg-white p-3">
            <ItemTitle item={row.item} canOpen={row.can_open_item} />
            <div className="mt-1 text-sm">
              <Rating value={row.rating} />
              {row.previous_rating !== null && (
                <span className="ms-2 text-xs text-neutral-500">
                  {tr('was {rating}/10', { rating: row.previous_rating })}
                </span>
              )}
            </div>
            {row.rated_by && row.rated_at && (
              <div className="text-xs text-neutral-500">
                {tr('Rated by {name} on {date}', {
                  name: row.rated_by.full_name,
                  date: formatDate(row.rated_at, locale),
                })}
              </div>
            )}
            {row.note && <p className="mt-1 text-sm break-words text-neutral-700">{row.note}</p>}
          </li>
        ))}
      </ul>
    </>
  )
}

const TABS = [
  ['requests', msg('To rate')],
  ['items', msg('All items')],
  ['rated', msg('Rated')],
] as const

export function ConditionRatingsPage() {
  const { tr } = useTr()
  const [params, set] = useParamState()
  const tab = params.get('tab') ?? 'requests'
  const [target, setTarget] = useState<Target | null>(null)

  return (
    <>
      <PageHeader
        title={tr('Condition ratings')}
        description={tr(
          'You rate the condition of the items in your categories, in every department. New items wait here for your rating; you can rate any earlier item too.',
        )}
      />
      <div className="mb-4 flex flex-wrap gap-2">
        {TABS.map(([key, label]) => (
          <button
            key={key}
            type="button"
            aria-pressed={tab === key}
            onClick={() => set('tab', key === 'requests' ? '' : key)}
            className={`rounded-full border px-3 py-1.5 text-sm ${
              tab === key
                ? 'border-secondary-600 bg-secondary-50 text-secondary-800'
                : 'border-neutral-300 bg-white text-neutral-700'
            }`}
          >
            {tr(label)}
          </button>
        ))}
      </div>

      {tab === 'requests' && <Requests onRate={setTarget} />}
      {tab === 'items' && <AllItems onRate={setTarget} />}
      {tab === 'rated' && <Rated />}

      {target && (
        <RateDialog item={target.item} current={target.current} onClose={() => setTarget(null)} />
      )}
    </>
  )
}
