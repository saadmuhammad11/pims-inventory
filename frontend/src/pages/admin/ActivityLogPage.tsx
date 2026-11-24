import { Fragment, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { ErrorNote, SelectField, TextField } from '@/components/ui'
import {
  ACTIONS,
  AUDIT_PAGE_SIZE,
  type AuditFilters,
  type AuditLogEntry,
  RECORD_TYPES,
  useAuditLog,
} from '@/features/audit/api'
import { useUsers } from '@/features/users/api'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

const when = (locale: string, iso: string) =>
  new Intl.DateTimeFormat(locale, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(new Date(iso))
const FILTER_KEYS = ['user_id', 'action', 'entity_type', 'date_from', 'date_to'] as const

/** A stored value as text: empty values as a dash, objects as compact JSON. */
function shown(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function Badge({ action }: { action: AuditLogEntry['action'] }) {
  const { tr } = useTr()
  const { label, style } = ACTIONS[action]
  return (
    <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${style}`}>
      {tr(label)}
    </span>
  )
}

function Who({ entry }: { entry: AuditLogEntry }) {
  const { tr } = useTr()
  if (entry.user) return <>{entry.user.full_name}</>
  return (
    <span className="text-neutral-500">
      {entry.action === 'login_failed' ? tr('Not signed in') : tr('System')}
    </span>
  )
}

function Changes({ entry }: { entry: AuditLogEntry }) {
  const { tr } = useTr()
  return (
    <div className="space-y-2 text-xs">
      {entry.changes.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-neutral-200 bg-white">
          <table className="w-full text-start">
            <thead>
              <tr className="border-b border-neutral-200 text-neutral-500">
                <th className="px-3 py-1.5 font-medium">{tr('Field')}</th>
                <th className="px-3 py-1.5 font-medium">{tr('Before')}</th>
                <th className="px-3 py-1.5 font-medium">{tr('After')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {entry.changes.map((change) => (
                <tr key={change.field}>
                  <td className="px-3 py-1.5 font-medium text-neutral-700">{change.field.replace(/_/g, ' ')}</td>
                  <td className="px-3 py-1.5 break-all text-neutral-600">{shown(change.before)}</td>
                  <td className="px-3 py-1.5 break-all text-neutral-900">{shown(change.after)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="text-neutral-500">
        {tr('Entry #{id}', { id: entry.id })} · {entry.entity_type.replace(/_/g, ' ')}
        {entry.entity_id > 0 && ` #${entry.entity_id}`}
        {entry.request_id && (
          <>
            {` · ${tr('request')} `}
            <span className="font-mono" dir="ltr">{entry.request_id.slice(0, 12)}</span>
          </>
        )}
      </p>
    </div>
  )
}

export function ActivityLogPage() {
  const { tr, locale } = useTr()
  const [params, setParams] = useSearchParams()
  const [open, setOpen] = useState<number | null>(null)
  const page = Math.max(Number(params.get('page') ?? '0') || 0, 0)
  const filters: AuditFilters = {}
  for (const key of FILTER_KEYS) filters[key] = params.get(key) ?? undefined
  const { data, isPending, isError, error, isPlaceholderData } = useAuditLog(filters, page)
  const { data: users } = useUsers('')

  function update(changes: Record<string, string>) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        for (const [key, value] of Object.entries(changes)) {
          if (value) next.set(key, value)
          else next.delete(key)
        }
        if (!('page' in changes)) next.delete('page') // a new filter starts at the first page
        return next
      },
      { replace: true },
    )
    setOpen(null)
  }

  const entries = data?.items ?? []
  const total = data?.total ?? 0
  const pages = Math.max(Math.ceil(total / AUDIT_PAGE_SIZE), 1)
  const filtered = FILTER_KEYS.some((key) => params.get(key))

  return (
    <>
      <PageHeader
        title={tr('Activity log')}
        description={tr(
          'Everything anyone has done in the system, newest first. Entries are recorded automatically and can never be edited or removed. Only administrators can see this page.',
        )}
      />

      <div className="mb-4 grid gap-3 rounded-xl border border-neutral-200 bg-white p-4 sm:grid-cols-2 lg:grid-cols-5">
        <SelectField label={tr('Person')} value={filters.user_id ?? ''} onChange={(e) => update({ user_id: e.target.value })}>
          <option value="">{tr('Everyone')}</option>
          {users?.items.map((user) => (
            <option key={user.id} value={user.id}>
              {user.full_name} ({user.username})
            </option>
          ))}
        </SelectField>
        <SelectField label={tr('Action')} value={filters.action ?? ''} onChange={(e) => update({ action: e.target.value })}>
          <option value="">{tr('Any action')}</option>
          {Object.entries(ACTIONS).map(([value, { label }]) => (
            <option key={value} value={value}>
              {tr(label)}
            </option>
          ))}
        </SelectField>
        <SelectField
          label={tr('About')}
          value={filters.entity_type ?? ''}
          onChange={(e) => update({ entity_type: e.target.value })}
        >
          <option value="">{tr('Anything')}</option>
          {RECORD_TYPES.map(([value, label]) => (
            <option key={value} value={value}>
              {tr(label)}
            </option>
          ))}
        </SelectField>
        <TextField
          label={tr('From')}
          type="date"
          value={filters.date_from ?? ''}
          onChange={(e) => update({ date_from: e.target.value })}
        />
        <TextField
          label={tr('To')}
          type="date"
          value={filters.date_to ?? ''}
          onChange={(e) => update({ date_to: e.target.value })}
        />
      </div>

      <div className="mb-2 flex items-center justify-between gap-3 text-sm text-neutral-600">
        <span>
          {total === 1 ? tr('1 entry') : tr('{count} entries', { count: total.toLocaleString() })}
        </span>
        {filtered && (
          <button
            type="button"
            className="font-medium text-primary-600 hover:underline"
            onClick={() => setParams({}, { replace: true })}
          >
            {tr('Clear filters')}
          </button>
        )}
      </div>

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading the activity log…')}</p>}
      {data && entries.length === 0 && (
        <p className="rounded-xl border border-dashed border-neutral-300 bg-white px-4 py-8 text-center text-sm text-neutral-500">
          {filtered ? tr('Nothing matches these filters.') : tr('Nothing has been recorded yet.')}
        </p>
      )}

      {entries.length > 0 && (
        <div className={`overflow-hidden rounded-xl border border-neutral-200 bg-white ${isPlaceholderData ? 'opacity-60' : ''}`}>
          {/* Table from tablet up; stacked rows on phones. */}
          <table className="hidden w-full text-start text-sm md:table">
            <thead>
              <tr className="border-b border-neutral-200 bg-neutral-50 text-xs text-neutral-500">
                <th className="px-4 py-2.5 font-medium">{tr('When')}</th>
                <th className="px-4 py-2.5 font-medium">{tr('Who')}</th>
                <th className="px-4 py-2.5 font-medium">{tr('Action')}</th>
                <th className="px-4 py-2.5 font-medium">{tr('What happened')}</th>
                <th className="px-4 py-2.5" />
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {entries.map((entry) => (
                <Fragment key={entry.id}>
                  <tr className="align-top hover:bg-neutral-50">
                    <td className="px-4 py-2.5 whitespace-nowrap text-neutral-600 tabular-nums">
                      {when(locale, entry.created_at)}
                    </td>
                    <td className="px-4 py-2.5 text-neutral-900">
                      <Who entry={entry} />
                    </td>
                    <td className="px-4 py-2.5">
                      <Badge action={entry.action} />
                    </td>
                    <td className="px-4 py-2.5 text-neutral-800">
                      {entry.summary}
                      {entry.item && (
                        <Link to={`/inventory/${entry.item.id}`} className="ms-2 text-xs font-medium text-primary-600 hover:underline">
                          {tr('Open item')}
                        </Link>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-end">
                      <button
                        type="button"
                        className="text-xs font-medium whitespace-nowrap text-primary-600 hover:underline"
                        aria-expanded={open === entry.id}
                        onClick={() => setOpen(open === entry.id ? null : entry.id)}
                      >
                        {open === entry.id ? tr('Hide') : tr('Details')}
                      </button>
                    </td>
                  </tr>
                  {open === entry.id && (
                    <tr className="bg-neutral-50">
                      <td colSpan={5} className="px-4 pt-1 pb-4">
                        <Changes entry={entry} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>

          <ul className="divide-y divide-neutral-100 md:hidden">
            {entries.map((entry) => (
              <li key={entry.id} className="p-4">
                <div className="flex items-start justify-between gap-3">
                  <Badge action={entry.action} />
                  <span className="text-xs text-neutral-500 tabular-nums">{when(locale, entry.created_at)}</span>
                </div>
                <p className="mt-2 text-sm text-neutral-900">{entry.summary}</p>
                <p className="mt-1 flex flex-wrap items-center gap-x-3 text-xs text-neutral-600">
                  <Who entry={entry} />
                  {entry.item && (
                    <Link to={`/inventory/${entry.item.id}`} className="font-medium text-primary-600 hover:underline">
                      {tr('Open item')}
                    </Link>
                  )}
                  <button
                    type="button"
                    className="font-medium text-primary-600 hover:underline"
                    aria-expanded={open === entry.id}
                    onClick={() => setOpen(open === entry.id ? null : entry.id)}
                  >
                    {open === entry.id ? tr('Hide') : tr('Details')}
                  </button>
                </p>
                {open === entry.id && (
                  <div className="mt-3">
                    <Changes entry={entry} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}

      {pages > 1 && (
        <nav className="mt-4 flex items-center justify-between gap-3 text-sm" aria-label={tr('Pagination')}>
          <button
            type="button"
            className="rounded-lg border border-neutral-300 bg-white px-3 py-2 font-medium text-neutral-800 hover:bg-neutral-50 disabled:text-neutral-400"
            disabled={page === 0}
            onClick={() => update({ page: page > 1 ? String(page - 1) : '' })}
          >
            {tr('Newer')}
          </button>
          <span className="text-neutral-600">
            {tr('Page {page} of {pages}', { page: page + 1, pages: pages.toLocaleString() })}
          </span>
          <button
            type="button"
            className="rounded-lg border border-neutral-300 bg-white px-3 py-2 font-medium text-neutral-800 hover:bg-neutral-50 disabled:text-neutral-400"
            disabled={page + 1 >= pages}
            onClick={() => update({ page: String(page + 1) })}
          >
            {tr('Older')}
          </button>
        </nav>
      )}
    </>
  )
}
