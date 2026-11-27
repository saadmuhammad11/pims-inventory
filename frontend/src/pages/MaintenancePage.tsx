import { type FormEvent, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, PartialList, SelectField, TextField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { formatDate } from '@/features/items/format'
import { CloseRepairDialog } from '@/features/lifecycle/dialogs'
import {
  KIND_LABELS,
  type MaintenanceDue,
  type MaintenanceFilters,
  type MaintenanceRepair,
  useMaintenance,
  useMaintenanceRepairs,
  useMaintenanceSummary,
  useRecordMaintenance,
} from '@/features/maintenance/api'
import { placeLabel, useDepartments } from '@/features/reference/api'
import { errorMessage, errorMessages } from '@/lib/api/client'
import { msg, type Tr, useTr } from '@/lib/i18n/tr'

const SHOW = [
  ['overdue', msg('Overdue only')],
  ['30', msg('Overdue + next 30 days')],
  ['90', msg('Overdue + next 90 days')],
  ['365', msg('Overdue + next 12 months')],
] as const

const today = () => new Date().toLocaleDateString('en-CA')

/** Red when the deadline has passed, amber inside 30 days, blue further out. */
function urgency(row: MaintenanceDue) {
  if (row.overdue) return { edge: 'border-s-danger-500', text: 'text-danger-700', pill: 'bg-danger-50 text-danger-700' }
  if (row.days_left <= 30) return { edge: 'border-s-warning-500', text: 'text-warning-800', pill: 'bg-warning-100 text-warning-900' }
  return { edge: 'border-s-info-500', text: 'text-info-700', pill: 'bg-info-50 text-info-800' }
}

function when(row: MaintenanceDue, tr: Tr): string {
  const count = Math.abs(row.days_left)
  if (row.days_left === 0) return tr('Due today')
  if (row.overdue) return count === 1 ? tr('1 day overdue') : tr('{count} days overdue', { count })
  return count === 1 ? tr('In 1 day') : tr('In {count} days', { count })
}

const RECORD_TITLE = {
  calibration: msg('Record calibration'),
  service: msg('Record service'),
  amc: msg('Record contract renewal'),
}

function Tile({ label, value, tone, active, onClick }: { label: string; value: number | undefined; tone: string; active: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={`rounded-xl border bg-white p-4 text-start hover:border-secondary-600 ${active ? 'border-secondary-600 ring-1 ring-secondary-600' : 'border-neutral-200'}`}
    >
      <div className="text-xs font-medium text-neutral-500">{label}</div>
      <div className={`mt-1 text-3xl font-semibold tabular-nums ${tone}`}>{value?.toLocaleString() ?? '–'}</div>
    </button>
  )
}

function RecordDialog({ row, onClose }: { row: MaintenanceDue; onClose: () => void }) {
  const { tr, locale } = useTr()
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
    <Modal title={tr(RECORD_TITLE[row.kind])} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm text-neutral-700">
          <span className="font-medium text-neutral-900">{row.item.name}</span>{' '}
          <span className="font-mono text-xs text-neutral-500" dir="ltr">
            {row.item.asset_id}
          </span>
          <br />
          {tr('Was due {date}.', { date: formatDate(row.due_date, locale) })}
        </p>
        {!contract && (
          <TextField
            label={tr('Done on *')}
            type="date"
            required
            max={today()}
            value={doneOn}
            onChange={(event) => setDoneOn(event.target.value)}
          />
        )}
        <TextField
          label={contract ? tr('New contract end date *') : tr('Next due on *')}
          type="date"
          required
          min={contract ? today() : doneOn}
          hint={contract ? undefined : tr('When this needs doing again.')}
          value={nextDue}
          onChange={(event) => setNextDue(event.target.value)}
        />
        <ErrorNote>{record.isError && errorMessages(record.error).join(' ')}</ErrorNote>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            {tr('Cancel')}
          </Button>
          <Button type="submit" disabled={record.isPending || !nextDue}>
            {record.isPending ? tr('Saving…') : tr('Save')}
          </Button>
        </div>
      </form>
    </Modal>
  )
}

