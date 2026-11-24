import { type ReactNode, useState } from 'react'

import { Button, ErrorNote } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { formatDate, formatMoney, STATUS_LABELS } from '@/features/items/format'
import { StatusBadge } from '@/features/items/StatusBadge'
import type { ItemDetail, Repair } from '@/features/items/types'
import { useAudit, useRepairs, useStatusHistory, useTransfers } from '@/features/lifecycle/api'
import { placeLabel } from '@/features/lifecycle/describe'
import { CloseRepairDialog, VendorDialog } from '@/features/lifecycle/dialogs'
import { errorMessage } from '@/lib/api/client'
import { msg, type Tr, useTr } from '@/lib/i18n/tr'

const dateTime = (value: string, locale: string) =>
  new Intl.DateTimeFormat(locale, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))

/** Shared shell: loading / error / empty states, then a vertical timeline. */
function Timeline<T extends { id: number }>({
  query,
  empty,
  render,
}: {
  query: { data: T[] | undefined; isPending: boolean; isError: boolean; error: unknown }
  empty: string
  render: (entry: T) => { dot?: string; when: string; title: ReactNode; body?: ReactNode }
}) {
  const { tr, language } = useTr()
  if (query.isPending) return <p className="p-5 text-sm text-neutral-500">{tr('Loading…')}</p>
  if (query.isError) {
    return (
      <div className="p-5">
        <ErrorNote>{errorMessage(query.error, undefined, language)}</ErrorNote>
      </div>
    )
  }
  if (!query.data?.length) return <p className="p-6 text-center text-sm text-neutral-500">{empty}</p>

  return (
    <ol className="p-4 sm:p-5">
      {query.data.map((entry, index) => {
        const { dot = 'bg-neutral-400', when, title, body } = render(entry)
        const last = index === query.data!.length - 1
        return (
          <li key={entry.id} className="relative flex gap-3 pb-5 last:pb-0">
            {!last && (
              <span className="absolute top-4 bottom-0 start-[5px] w-px bg-neutral-200" aria-hidden="true" />
            )}
            <span className={`relative mt-1.5 size-[11px] shrink-0 rounded-full ${dot}`} aria-hidden="true" />
            <div className="min-w-0 flex-1">
              <div className="text-xs text-neutral-500">{when}</div>
              <div className="text-sm font-medium break-words text-neutral-900">{title}</div>
              {body && <div className="mt-1 space-y-1 text-sm break-words text-neutral-600">{body}</div>}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

/** `text` is a sentence with {name} in it: "Approved by {name}". */
function By({ text, person, requester }: { text: string; person: string; requester?: string }) {
  const { tr } = useTr()
  return (
    <div className="text-xs text-neutral-500">
      {tr(text, { name: person })}
      {requester && tr(' · requested by {name}', { name: requester })}
    </div>
  )
}

export function RepairsTimeline({ item }: { item: ItemDetail }) {
  const { can } = useAuth()
  const [closing, setClosing] = useState<Repair | null>(null)
  const [vendorOf, setVendorOf] = useState<Repair | null>(null)
  const { tr, locale } = useTr()
  const canClose = can('repairs:log') && item.status !== 'disposed' && !item.deleted_at

  return (
    <>
      <Timeline
        query={useRepairs(item.id)}
        empty={tr('No repairs have been logged for this item.')}
        render={(repair) => ({
          dot: repair.is_open ? 'bg-warning-500' : 'bg-success-600',
          when: formatDate(repair.repair_date, locale),
          title: (
            <span className="flex flex-wrap items-center gap-2">
              {repair.issue}
              {repair.is_open && (
                <span className="rounded-full bg-warning-50 px-2 py-0.5 text-xs font-medium text-warning-800">
                  {tr('Open|repair')}
                </span>
              )}
            </span>
          ),
          body: (
            <>
              {repair.action_taken && <div>{tr('Action: {text}', { text: repair.action_taken })}</div>}
              <div className="flex flex-wrap gap-x-4 gap-y-1">
                {repair.technician && <span>{tr('By: {name}', { name: repair.technician })}</span>}
                {repair.cost !== null && <span>{tr('Cost: {amount}', { amount: formatMoney(repair.cost) })}</span>}
                {repair.downtime_days !== null && (
                  <span>
                    {repair.downtime_days === 1
                      ? tr('Downtime: 1 day')
                      : tr('Downtime: {count} days', { count: repair.downtime_days })}
                  </span>
                )}
              </div>
              {repair.vendor && (
                <div>
                  {tr('Vendor: {name}', { name: repair.vendor })}
                  {repair.vendor_called_on &&
                    tr(' · called {date}', { date: formatDate(repair.vendor_called_on, locale) })}
                  {repair.vendor_attended_on
                    ? tr(' · came {date}', { date: formatDate(repair.vendor_attended_on, locale) })
                    : repair.vendor_called_on && repair.is_open
                      ? tr(' · not come yet')
                      : null}
                </div>
              )}
              <By text={msg('Logged by {name}')} person={repair.logged_by.full_name} />
              {repair.closed_at && (
                <div className="text-xs text-neutral-500">
                  {repair.closed_by
                    ? tr('Closed {date} by {name}', {
                        date: formatDate(repair.closed_at, locale),
                        name: repair.closed_by.full_name,
                      })
                    : tr('Closed {date}', { date: formatDate(repair.closed_at, locale) })}
                </div>
              )}
              {canClose && (
                <div className="mt-1 flex flex-wrap gap-2">
                  {repair.is_open && (
                    <Button variant="secondary" onClick={() => setClosing(repair)}>
                      {tr('Close repair')}
                    </Button>
                  )}
                  <Button variant="secondary" onClick={() => setVendorOf(repair)}>
                    {tr('Vendor details')}
                  </Button>
                </div>
              )}
            </>
          ),
        })}
      />
      {closing && <CloseRepairDialog repair={closing} onClose={() => setClosing(null)} />}
      {vendorOf && <VendorDialog repair={vendorOf} onClose={() => setVendorOf(null)} />}
    </>
  )
}

export function TransfersTimeline({ item }: { item: ItemDetail }) {
  const { tr, locale } = useTr()
  return (
    <Timeline
      query={useTransfers(item.id)}
      empty={tr('This item has not been transferred.')}
      render={(move) => ({
        dot: 'bg-info-600',
        when: dateTime(move.transferred_at, locale),
        title: `${placeLabel(move.from_department, move.from_location)} → ${placeLabel(move.to_department, move.to_location)}`,
        body: (
          <>
            {move.reason && <div>{move.reason}</div>}
            <By
              text={move.requested_by ? msg('Approved by {name}') : msg('By {name}')}
              person={move.transferred_by.full_name}
              requester={move.requested_by?.full_name}
            />
          </>
        ),
      })}
    />
  )
}

export function StatusTimeline({ item }: { item: ItemDetail }) {
  const { tr, locale } = useTr()
  return (
    <Timeline
      query={useStatusHistory(item.id)}
      empty={tr('No status changes yet.')}
      render={(change) => ({
        when: dateTime(change.changed_at, locale),
        title: (
          <span className="flex flex-wrap items-center gap-2">
            {change.old_status ? (
              <>
                <span className="font-normal text-neutral-600">
                  {tr(STATUS_LABELS[change.old_status])} →
                </span>
                <StatusBadge status={change.new_status} />
              </>
            ) : (
              <>
                {tr('Registered as')} <StatusBadge status={change.new_status} />
              </>
            )}
          </span>
        ),
        body: (
          <>
            {change.reason && <div>{change.reason}</div>}
            <By
              text={change.requested_by ? msg('Approved by {name}') : msg('By {name}')}
              person={change.changed_by.full_name}
              requester={change.requested_by?.full_name}
            />
          </>
        ),
      })}
    />
  )
}

function auditValue(value: unknown, tr: Tr): string {
  if (value === null || value === undefined || value === '') return tr('(empty)')
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

const AUDIT_TITLES = {
  create: msg('Record created by {name}'),
  update: msg('Record updated by {name}'),
  delete: msg('Record deleted by {name}'),
}
const AUDIT_DOTS = { create: 'bg-success-600', update: 'bg-neutral-400', delete: 'bg-danger-600' }

export function AuditTimeline({ item }: { item: ItemDetail }) {
  const { can } = useAuth()
  const allowed = can('audit:view')
  const query = useAudit(item.id, allowed)
  const { tr, locale } = useTr()

  if (!allowed) {
    return (
      <p className="p-6 text-center text-sm text-neutral-500">
        {tr('Only administrators can view the audit history.')}
      </p>
    )
  }
  return (
    <Timeline
      query={query}
      empty={tr('No audit entries.')}
      render={(entry) => ({
        dot: AUDIT_DOTS[entry.action],
        when: dateTime(entry.created_at, locale),
        title: tr(AUDIT_TITLES[entry.action], { name: entry.user?.full_name ?? tr('the system') }),
        body: (
          <ul className="space-y-0.5">
            {entry.changes.map((change) => (
              <li key={change.field}>
                <span className="text-neutral-500">{change.field.replaceAll('_', ' ')}:</span>{' '}
                {entry.action === 'update' && (
                  <>
                    <span className="text-neutral-400 line-through">{auditValue(change.before, tr)}</span>
                    {' → '}
                  </>
                )}
                <span className="text-neutral-800">
                  {auditValue(entry.action === 'delete' ? change.before : change.after, tr)}
                </span>
              </li>
            ))}
          </ul>
        ),
      })}
    />
  )
}
