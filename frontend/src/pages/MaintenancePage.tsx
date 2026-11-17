import { type FormEvent, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, SelectField, TextField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { formatDate } from '@/features/items/format'
import {
  KIND_LABELS,
  type MaintenanceDue,
  type MaintenanceFilters,
  useMaintenance,
  useMaintenanceSummary,
  useRecordMaintenance,
} from '@/features/maintenance/api'
import { useDepartments } from '@/features/reference/api'
import { errorMessage, errorMessages } from '@/lib/api/client'

const SHOW = [
  ['overdue', 'Overdue only'],
  ['30', 'Overdue + next 30 days'],
  ['90', 'Overdue + next 90 days'],
  ['365', 'Overdue + next 12 months'],
] as const

const today = () => new Date().toLocaleDateString('en-CA')

/** Red when the deadline has passed, amber inside 30 days, blue further out. */
function urgency(row: MaintenanceDue) {
  if (row.overdue) return { edge: 'border-l-danger-500', text: 'text-danger-700', pill: 'bg-danger-50 text-danger-700' }
  if (row.days_left <= 30) return { edge: 'border-l-warning-500', text: 'text-warning-800', pill: 'bg-warning-100 text-warning-900' }
  return { edge: 'border-l-info-500', text: 'text-info-700', pill: 'bg-info-50 text-info-800' }
}

function when(row: MaintenanceDue): string {
  const days = Math.abs(row.days_left)
  const count = `${days} ${days === 1 ? 'day' : 'days'}`
  if (row.days_left === 0) return 'Due today'
  return row.overdue ? `${count} overdue` : `In ${count}`
}

function Tile({ label, value, tone, active, onClick }: { label: string; value: number | undefined; tone: string; active: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={`rounded-xl border bg-white p-4 text-left hover:border-secondary-600 ${active ? 'border-secondary-600 ring-1 ring-secondary-600' : 'border-neutral-200'}`}
    >
      <div className="text-xs font-medium text-neutral-500">{label}</div>
      <div className={`mt-1 text-3xl font-semibold tabular-nums ${tone}`}>{value?.toLocaleString() ?? '–'}</div>
    </button>
  )
}

function RecordDialog({ row, onClose }: { row: MaintenanceDue; onClose: () => void }) {
  const record = useRecordMaintenance()
  const contract = row.kind === 'amc'
  const [doneOn, setDoneOn] = useState(today())
  const [nextDue, setNextDue] = useState('')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    record.mutate(
      { itemId: row.item.id, kind: row.kind, done_on: contract ? null : doneOn, next_due: nextDue },
      { onSuccess: onClose },
    )
  }

  return (
    <Modal title={contract ? 'Record contract renewal' : `Record ${KIND_LABELS[row.kind].toLowerCase()}`} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm text-neutral-700">
          <span className="font-medium text-neutral-900">{row.item.name}</span>{' '}
          <span className="font-mono text-xs text-neutral-500">{row.item.asset_id}</span>
          <br />
          Was due {formatDate(row.due_date)}.
        </p>
        {!contract && (
          <TextField
            label="Done on *"
            type="date"
            required
            max={today()}
            value={doneOn}
            onChange={(event) => setDoneOn(event.target.value)}
          />
        )}
        <TextField
          label={contract ? 'New contract end date *' : 'Next due on *'}
          type="date"
          required
          min={contract ? today() : doneOn}
          hint={contract ? undefined : 'When this needs doing again.'}
          value={nextDue}
          onChange={(event) => setNextDue(event.target.value)}
        />
        <ErrorNote>{record.isError && errorMessages(record.error).join(' ')}</ErrorNote>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={record.isPending || !nextDue}>
            {record.isPending ? 'Saving…' : 'Save'}
          </Button>
        </div>
      </form>
    </Modal>
  )
}