function Repairs({
  departmentId,
  state,
  onClose,
}: {
  departmentId?: string
  state: 'open' | 'closed'
  onClose: (repair: MaintenanceRepair) => void
}) {
  const { can } = useAuth()
  const { tr, locale, language } = useTr()
  const { data, isPending, isError, error } = useMaintenanceRepairs(state, departmentId)
  const rows = data?.items ?? []
  return (
    <section>
      {isError && <ErrorNote>{errorMessage(error, undefined, language)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading repairs…')}</p>}
      <PartialList page={data} />
      {data && rows.length === 0 && (
        <p className="rounded-xl border border-dashed border-neutral-300 bg-white px-4 py-8 text-center text-sm text-neutral-500">
          {state === 'open' ? tr('No item is under repair.') : tr('No repairs have been closed yet.')}
        </p>
      )}
      <ul className="space-y-2">
        {rows.map((repair) => (
          <li
            key={repair.id}
            className={`grid gap-x-4 gap-y-2 rounded-xl border border-s-4 border-neutral-200 bg-white px-4 py-3 sm:grid-cols-[minmax(0,1fr)_auto_auto] sm:items-center ${
              repair.is_open ? 'border-s-warning-500' : 'border-s-success-500'
            }`}
          >
            <div className="min-w-0">
              <Link to={`/inventory/${repair.item.id}`} className="font-medium text-neutral-900 hover:underline">
                {repair.item.name}
              </Link>
              <div className="truncate text-xs text-neutral-500">
                <span className="font-mono" dir="ltr">
                  {repair.item.asset_id}
                </span>{' '}
                · {repair.item.department.name}
                {` · ${placeLabel(repair.item.location, tr)}`}
              </div>
              <p className="mt-1.5 text-sm break-words text-neutral-700">{repair.issue}</p>
              {(repair.vendor || repair.technician) && (
                <p className="text-xs text-neutral-500">{repair.vendor ?? repair.technician}</p>
              )}
            </div>
            <div className="sm:text-end">
              <div className={`text-sm font-semibold ${repair.is_open ? 'text-warning-800' : 'text-success-700'}`}>
                {repair.is_open
                  ? repair.days_open === 1
                    ? tr('Open 1 day')
                    : tr('Open {count} days', { count: repair.days_open })
                  : tr('Closed')}
              </div>
              <div className="text-xs text-neutral-500">
                {tr('Logged {date}', { date: formatDate(repair.repair_date, locale) })}
              </div>
            </div>
            {repair.is_open && can('repairs:log') && (
              <Button variant="secondary" onClick={() => onClose(repair)}>
                {tr('Close repair')}
              </Button>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

export function MaintenancePage() {
  const { can, user } = useAuth()
  const { tr, language, locale } = useTr()
  const everyDepartment = can('inventory:view_all')
  const [params, setParams] = useSearchParams()
  const [recording, setRecording] = useState<MaintenanceDue | null>(null)
  const [closing, setClosing] = useState<MaintenanceRepair | null>(null)
  const view = params.get('view') ?? 'due'
  const repairView = view === 'repairs' || view === 'closed'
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
                className={`grid gap-x-4 gap-y-2 rounded-xl border border-s-4 border-neutral-200 bg-white px-4 py-3 sm:grid-cols-[minmax(0,1fr)_auto_auto] sm:items-center ${style.edge}`}
              >
                <div className="min-w-0">
                  <Link to={`/inventory/${row.item.id}`} className="font-medium text-neutral-900 hover:underline">
                    {row.item.name}
                  </Link>
                  <div className="truncate text-xs text-neutral-500">
                    <span className="font-mono" dir="ltr">
                      {row.item.asset_id}
                    </span>{' '}
                    · {row.item.department.name}
                    {` · ${placeLabel(row.item.location, tr)}`}
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-neutral-600">
                    <span className={`rounded-full px-2 py-0.5 font-medium ${style.pill}`}>{tr(KIND_LABELS[row.kind])}</span>
                    {row.last_done && <span>{tr('Last done {date}', { date: formatDate(row.last_done, locale) })}</span>}
                  </div>
                </div>
                <div className="sm:text-end">
                  <div className={`text-sm font-semibold ${style.text}`}>{when(row, tr)}</div>
                  <div className="text-xs text-neutral-500">
                    {row.kind === 'amc'
                      ? tr('Ends {date}', { date: formatDate(row.due_date, locale) })
                      : tr('Due {date}', { date: formatDate(row.due_date, locale) })}
                  </div>
                </div>
                {can('repairs:log') && (
                  <Button variant="secondary" onClick={() => setRecording(row)}>
                    {row.kind === 'amc' ? tr('Record renewal') : tr('Record as done')}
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
        title={tr('Maintenance records')}
        description={
          everyDepartment
            ? tr(
                'Repairs, and calibrations, services and maintenance contracts that have passed their deadline or are coming up, across the hospital.',
              )
            : tr(
                'Repairs, and calibrations, services and maintenance contracts for {department} that have passed their deadline or are coming up.',
                { department: user?.department?.name ?? tr('your department') },
              )
        }
      />

      <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Tile label={tr('Under repair')} value={summary?.open_repairs} tone="text-warning-800" active={view === 'repairs'} onClick={() => update('view', 'repairs')} />
        <Tile label={tr('Past the deadline')} value={summary?.overdue} tone="text-danger-700" active={!repairView && filters.show === 'overdue'} onClick={() => setParams((current) => { const next = new URLSearchParams(current); next.delete('view'); next.set('show', 'overdue'); return next }, { replace: true })} />
        <Tile label={tr('Due in 30 days')} value={summary?.due_30} tone="text-warning-800" active={!repairView && filters.show === '30'} onClick={() => setParams((current) => { const next = new URLSearchParams(current); next.delete('view'); next.set('show', '30'); return next }, { replace: true })} />
        <Tile label={tr('Due in 90 days')} value={summary?.due_90} tone="text-neutral-900" active={!repairView && filters.show === '90'} onClick={() => setParams((current) => { const next = new URLSearchParams(current); next.delete('view'); next.set('show', '90'); return next }, { replace: true })} />
      </div>

      <div className="mb-4 flex flex-wrap gap-2" role="tablist">
        {(
          [
            ['due', msg('Due dates')],
            ['repairs', msg('Open repairs')],
            ['closed', msg('Closed repairs')],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={view === key}
            onClick={() => update('view', key === 'due' ? '' : key)}
            className={`rounded-full px-3 py-1.5 text-sm font-medium ${
              view === key ? 'bg-secondary-600 text-white' : 'bg-neutral-100 text-neutral-700 hover:bg-neutral-200'
            }`}
          >
            {tr(label)}
          </button>
        ))}
      </div>

      {repairView ? (
        <>
          {everyDepartment && (
            <div className="mb-5 sm:w-72">
              <SelectField label={tr('Department')} value={filters.department_id ?? ''} onChange={(event) => update('department_id', event.target.value)}>
                <option value="">{tr('All departments')}</option>
                {departments?.map((department) => (
                  <option key={department.id} value={department.id}>
                    {department.name}
                  </option>
                ))}
              </SelectField>
            </div>
          )}
          <Repairs
            state={view === 'closed' ? 'closed' : 'open'}
            departmentId={filters.department_id}
            onClose={setClosing}
          />
        </>
      ) : (
      <>
      <div className={`mb-5 grid gap-3 sm:grid-cols-2 ${everyDepartment ? 'lg:grid-cols-3' : ''}`}>
        <SelectField label={tr('Show|filter')} value={filters.show} onChange={(event) => update('show', event.target.value)}>
          {SHOW.map(([value, label]) => (
            <option key={value} value={value}>
              {tr(label)}
            </option>
          ))}
        </SelectField>
        <SelectField label={tr('Type')} value={filters.kind ?? ''} onChange={(event) => update('kind', event.target.value)}>
          <option value="">{tr('All types')}</option>
          {Object.entries(KIND_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {tr(label)}
            </option>
          ))}
        </SelectField>
        {everyDepartment && (
          <SelectField label={tr('Department')} value={filters.department_id ?? ''} onChange={(event) => update('department_id', event.target.value)}>
            <option value="">{tr('All departments')}</option>
            {departments?.map((department) => (
              <option key={department.id} value={department.id}>
                {department.name}
              </option>
            ))}
          </SelectField>
        )}
      </div>

      {isError && <ErrorNote>{errorMessage(error, undefined, language)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading maintenance records…')}</p>}
      <PartialList page={data} />
      {data && rows.length === 0 && (
        <p className="rounded-xl border border-dashed border-neutral-300 bg-white px-4 py-8 text-center text-sm text-neutral-500">
          {filters.show === 'overdue'
            ? tr('Nothing is past its deadline.')
            : tr('No maintenance is overdue or coming up in this period.')}{' '}
          {tr('Dates come from each item’s calibration, service and maintenance-contract fields.')}
        </p>
      )}

      <div className={`space-y-6 ${isPlaceholderData ? 'opacity-60' : ''}`}>
        {section(tr('Past the deadline'), tr('most overdue first'), overdue)}
        {section(tr('Coming up'), tr('soonest first'), upcoming)}
      </div>
      </>
      )}

      {recording && <RecordDialog row={recording} onClose={() => setRecording(null)} />}
      {closing && <CloseRepairDialog repair={closing} onClose={() => setClosing(null)} />}
    </>
  )
}
