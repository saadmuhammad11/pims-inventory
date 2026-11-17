import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { AuthImage } from '@/components/AuthImage'
import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, SelectField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { type ItemFilters, PAGE_SIZE, useItems } from '@/features/items/api'
import { formatDate, STATUS_LABELS } from '@/features/items/format'
import { PrintStickers } from '@/features/items/PrintStickers'
import { queryString, useDownload } from '@/features/reports/api'
import { ConditionBadge, StatusBadge } from '@/features/items/StatusBadge'
import type { ItemStatus, ItemSummary } from '@/features/items/types'
import { locationLabel, useCategories, useDepartments } from '@/features/reference/api'
import { errorMessage } from '@/lib/api/client'
import { useDebounced } from '@/lib/hooks/useDebounced'

type View = 'table' | 'cards'
const VIEW_KEY = 'pims.inventoryView'
const FILTER_KEYS = [
  'category_id',
  'department_id',
  'status',
  'condition_min',
  'condition_max',
  'warranty_expiring_days',
  'replacement_candidate',
  'has_photo',
  'imported',
  'import_batch_id',
] as const

function initialView(): View {
  try {
    const stored = localStorage.getItem(VIEW_KEY)
    if (stored === 'table' || stored === 'cards') return stored
  } catch {
    // fall through to the screen-size default
  }
  return window.matchMedia('(min-width: 768px)').matches ? 'table' : 'cards'
}

function Thumb({ item, className }: { item: ItemSummary; className: string }) {
  if (item.primary_photo_id === null) {
    return (
      <div
        className={`flex items-center justify-center bg-neutral-100 text-[10px] text-neutral-400 ${className}`}
      >
        No photo
      </div>
    )
  }
  return (
    <AuthImage
      path={`/photos/${item.primary_photo_id}/thumbnail`}
      alt=""
      className={`object-cover ${className}`}
    />
  )
}

function ReplaceBadge() {
  return (
    <span
      className="inline-flex rounded-full bg-attention-100 px-2 py-0.5 text-xs font-medium whitespace-nowrap text-attention-800"
      title="Repaired frequently - consider replacing"
    >
      Replace?
    </span>
  )
}

/** Imported from a register and not photographed yet. */
function NeedsPhotoBadge({ item }: { item: ItemSummary }) {
  if (!item.is_imported || item.primary_photo_id !== null) return null
  return (
    <span
      className="inline-flex rounded-full bg-ai-100 px-2 py-0.5 text-xs font-medium whitespace-nowrap text-ai-800"
      title="Imported from a register - open it to add a photo"
    >
      No photo yet
    </span>
  )
}

function makeModel(item: ItemSummary): string {
  return [item.manufacturer, item.model].filter(Boolean).join(' ') || '—'
}