export function MaintenancePage() {
  const { can, user } = useAuth()
  const everyDepartment = can('inventory:view_all')
  const [params, setParams] = useSearchParams()
  const [recording, setRecording] = useState<MaintenanceDue | null>(null)
  const filters: MaintenanceFilters = {
    show: params.get('show') ?? '90',
    kind: params.get('kind') ?? undefined,
    department_id: params.get('department_id') ?? undefined,
  }
  const { data, isPending, isError, error, isPlaceholderData } = useMaintenance(filters)
  const { data: summary } = useMaintenanceSummary()
  const { data: departments } = useDepartments()

  function update(key: string, value: string) {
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

  const rows = data?.items ?? []
  const overdue = rows.filter((row) => row.overdue)
  const upcoming = rows.filter((row) => !row.overdue)

  const section = (title: string, note: string, list: MaintenanceDue[]) =>
    list.length > 0 && (
      <section>
        <h2 className="mb-2 flex items-baseline gap-2 text-sm font-semibold text-neutral-900">
          {title}
          <span className="font-normal text-neutral-500">
            {list.length} · {note}
          </span>
        </h2>
        <ul className="space-y-2">
          {list.map((row) => {
            const style = urgency(row)
            return (
              <li
                key={`${row.item.id}-${row.kind}`}
                className={`grid gap-x-4 gap-y-2 rounded-xl border border-l-4 border-neutral-200 bg-white py-3 pr-4 pl-4 sm:grid-cols-[minmax(0,1fr)_auto_auto] sm:items-center ${style.edge}`}
              >
                <div className="min-w-0">
                  <Link to={`/inventory/${row.item.id}`} className="font-medium text-neutral-900 hover:underline">
                    {row.item.name}
                  </Link>
                  <div className="truncate text-xs text-neutral-500">
                    <span className="font-mono">{row.item.asset_id}</span> · {row.item.department.name}
                    {row.item.location && ` · ${[row.item.location.block, row.item.location.room].filter(Boolean).join(', ')}`}
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-neutral-600">
                    <span className={`rounded-full px-2 py-0.5 font-medium ${style.pill}`}>{KIND_LABELS[row.kind]}</span>
                    {row.last_done && <span>Last done {formatDate(row.last_done)}</span>}
                  </div>
                </div>
                <div className="sm:text-right">
                  <div className={`text-sm font-semibold ${style.text}`}>{when(row)}</div>
                  <div className="text-xs text-neutral-500">
                    {row.kind === 'amc' ? 'Ends' : 'Due'} {formatDate(row.due_date)}
                  </div>
                </div>
                {can('repairs:log') && (
                  <Button variant="secondary" onClick={() => setRecording(row)}>
                    {row.kind === 'amc' ? 'Record renewal' : 'Record as done'}
                  </Button>
                )}
              </li>
            )
          })}
        </ul>
      </section>
    )

  return (
    <>
      <PageHeader
        title="Maintenance records"
        description={
          everyDepartment
            ? 'Calibrations, services and maintenance contracts that have passed their deadline or are coming up, across the hospital.'
            : `Calibrations, services and maintenance contracts for ${user?.department?.name ?? 'your department'} that have passed their deadline or are coming up.`
        }
      />

      <div className="mb-4 grid grid-cols-3 gap-3">
        <Tile label="Past the deadline" value={summary?.overdue} tone="text-danger-700" active={filters.show === 'overdue'} onClick={() => update('show', 'overdue')} />
        <Tile label="Due in 30 days" value={summary?.due_30} tone="text-warning-800" active={filters.show === '30'} onClick={() => update('show', '30')} />
        <Tile label="Due in 90 days" value={summary?.due_90} tone="text-neutral-900" active={filters.show === '90'} onClick={() => update('show', '90')} />
      </div>

      <div className={`mb-5 grid gap-3 sm:grid-cols-2 ${everyDepartment ? 'lg:grid-cols-3' : ''}`}>
        <SelectField label="Show" value={filters.show} onChange={(event) => update('show', event.target.value)}>
          {SHOW.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </SelectField>
        <SelectField label="Type" value={filters.kind ?? ''} onChange={(event) => update('kind', event.target.value)}>
          <option value="">All types</option>
          {Object.entries(KIND_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </SelectField>
        {everyDepartment && (
          <SelectField label="Department" value={filters.department_id ?? ''} onChange={(event) => update('department_id', event.target.value)}>
            <option value="">All departments</option>
            {departments?.map((department) => (
              <option key={department.id} value={department.id}>
                {department.name}
              </option>
            ))}
          </SelectField>
        )}
      </div>

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">Loading maintenance records…</p>}
      {data && rows.length === 0 && (
        <p className="rounded-xl border border-dashed border-neutral-300 bg-white px-4 py-8 text-center text-sm text-neutral-500">
          {filters.show === 'overdue'
            ? 'Nothing is past its deadline.'
            : 'No maintenance is overdue or coming up in this period.'}{' '}
          Dates come from each item’s calibration, service and maintenance-contract fields.
        </p>
      )}

      <div className={`space-y-6 ${isPlaceholderData ? 'opacity-60' : ''}`}>
        {section('Past the deadline', 'most overdue first', overdue)}
        {section('Coming up', 'soonest first', upcoming)}
      </div>

      {recording && <RecordDialog row={recording} onClose={() => setRecording(null)} />}
    </>
  )
}
