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
import { useTr } from '@/lib/i18n/tr'

function ResolveDialog({ alert, onClose }: { alert: Alert; onClose: () => void }) {
  const { tr, language } = useTr()
  const resolve = useResolveAlert()
  const [note, setNote] = useState('')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    resolve.mutate({ id: alert.id, note: note.trim() || null }, { onSuccess: onClose })
  }

  return (
    <Modal title={tr('Resolve alert')} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <AlertSubject alert={alert} />
        <TextAreaField
          label={tr('What was done? (optional)')}
          maxLength={1000}
          placeholder={tr('e.g. Calibrated by the vendor on 3 March')}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <p className="rounded-lg bg-neutral-50 px-3 py-2 text-sm text-neutral-600">
          {tr(
            'Resolving closes this alert for good. If there is a new date (next calibration, renewed warranty or AMC), record it on the item - a new alert is raised when it comes near.',
          )}
        </p>
        <ErrorNote>{resolve.isError && errorMessage(resolve.error, undefined, language)}</ErrorNote>
        <div className="flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end">
          <Button variant="secondary" onClick={onClose}>
            {tr('Cancel')}
          </Button>
          <Button type="submit" disabled={resolve.isPending}>
            {resolve.isPending ? tr('Saving…') : tr('Resolve')}
          </Button>
        </div>
      </form>
    </Modal>
  )
}

function ClosedNote({ alert }: { alert: Alert }) {
  const { tr, locale } = useTr()
  const date = formatDate(alert.resolved_at, locale)
  return (
    <div className="mt-2 text-xs text-neutral-500">
      {alert.status !== 'resolved'
        ? tr('Closed automatically on {date}', { date })
        : alert.resolved_by
          ? tr('Resolved by {name} on {date}', { name: alert.resolved_by.full_name, date })
          : tr('Resolved on {date}', { date })}
      {alert.note && <span className="block break-words text-neutral-600">“{alert.note}”</span>}
    </div>
  )
}

export function AlertsPage() {
  const { tr, language, locale } = useTr()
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
        title={tr('Alerts')}
        description={tr(
          'Warranties, calibrations, maintenance contracts and services coming due. Checked every day.',
        )}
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
                ? `${tr('Needs attention')}${summary ? ` (${summary.open + summary.acknowledged})` : ''}`
                : tr('Closed')}
            </button>
          ))}
        </div>
        <Button
          variant="secondary"
          disabled={check.isPending}
          onClick={() => check.mutate(undefined)}
        >
          {check.isPending ? tr('Checking…') : tr('Check now')}
        </Button>
      </div>

      {check.isSuccess && (
        <p className="mb-4 rounded-lg bg-success-50 px-3 py-2 text-sm text-success-800" role="status">
          {check.data.created === 1
            ? tr('Checked: 1 new alert')
            : tr('Checked: {count} new alerts', { count: check.data.created })}
          {check.data.dismissed > 0 &&
            tr(', {count} closed because they no longer apply', { count: check.data.dismissed })}
          {tr('.')}
        </p>
      )}
      {check.isError && (
        <div className="mb-4">
          <ErrorNote>{errorMessage(check.error, undefined, language)}</ErrorNote>
        </div>
      )}

      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:max-w-2xl">
        <SelectField
          label={tr('Kind')}
          value={filters.alert_type ?? ''}
          onChange={(e) => change({ alert_type: e.target.value || undefined })}
        >
          <option value="">{tr('All kinds')}</option>
          {(Object.keys(ALERT_LABELS) as AlertType[]).map((type) => (
            <option key={type} value={type}>
              {tr(ALERT_LABELS[type])}
            </option>
          ))}
        </SelectField>
        <SelectField
          label={tr('Department')}
          value={filters.department_id ?? ''}
          onChange={(e) => change({ department_id: e.target.value || undefined })}
        >
          <option value="">{tr('All departments')}</option>
          {departments?.map((department) => (
            <option key={department.id} value={department.id}>
              {department.name}
            </option>
          ))}
        </SelectField>
      </div>

      {isError && <ErrorNote>{errorMessage(error, undefined, language)}</ErrorNote>}
      {acknowledge.isError && <ErrorNote>{errorMessage(acknowledge.error, undefined, language)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {data && alerts.length === 0 && (
        <p className="rounded-xl border border-dashed border-neutral-300 p-8 text-center text-sm text-neutral-600">
          {filters.show === 'active'
            ? tr(
                'Nothing needs attention. Alerts appear here when a date comes within its lead time.',
              )
            : tr('No closed alerts.')}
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
                    {tr('New')}
                  </span>
                )}
                {(alert.status === 'open' || alert.status === 'acknowledged') && (
                  <DueBadge alert={alert} />
                )}
              </div>
            </div>

            {alert.status === 'acknowledged' && (
              <div className="mt-2 text-xs text-neutral-500">
                {alert.acknowledged_by
                  ? tr('Acknowledged by {name} on {date}', {
                      name: alert.acknowledged_by.full_name,
                      date: formatDate(alert.acknowledged_at, locale),
                    })
                  : tr('Acknowledged on {date}', {
                      date: formatDate(alert.acknowledged_at, locale),
                    })}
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
                    {tr('Acknowledge')}
                  </Button>
                )}
                <Button className="flex-1 sm:flex-none" onClick={() => setResolving(alert)}>
                  {tr('Resolve')}
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>

      {pages > 1 && (
        <div className="mt-4 flex items-center justify-between text-sm text-neutral-600">
          <Button variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>
            {tr('Previous')}
          </Button>
          <span>
            {tr('Page {page} of {pages}', { page: page + 1, pages })}
          </span>
          <Button variant="secondary" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>
            {tr('Next')}
          </Button>
        </div>
      )}

      {resolving && <ResolveDialog alert={resolving} onClose={() => setResolving(null)} />}
    </>
  )
}