export function InventoryPage() {
  const { can } = useAuth()
  const [params, setParams] = useSearchParams()
  const { data: categories } = useCategories()
  const { data: departments } = useDepartments()

  // Filters live in the URL so a filtered list can be bookmarked and survives Back.
  const [search, setSearch] = useState(params.get('q') ?? '')
  const debouncedSearch = useDebounced(search.trim(), 300)
  const [view, setView] = useState<View>(initialView)
  const [showFilters, setShowFilters] = useState(false)
  const [selected, setSelected] = useState<Set<number>>(new Set())

  const page = Math.max(Number(params.get('page') ?? '0') || 0, 0)
  const filters: ItemFilters = { q: params.get('q') ?? undefined }
  for (const key of FILTER_KEYS) filters[key] = params.get(key) ?? undefined
  const activeFilters = FILTER_KEYS.filter((key) => params.get(key)).length

  function update(changes: Record<string, string>) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        for (const [key, value] of Object.entries(changes)) {
          if (value) next.set(key, value)
          else next.delete(key)
        }
        if (!('page' in changes)) next.delete('page') // any new filter restarts at page 1
        return next
      },
      { replace: true },
    )
  }

  useEffect(() => {
    if (debouncedSearch !== (params.get('q') ?? '')) update({ q: debouncedSearch })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedSearch])

  const { data, isPending, isError, error, isPlaceholderData } = useItems(filters, page)
  const exporter = useDownload()
  const items = data?.items ?? []
  const total = data?.total ?? 0
  const pageCount = Math.max(Math.ceil(total / PAGE_SIZE), 1)

  function chooseView(next: View) {
    setView(next)
    try {
      localStorage.setItem(VIEW_KEY, next)
    } catch {
      // only a convenience
    }
  }

  function toggle(id: number) {
    setSelected((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }
  const allOnPageSelected = items.length > 0 && items.every((item) => selected.has(item.id))
  function toggleAllOnPage() {
    setSelected((current) => {
      const next = new Set(current)
      for (const item of items) {
        if (allOnPageSelected) next.delete(item.id)
        else next.add(item.id)
      }
      return next
    })
  }

  const filterValue = (key: (typeof FILTER_KEYS)[number]) => params.get(key) ?? ''
  const ratingOptions = Array.from({ length: 10 }, (_, index) => index + 1)

  return (
    <>
      <div className="flex items-start justify-between gap-3">
        <PageHeader title="Inventory" description="All recorded hospital assets." />
        {can('items:create') && (
          <Link
            to="/inventory/new"
            className="shrink-0 rounded-lg bg-primary-800 px-4 py-2.5 text-sm font-medium text-white hover:bg-primary-900"
          >
            Add item
          </Link>
        )}
      </div>

      <div className="mb-3 flex flex-col gap-2 sm:flex-row">
        <input
          type="search"
          placeholder="Search asset ID, serial, manufacturer, model or name"
          aria-label="Search inventory"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full rounded-lg border border-neutral-300 bg-white px-3 py-2.5 text-base focus:border-secondary-600 focus:outline-2 focus:outline-secondary-600/30 sm:text-sm"
        />
        <div className="flex gap-2">
          <Button
            variant="secondary"
            className="flex-1 whitespace-nowrap sm:flex-none"
            aria-expanded={showFilters}
            onClick={() => setShowFilters((value) => !value)}
          >
            Filters{activeFilters > 0 && ` (${activeFilters})`}
          </Button>
          <div className="flex rounded-lg border border-neutral-300 bg-white p-0.5" role="group" aria-label="View">
            {(['table', 'cards'] as const).map((option) => (
              <button
                key={option}
                type="button"
                aria-pressed={view === option}
                onClick={() => chooseView(option)}
                className={`rounded-md px-3 text-sm font-medium capitalize ${
                  view === option ? 'bg-neutral-900 text-white' : 'text-neutral-600 hover:bg-neutral-100'
                }`}
              >
                {option}
              </button>
            ))}
          </div>
        </div>
      </div>

      {showFilters && (
        <div className="mb-4 grid gap-3 rounded-xl border border-neutral-200 bg-white p-4 sm:grid-cols-2 lg:grid-cols-3">
          <SelectField
            label="Category"
            value={filterValue('category_id')}
            onChange={(e) => update({ category_id: e.target.value })}
          >
            <option value="">All categories</option>
            {categories?.map((category) => (
              <option key={category.id} value={category.id}>
                {category.name}
              </option>
            ))}
          </SelectField>
          <SelectField
            label="Department"
            value={filterValue('department_id')}
            onChange={(e) => update({ department_id: e.target.value })}
          >
            <option value="">All departments</option>
            {departments?.map((department) => (
              <option key={department.id} value={department.id}>
                {department.name}
              </option>
            ))}
          </SelectField>
          <SelectField
            label="Status"
            value={filterValue('status')}
            onChange={(e) => update({ status: e.target.value })}
          >
            <option value="">Any status</option>
            {(Object.keys(STATUS_LABELS) as ItemStatus[]).map((status) => (
              <option key={status} value={status}>
                {STATUS_LABELS[status]}
              </option>
            ))}
          </SelectField>
          <div className="grid grid-cols-2 gap-3">
            <SelectField
              label="Condition from"
              value={filterValue('condition_min')}
              onChange={(e) => update({ condition_min: e.target.value })}
            >
              <option value="">Any</option>
              {ratingOptions.map((rating) => (
                <option key={rating} value={rating}>
                  {rating}
                </option>
              ))}
            </SelectField>
            <SelectField
              label="to"
              value={filterValue('condition_max')}
              onChange={(e) => update({ condition_max: e.target.value })}
            >
              <option value="">Any</option>
              {ratingOptions.map((rating) => (
                <option key={rating} value={rating}>
                  {rating}
                </option>
              ))}
            </SelectField>
          </div>
          <SelectField
            label="Warranty expiring"
            value={filterValue('warranty_expiring_days')}
            onChange={(e) => update({ warranty_expiring_days: e.target.value })}
          >
            <option value="">Any time</option>
            <option value="30">Within 30 days</option>
            <option value="60">Within 60 days</option>
            <option value="90">Within 90 days</option>
            <option value="180">Within 6 months</option>
          </SelectField>
          <SelectField
            label="Repairs"
            value={filterValue('replacement_candidate')}
            onChange={(e) => update({ replacement_candidate: e.target.value })}
          >
            <option value="">All items</option>
            <option value="true">Replacement candidates (frequent repairs)</option>
          </SelectField>
          <SelectField
            label="Photos"
            value={filterValue('has_photo')}
            onChange={(e) => update({ has_photo: e.target.value })}
          >
            <option value="">All items</option>
            <option value="false">No photo yet</option>
            <option value="true">Has a photo</option>
          </SelectField>
          <SelectField
            label="How it was added"
            value={filterValue('import_batch_id') ? 'batch' : filterValue('imported')}
            onChange={(e) => update({ imported: e.target.value, import_batch_id: '' })}
          >
            <option value="">All items</option>
            <option value="true">Imported from a register</option>
            <option value="false">Registered by hand</option>
            {filterValue('import_batch_id') && (
              <option value="batch">Import #{filterValue('import_batch_id')} only</option>
            )}
          </SelectField>
          <div className="flex items-end sm:col-span-2 lg:col-span-3 lg:justify-end">
            <Button
              variant="secondary"
              className="w-full lg:w-auto"
              disabled={activeFilters === 0}
              onClick={() => update(Object.fromEntries(FILTER_KEYS.map((key) => [key, ''])))}
            >
              Clear filters
            </Button>
          </div>
        </div>
      )}

      <div className="mb-3 flex min-h-11 flex-wrap items-center justify-between gap-2 text-sm text-neutral-600">
        <span aria-live="polite">
          {isPending ? 'Loading…' : `${total.toLocaleString()} ${total === 1 ? 'item' : 'items'}`}
        </span>
        {selected.size === 0 && can('exports:create') && total > 0 && (
          <button
            type="button"
            className="font-medium text-primary-600 hover:underline disabled:text-neutral-400"
            disabled={exporter.busy !== null}
            title="Every item in this list, with all details and category fields as columns"
            onClick={() =>
              void exporter.download('inventory', `/exports/items${queryString({ ...filters })}`, 'xlsx')
            }
          >
            {exporter.busy ? 'Preparing…' : 'Export to Excel'}
          </button>
        )}
        {selected.size > 0 && (
          <div className="flex items-center gap-2">
            <button
              type="button"
              className="font-medium text-neutral-600 underline"
              onClick={() => setSelected(new Set())}
            >
              Clear
            </button>
            <PrintStickers
              itemIds={[...selected]}
              label={`Print ${selected.size} QR sticker${selected.size === 1 ? '' : 's'}`}
              variant="primary"
            />
          </div>
        )}
      </div>

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {exporter.error && <ErrorNote>{exporter.error}</ErrorNote>}

      {data && items.length === 0 && (
        <div className="rounded-xl border border-dashed border-neutral-300 p-8 text-center text-sm text-neutral-600">
          {filters.q || activeFilters > 0
            ? 'No items match your search and filters.'
            : 'No items have been registered yet.'}
        </div>
      )}

      <div className={isPlaceholderData ? 'opacity-60' : ''}>
        {view === 'cards' && items.length > 0 && (
          <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {items.map((item) => (
              <li
                key={item.id}
                className="relative flex gap-3 rounded-xl border border-neutral-200 bg-white p-3"
              >
                <Thumb item={item} className="size-20 shrink-0 rounded-lg" />
                <div className="min-w-0 flex-1">
                  <Link
                    to={`/inventory/${item.id}`}
                    className="block truncate font-medium text-neutral-900 after:absolute after:inset-0"
                  >
                    {item.name}
                  </Link>
                  <div className="truncate font-mono text-xs text-neutral-500">{item.asset_id}</div>
                  <div className="mt-1 truncate text-sm text-neutral-600">
                    {item.department.name} · {makeModel(item)}
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                    <StatusBadge status={item.status} />
                    <ConditionBadge rating={item.condition_rating} />
                    {item.is_replacement_candidate && <ReplaceBadge />}
                    <NeedsPhotoBadge item={item} />
                  </div>
                </div>
                <input
                  type="checkbox"
                  aria-label={`Select ${item.asset_id}`}
                  checked={selected.has(item.id)}
                  onChange={() => toggle(item.id)}
                  className="relative z-10 size-5 shrink-0 accent-secondary-600"
                />
              </li>
            ))}
          </ul>
        )}

        {view === 'table' && items.length > 0 && (
          <div className="overflow-x-auto rounded-xl border border-neutral-200 bg-white">
            <table className="w-full min-w-[56rem] text-left text-sm">
              <thead className="border-b border-neutral-200 bg-neutral-50 text-xs text-neutral-500 uppercase">
                <tr>
                  <th className="w-10 px-3 py-3">
                    <input
                      type="checkbox"
                      aria-label="Select all on this page"
                      checked={allOnPageSelected}
                      onChange={toggleAllOnPage}
                      className="size-4 accent-secondary-600"
                    />
                  </th>
                  <th className="px-3 py-3 font-medium">Item</th>
                  <th className="px-3 py-3 font-medium">Make / model</th>
                  <th className="px-3 py-3 font-medium">Serial</th>
                  <th className="px-3 py-3 font-medium">Department</th>
                  <th className="px-3 py-3 font-medium">Status</th>
                  <th className="px-3 py-3 font-medium">Condition</th>
                  <th className="px-3 py-3 font-medium">Warranty</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-neutral-100">
                {items.map((item) => (
                  <tr key={item.id} className="hover:bg-neutral-50">
                    <td className="px-3 py-2">
                      <input
                        type="checkbox"
                        aria-label={`Select ${item.asset_id}`}
                        checked={selected.has(item.id)}
                        onChange={() => toggle(item.id)}
                        className="size-4 accent-secondary-600"
                      />
                    </td>
                    <td className="px-3 py-2">
                      <Link to={`/inventory/${item.id}`} className="flex items-center gap-3">
                        <Thumb item={item} className="size-10 shrink-0 rounded-md" />
                        <span>
                          <span className="block font-medium text-neutral-900">{item.name}</span>
                          <span className="block font-mono text-xs text-neutral-500">
                            {item.asset_id}
                          </span>
                        </span>
                      </Link>
                    </td>
                    <td className="px-3 py-2 text-neutral-700">{makeModel(item)}</td>
                    <td className="px-3 py-2 font-mono text-xs text-neutral-700">
                      {item.serial_number ?? '—'}
                    </td>
                    <td className="px-3 py-2 text-neutral-700">
                      {item.department.name}
                      {item.location && (
                        <span className="block text-xs text-neutral-500">
                          {locationLabel(item.location)}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2">
                      <StatusBadge status={item.status} />
                      {item.is_replacement_candidate && (
                        <span className="mt-1 block">
                          <ReplaceBadge />
                        </span>
                      )}
                      <span className="mt-1 block empty:hidden">
                        <NeedsPhotoBadge item={item} />
                      </span>
                    </td>
                    <td className="px-3 py-2">
                      <ConditionBadge rating={item.condition_rating} />
                    </td>
                    <td className="px-3 py-2 whitespace-nowrap text-neutral-700">
                      {formatDate(item.warranty_expiry)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {total > PAGE_SIZE && (
        <nav className="mt-4 flex items-center justify-between gap-3" aria-label="Pagination">
          <Button
            variant="secondary"
            disabled={page === 0}
            onClick={() => update({ page: page > 1 ? String(page - 1) : '' })}
          >
            Previous
          </Button>
          <span className="text-sm text-neutral-600">
            Page {page + 1} of {pageCount}
          </span>
          <Button
            variant="secondary"
            disabled={page + 1 >= pageCount}
            onClick={() => update({ page: String(page + 1) })}
          >
            Next
          </Button>
        </nav>
      )}
    </>
  )
}
