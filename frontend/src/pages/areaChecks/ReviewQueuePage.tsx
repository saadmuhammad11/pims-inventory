import { type FormEvent, useState } from 'react'
import { Link } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, SelectField, TextAreaField, TextField } from '@/components/ui'
import { DOMAINS, SEVERITIES, type Severity, useAllLocations } from '@/features/areaChecks/api'
import { PhotoWithBoxes } from '@/features/areaChecks/PhotoWithBoxes'
import {
  type Flag,
  type FlagFilters,
  type Queue,
  groupFlags,
  percent,
  useConfirmFlag,
  useCorrectLocation,
  useFailedSubmissions,
  useFlags,
  useReanalyse,
  useRejectFlag,
  useReviewSummary,
} from '@/features/areaChecks/review'
import { SeverityBadge } from '@/features/areaChecks/SeverityBadge'
import { EmptyState, FormActions, LINK } from '@/features/reference/adminUi'
import { locationLabel, useDepartments } from '@/features/reference/api'
import { useUsers } from '@/features/users/api'
import { api, errorMessage } from '@/lib/api/client'

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })

function QueuePanel({ queue }: { queue: Queue }) {
  const failed = useFailedSubmissions()
  const reanalyse = useReanalyse()
  const [open, setOpen] = useState(false)
  const figures = [
    { label: 'Waiting', value: queue.queued },
    { label: 'Being analysed', value: queue.running },
    { label: 'Done in the last hour', value: queue.analysed_last_hour },
    {
      label: 'Average time',
      value: queue.average_seconds === null ? '-' : `${queue.average_seconds} s`,
    },
  ]
  return (
    <section className="mb-6 rounded-xl border border-neutral-200 bg-white p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-semibold text-neutral-900">Analysis queue</h2>
        <p className="text-xs text-neutral-500">
          {queue.ai_enabled
            ? `${queue.model} · ${queue.workers} at a time`
            : 'No vision model is configured: photos cannot be analysed.'}
        </p>
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {figures.map((figure) => (
          <div key={figure.label} className="rounded-lg bg-neutral-50 px-3 py-2">
            <dt className="text-xs text-neutral-500">{figure.label}</dt>
            <dd className="text-xl font-semibold text-neutral-900 tabular-nums">{figure.value}</dd>
          </div>
        ))}
      </dl>
      {queue.failed > 0 && (
        <div className="mt-3 rounded-lg bg-warning-50 px-3 py-2 text-sm text-warning-900">
          {queue.failed} check{queue.failed === 1 ? '' : 's'} could not be analysed.{' '}
          <button type="button" className={LINK} onClick={() => setOpen(!open)}>
            {open ? 'Hide' : 'Show'}
          </button>
          {open && (
            <ul className="mt-2 space-y-2">
              <ErrorNote>{reanalyse.isError && errorMessage(reanalyse.error)}</ErrorNote>
              {failed.data?.map((submission) => (
                <li key={submission.id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <span className="font-medium">{locationLabel(submission.location)}</span>
                  <span className="text-xs">{when(submission.created_at)}</span>
                  <span className="flex-1 text-xs">{submission.error}</span>
                  <button
                    type="button"
                    className={LINK}
                    disabled={reanalyse.isPending}
                    onClick={() => reanalyse.mutate(submission.id)}
                  >
                    Run again
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}

interface FoundItem {
  id: number
  asset_id: string
  name: string
}

function ConfirmDialog({ flag, onClose }: { flag: Flag; onClose: () => void }) {
  const confirm = useConfirmFlag()
  const { data: users } = useUsers('')
  const [severity, setSeverity] = useState<Severity>(flag.severity)
  const [assignee, setAssignee] = useState('')
  const [note, setNote] = useState('')
  const [assetId, setAssetId] = useState('')
  const [item, setItem] = useState<FoundItem | null>(null)
  const [itemError, setItemError] = useState<string | null>(null)
  const [repair, setRepair] = useState(false)
  const attaching = flag.open_issue_id !== null
  const equipment = flag.checklist_item.domain === 'equipment'

  async function findItem() {
    setItemError(null)
    setItem(null)
    try {
      setItem(
        await api.get<FoundItem>(`/items/by-asset-id/${encodeURIComponent(assetId.trim())}`),
      )
    } catch (caught) {
      setItemError(errorMessage(caught, 'No item has that asset id.'))
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    confirm.mutate(
      {
        id: flag.id,
        severity,
        note: note.trim() || null,
        assignee_id: assignee ? Number(assignee) : null,
        item_id: item?.id ?? null,
        create_repair: Boolean(item) && repair,
      },
      { onSuccess: onClose },
    )
  }

  return (
    <Modal title={attaching ? 'Add to the open issue' : 'Confirm: raise an issue'} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm text-neutral-600">
          <span className="font-mono font-medium text-neutral-900">{flag.checklist_item.code}</span>{' '}
          {flag.checklist_item.title} at <strong>{locationLabel(flag.location)}</strong>.
        </p>
        {attaching ? (
          <p className="rounded-lg bg-info-50 px-3 py-2 text-sm text-info-800">
            This problem is already issue #{flag.open_issue_id} at this location. The photo will be
            added to it as more evidence; no second issue is opened.
          </p>
        ) : (
          <>
            <SelectField
              label="Severity"
              value={severity}
              onChange={(e) => setSeverity(e.target.value as Severity)}
              hint="Sets how long there is to resolve it."
            >
              {SEVERITIES.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </SelectField>
            <SelectField
              label="Assign to"
              value={assignee}
              onChange={(e) => setAssignee(e.target.value)}
            >
              <option value="">Nobody yet</option>
              {users?.items
                .filter((u) => u.is_active)
                .map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.full_name}
                    {u.department ? ` (${u.department.name})` : ''}
                  </option>
                ))}
            </SelectField>
          </>
        )}
        {equipment && (
          <div className="space-y-2 rounded-lg border border-neutral-200 p-3">
            <div className="flex items-end gap-2">
              <div className="flex-1">
                <TextField
                  label="Inventory item (asset id)"
                  placeholder="PIMS-MED-2026-000123"
                  value={assetId}
                  onChange={(e) => setAssetId(e.target.value)}
                />
              </div>
              <Button variant="secondary" onClick={findItem} disabled={!assetId.trim()}>
                Find
              </Button>
            </div>
            <ErrorNote>{itemError}</ErrorNote>
            {item && (
              <>
                <p className="text-sm text-neutral-800">
                  <span className="font-mono">{item.asset_id}</span> · {item.name}
                </p>
                <label className="flex items-center gap-2 text-sm text-neutral-800">
                  <input
                    type="checkbox"
                    className="size-4 accent-secondary-600"
                    checked={repair}
                    onChange={(e) => setRepair(e.target.checked)}
                  />
                  Also log a repair for this item
                </label>
              </>
            )}
          </div>
        )}
        <TextAreaField
          label="Note (optional)"
          maxLength={1000}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <ErrorNote>{confirm.isError && errorMessage(confirm.error)}</ErrorNote>
        <FormActions
          onCancel={onClose}
          submitLabel={attaching ? 'Add as evidence' : 'Raise issue'}
          pending={confirm.isPending}
        />
      </form>
    </Modal>
  )
}

function RejectDialog({ flag, onClose }: { flag: Flag; onClose: () => void }) {
  const reject = useRejectFlag()
  const [note, setNote] = useState('')
  function onSubmit(event: FormEvent) {
    event.preventDefault()
    reject.mutate({ id: flag.id, note: note.trim() || null }, { onSuccess: onClose })
  }
  return (
    <Modal title="Reject as a false positive" onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm text-neutral-600">
          The model was wrong about{' '}
          <strong>
            {flag.checklist_item.code} {flag.checklist_item.title}
          </strong>{' '}
          in this photo. Your decision is recorded and counts in the accuracy report.
        </p>
        <TextAreaField
          label="What did it get wrong? (optional)"
          maxLength={1000}
          hint="Helps when the wording of the checklist item is tuned later."
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <ErrorNote>{reject.isError && errorMessage(reject.error)}</ErrorNote>
        <FormActions onCancel={onClose} submitLabel="Reject" pending={reject.isPending} danger />
      </form>
    </Modal>
  )
}

type Dialog = { kind: 'confirm' | 'reject' | 'move'; flag: Flag }

/** The person was somewhere else: record the check for the right place. */
function MoveDialog({ flag, onClose }: { flag: Flag; onClose: () => void }) {
  const move = useCorrectLocation()
  const { data: locations = [] } = useAllLocations()
  const { data: departments = [] } = useDepartments()
  const [locationId, setLocationId] = useState('')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    move.mutate(
      { id: flag.submission_id, location_id: Number(locationId) },
      { onSuccess: onClose },
    )
  }

  return (
    <Modal title="Change location" onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm text-neutral-700">
          This check from {flag.submitted_by.full_name} is recorded for{' '}
          <strong>{locationLabel(flag.location)}</strong>. Choose where it was really taken. If
          that is a different kind of area, the photo is analysed again against that area’s
          checklist and these flags are replaced.
        </p>
        <SelectField
          label="Taken at *"
          required
          value={locationId}
          onChange={(e) => setLocationId(e.target.value)}
        >
          <option value="">Choose a location</option>
          {departments.map((department) => {
            const rows = locations.filter(
              (l) => l.department_id === department.id && l.id !== flag.location.id,
            )
            if (rows.length === 0) return null
            return (
              <optgroup key={department.id} label={department.name}>
                {rows.map((location) => (
                  <option key={location.id} value={location.id}>
                    {locationLabel(location)}
                  </option>
                ))}
              </optgroup>
            )
          })}
        </SelectField>
        <ErrorNote>{move.isError && errorMessage(move.error)}</ErrorNote>
        <FormActions onCancel={onClose} submitLabel="Change location" pending={move.isPending} />
      </form>
    </Modal>
  )
}

function Group({ flags, onAct }: { flags: Flag[]; onAct: (dialog: Dialog) => void }) {
  const [active, setActive] = useState<number | null>(null)
  const first = flags[0]
  const photos = [...new Map(flags.map((flag) => [flag.photo.id, flag.photo])).values()]
  const people = [...new Set(flags.map((flag) => flag.submitted_by.full_name))]

  return (
    <li className="rounded-xl border border-neutral-200 bg-white p-4">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-semibold text-neutral-900">{locationLabel(first.location)}</h3>
        <p className="text-xs text-neutral-500">
          {when(first.created_at)} · {photos.length} photo{photos.length === 1 ? '' : 's'} from{' '}
          {people.join(', ')}
        </p>
      </div>
      <div className="space-y-5">
        {photos.map((photo) => {
          const own = flags.filter((flag) => flag.photo.id === photo.id)
          return (
            <div key={photo.id} className="grid gap-4 lg:grid-cols-2">
              <PhotoWithBoxes
                photoId={photo.id}
                alt={`Photo of ${locationLabel(first.location)}`}
                purged={photo.purged_at !== null}
                regions={own.map((flag) => ({
                  box: flag.box,
                  label: flag.checklist_item.code,
                  severity: flag.severity,
                  uncertain: flag.low_confidence,
                  active: active === flag.id,
                }))}
              />
              <ul className="space-y-3">
                <li className="text-xs text-neutral-500">
                  From {own[0].submitted_by.full_name}.{' '}
                  <button
                    type="button"
                    className={LINK}
                    onClick={() => onAct({ kind: 'move', flag: own[0] })}
                  >
                    Wrong place? Change location
                  </button>
                </li>
                {own.map((flag) => (
                  <li
                    key={flag.id}
                    className="rounded-lg border border-neutral-200 p-3"
                    onMouseEnter={() => setActive(flag.id)}
                    onMouseLeave={() => setActive(null)}
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-medium text-neutral-500">
                        {flag.checklist_item.code}
                      </span>
                      <span className="text-sm font-medium text-neutral-900">
                        {flag.checklist_item.title}
                      </span>
                      <SeverityBadge severity={flag.severity} />
                    </div>
                    <p className="mt-1 text-sm text-neutral-700">{flag.description}</p>
                    {flag.checklist_item.source_reference && (
                      <p className="mt-1 text-xs text-neutral-500">
                        <span className="font-medium text-neutral-600">Standard:</span>{' '}
                        {flag.checklist_item.source_reference}
                      </p>
                    )}
                    <p className="mt-1 text-xs text-neutral-500">
                      Confidence {percent(flag.confidence)}
                      {flag.low_confidence && (
                        <span className="ml-2 rounded-full bg-neutral-200 px-2 py-0.5 font-medium text-neutral-700">
                          Low confidence
                        </span>
                      )}
                    </p>
                    {flag.open_issue_id !== null && (
                      <p className="mt-1 text-xs text-info-700">
                        Already open as{' '}
                        <Link className="underline" to={`/area-checks/issues/${flag.open_issue_id}`}>
                          issue #{flag.open_issue_id}
                        </Link>
                      </p>
                    )}
                    <div className="mt-3 flex gap-2">
                      <Button
                        className="px-3 py-1.5"
                        onClick={() => onAct({ kind: 'confirm', flag })}
                      >
                        {flag.open_issue_id !== null ? 'Add to issue' : 'Confirm'}
                      </Button>
                      <Button
                        variant="secondary"
                        className="px-3 py-1.5"
                        onClick={() => onAct({ kind: 'reject', flag })}
                      >
                        False positive
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )
        })}
      </div>
    </li>
  )
}

export function ReviewQueuePage() {
  const [filters, setFilters] = useState<FlagFilters>({})
  const { data: summary } = useReviewSummary()
  const { data, isPending, isError, error } = useFlags(filters)
  const { data: departments = [] } = useDepartments()
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const set = (key: keyof FlagFilters) => (event: { target: { value: string } }) =>
    setFilters({ ...filters, [key]: event.target.value || undefined })
  const groups = groupFlags(data?.items ?? [])

  return (
    <>
      <PageHeader
        title="Review queue"
        description="What the model flagged in area-check photos. Confirm what is real; reject what is not."
      />
      {summary && summary.locations_without_area_type > 0 && (
        <p className="mb-4 rounded-xl bg-warning-50 px-4 py-3 text-sm text-warning-900">
          {summary.locations_without_area_type} location
          {summary.locations_without_area_type === 1 ? ' has' : 's have'} no area type, so photos
          taken there cannot be analysed.{' '}
          <Link to="/area-checks/settings?tab=areas" className={LINK}>
            Set area types
          </Link>{' '}
          - checks already sent from those places are then analysed automatically.
        </p>
      )}
      {summary && <QueuePanel queue={summary.queue} />}

      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <SelectField label="Severity" value={filters.severity ?? ''} onChange={set('severity')}>
          <option value="">Any</option>
          {SEVERITIES.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Department"
          value={filters.department_id ?? ''}
          onChange={set('department_id')}
        >
          <option value="">Any</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </SelectField>
        <SelectField label="Group" value={filters.domain ?? ''} onChange={set('domain')}>
          <option value="">Any</option>
          {DOMAINS.map((d) => (
            <option key={d.value} value={d.value}>
              {d.label}
            </option>
          ))}
        </SelectField>
      </div>

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">Loading…</p>}
      {data && data.total === 0 && <EmptyState>Nothing is waiting for review.</EmptyState>}
      {data && data.total > data.items.length && (
        <p className="mb-3 text-sm text-neutral-600">
          Showing the first {data.items.length} of {data.total} flags.
        </p>
      )}
      <ul className="space-y-4">
        {groups.map((group) => (
          <Group key={group.key} flags={group.flags} onAct={setDialog} />
        ))}
      </ul>

      {dialog?.kind === 'confirm' && (
        <ConfirmDialog flag={dialog.flag} onClose={() => setDialog(null)} />
      )}
      {dialog?.kind === 'move' && <MoveDialog flag={dialog.flag} onClose={() => setDialog(null)} />}
      {dialog?.kind === 'reject' && (
        <RejectDialog flag={dialog.flag} onClose={() => setDialog(null)} />
      )}
    </>
  )
}
