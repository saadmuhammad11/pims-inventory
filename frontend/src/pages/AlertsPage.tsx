import { type FormEvent, useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, SelectField, TextAreaField } from '@/components/ui'
import { AlertSubject, DueBadge } from '@/features/alerts/AlertRow'
import {
  type Alert,
  ALERT_LABELS,
  ALERT_PAGE_SIZE,
  type AlertFilters,
  type AlertType,
  useAcknowledgeAlert,
  useAlerts,
  useAlertSummary,
  useResolveAlert,
  useRunAlertCheck,
} from '@/features/alerts/api'
import { formatDate } from '@/features/items/format'
import { useDepartments } from '@/features/reference/api'
import { errorMessage } from '@/lib/api/client'

function ResolveDialog({ alert, onClose }: { alert: Alert; onClose: () => void }) {
  const resolve = useResolveAlert()
  const [note, setNote] = useState('')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    resolve.mutate({ id: alert.id, note: note.trim() || null }, { onSuccess: onClose })
  }

  return (
    <Modal title="Resolve alert" onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <AlertSubject alert={alert} />
        <TextAreaField
          label="What was done? (optional)"
          maxLength={1000}
          placeholder="e.g. Calibrated by the vendor on 3 March"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <p className="rounded-lg bg-neutral-50 px-3 py-2 text-sm text-neutral-600">
          Resolving closes this alert for good. If there is a new date (next calibration, renewed
          warranty or AMC), record it on the item - a new alert is raised when it comes near.
        </p>
        <ErrorNote>{resolve.isError && errorMessage(resolve.error)}</ErrorNote>
        <div className="flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={resolve.isPending}>
            {resolve.isPending ? 'Saving…' : 'Resolve'}
          </Button>
        </div>
      </form>
    </Modal>
  )
}

function ClosedNote({ alert }: { alert: Alert }) {
  return (
    <div className="mt-2 text-xs text-neutral-500">
      {alert.status === 'resolved'
        ? `Resolved${alert.resolved_by ? ` by ${alert.resolved_by.full_name}` : ''} on ${formatDate(alert.resolved_at)}`
        : `Closed automatically on ${formatDate(alert.resolved_at)}`}
      {alert.note && <span className="block break-words text-neutral-600">“{alert.note}”</span>}
    </div>
  )
}

export function AlertsPage() {
  const [filters, setFilters] = useState<AlertFilters>({ show: 'active' })
  const [page, setPage] = useState(0)
  const [resolving, setResolving] = useState<Alert | null>(null)
  const { data, isPending, isError, error, isPlaceholderData } = useAlerts(filters, page)
  const summary = useAlertSummary(true).data
  const { data: departments } = useDepartments()
  const acknowledge = useAcknowledgeAlert()
  const check = useRunAlertCheck()

  const alerts = data?.items ?? []
  const total = data?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / ALERT_PAGE_SIZE))

  function change(next: Partial<AlertFilters>) {
    setFilters((current) => ({ ...current, ...next }))
    setPage(0)
  }

  return (
    <>
      <PageHeader
        title="Alerts"
        description="Warranties, calibrations, maintenance contracts and services coming due. Checked every day."
      />

      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="inline-flex self-start rounded-lg border border-neutral-300 bg-white p-0.5" role="group">
          {(['active', 'closed'] as const).map((option) => (
            <button
              key={option}
              type="button"
              aria-pressed={filters.show === option}
              onClick={() => change({ show: option })}
              className={`rounded-md px-4 py-2 text-sm font-medium ${
                filters.show === option ? 'bg-neutral-900 text-white' : 'text-neutral-600 hover:bg-neutral-100'
              }`}
            >
              {option === 'active'
                ? `Needs attention${summary ? ` (${summary.open + summary.acknowledged})` : ''}`
                : 'Closed'}
            </button>
          ))}
        </div>
        <Button
          variant="secondary"
          disabled={check.isPending}
          onClick={() => check.mutate(undefined)}
        >
          {check.isPending ? 'Checking…' : 'Check now'}
        </Button>
      </div>

      {check.isSuccess && (
        <p className="mb-4 rounded-lg bg-success-50 px-3 py-2 text-sm text-success-800" role="status">
          Checked: {check.data.created} new {check.data.created === 1 ? 'alert' : 'alerts'}
          {check.data.dismissed > 0 && `, ${check.data.dismissed} closed because they no longer apply`}.
        </p>
      )}
      {check.isError && (
        <div className="mb-4">
          <ErrorNote>{errorMessage(check.error)}</ErrorNote>
        </div>
      )}

      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:max-w-2xl">
        <SelectField
          label="Kind"
          value={filters.alert_type ?? ''}
          onChange={(e) => change({ alert_type: e.target.value || undefined })}
        >
          <option value="">All kinds</option>
          {(Object.keys(ALERT_LABELS) as AlertType[]).map((type) => (
            <option key={type} value={type}>
              {ALERT_LABELS[type]}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Department"
          value={filters.department_id ?? ''}
          onChange={(e) => change({ department_id: e.target.value || undefined })}
        >
          <option value="">All departments</option>
          {departments?.map((department) => (
            <option key={department.id} value={department.id}>
              {department.name}
            </option>
          ))}
        </SelectField>
      </div>

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {acknowledge.isError && <ErrorNote>{errorMessage(acknowledge.error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">Loading…</p>}
      {data && alerts.length === 0 && (
        <p className="rounded-xl border border-dashed border-neutral-300 p-8 text-center text-sm text-neutral-600">
          {filters.show === 'active'
            ? 'Nothing needs attention. Alerts appear here when a date comes within its lead time.'
            : 'No closed alerts.'}
        </p>
      )}

      <ul className={`space-y-3 ${isPlaceholderData ? 'opacity-60' : ''}`}>
        {alerts.map((alert) => (
          <li
            key={alert.id}
            className={`rounded-xl border bg-white p-4 ${
              alert.status === 'open' ? 'border-warning-300' : 'border-neutral-200'
            }`}
          >
            <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
              <AlertSubject alert={alert} />
              <div className="flex shrink-0 flex-wrap items-center gap-2">
                {alert.status === 'open' && (
                  <span className="rounded-full bg-warning-100 px-2 py-0.5 text-xs font-medium text-warning-900">
                    New
                  </span>
                )}
                {(alert.status === 'open' || alert.status === 'acknowledged') && (
                  <DueBadge alert={alert} />
                )}
              </div>
            </div>

            {alert.status === 'acknowledged' && (
              <div className="mt-2 text-xs text-neutral-500">
                Acknowledged
                {alert.acknowledged_by && ` by ${alert.acknowledged_by.full_name}`} on{' '}
                {formatDate(alert.acknowledged_at)}
              </div>
            )}
            {(alert.status === 'resolved' || alert.status === 'dismissed') && (
              <ClosedNote alert={alert} />
            )}

            {(alert.status === 'open' || alert.status === 'acknowledged') && (
              <div className="mt-3 flex gap-2 border-t border-neutral-100 pt-3">
                {alert.status === 'open' && (
                  <Button
                    variant="secondary"
                    className="flex-1 sm:flex-none"
                    disabled={acknowledge.isPending}
                    onClick={() => acknowledge.mutate(alert.id)}
                  >
                    Acknowledge
                  </Button>
                )}
                <Button className="flex-1 sm:flex-none" onClick={() => setResolving(alert)}>
                  Resolve
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>

      {pages > 1 && (
        <div className="mt-4 flex items-center justify-between text-sm text-neutral-600">
          <Button variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>
            Previous
          </Button>
          <span>
            Page {page + 1} of {pages}
          </span>
          <Button variant="secondary" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>
            Next
          </Button>
        </div>
      )}

      {resolving && <ResolveDialog alert={resolving} onClose={() => setResolving(null)} />}
    </>
  )
}
