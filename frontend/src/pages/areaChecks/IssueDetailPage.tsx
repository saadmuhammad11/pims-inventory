import { type FormEvent, useState } from 'react'
import { Link, useParams } from 'react-router'

import { AuthImage } from '@/components/AuthImage'
import { Button, ErrorNote, Modal, SelectField, TextAreaField, TextField } from '@/components/ui'
import { SEVERITIES, type Severity } from '@/features/areaChecks/api'
import { CameraCapture } from '@/features/areaChecks/CameraCapture'
import { type AreaPhoto, useUploadAreaPhoto } from '@/features/areaChecks/capture'
import { PhotoWithBoxes } from '@/features/areaChecks/PhotoWithBoxes'
import {
  ISSUE_STATUS_LABELS,
  type IssueDetail,
  type IssueEvent,
  type IssueStatus,
  percent,
  useChangeIssueStatus,
  useCommentOnIssue,
  useIssue,
  useResolveIssue,
  useUpdateIssue,
} from '@/features/areaChecks/review'
import { SeverityBadge } from '@/features/areaChecks/SeverityBadge'
import { useAuth } from '@/features/auth/useAuth'
import { FormActions, LINK } from '@/features/reference/adminUi'
import { locationLabel } from '@/features/reference/api'
import { useUsers } from '@/features/users/api'
import { api, errorMessage } from '@/lib/api/client'
import { IssueStatusBadge, shortDate } from '@/pages/areaChecks/IssuesPage'

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })

const statusName = (value: string | null) =>
  value && value in ISSUE_STATUS_LABELS ? ISSUE_STATUS_LABELS[value as IssueStatus] : value

function describe(event: IssueEvent): string {
  switch (event.kind) {
    case 'opened':
      return `Raised the issue (${event.to_value})`
    case 'evidence_added':
      return 'Added another photo as evidence'
    case 'assigned':
      return event.to_value ? `Assigned to ${event.to_value}` : 'Unassigned'
    case 'status_changed':
      return `${statusName(event.from_value)} → ${statusName(event.to_value)}`
    case 'severity_changed':
      return `Severity ${event.from_value} → ${event.to_value}`
    case 'due_changed':
      return `Due date ${event.from_value} → ${event.to_value}`
    case 'item_linked':
      return event.to_value ? `Linked to item ${event.to_value}` : 'Removed the item link'
    case 'after_photo':
      return `Sent the “after” photo: ${event.to_value}`
    case 'comment':
      return 'Commented'
  }
}

function AfterResult({ issue }: { issue: IssueDetail }) {
  const result = issue.after_result
  if (!result) return null
  let body: { style: string; title: string; text: string }
  if (result.analysis_status === 'queued' || result.analysis_status === 'running') {
    body = {
      style: 'bg-info-50 text-info-800',
      title: 'The “after” photo is being analysed',
      text: 'The result will appear here in a moment.',
    }
  } else if (result.analysis_status === 'failed') {
    body = {
      style: 'bg-neutral-100 text-neutral-800',
      title: 'The “after” photo could not be analysed',
      text: result.error ?? 'Look at the photo yourself before closing.',
    }
  } else if (result.status === 'ok') {
    body = {
      style: 'bg-success-50 text-success-800',
      title: `The model no longer sees the problem (${percent(result.confidence ?? 0)} sure)`,
      text: result.seen ?? '',
    }
  } else if (result.status === 'issue') {
    body = {
      style: 'bg-danger-50 text-danger-800',
      title: `The model still sees the problem (${percent(result.confidence ?? 0)} sure)`,
      text: result.seen ?? '',
    }
  } else {
    body = {
      style: 'bg-warning-50 text-warning-900',
      title: 'The model could not tell from the “after” photo',
      text: 'The subject is not clearly in view. Look at the photo yourself before closing.',
    }
  }
  return (
    <div className={`rounded-xl px-4 py-3 ${body.style}`} role="status">
      <p className="text-sm font-semibold">{body.title}</p>
      {body.text && <p className="mt-1 text-sm">{body.text}</p>}
      <p className="mt-1 text-xs opacity-80">
        This is the model’s opinion, to help you decide. Closing is your decision.
      </p>
    </div>
  )
}

function ResolvePanel({ issue }: { issue: IssueDetail }) {
  const upload = useUploadAreaPhoto()
  const resolve = useResolveIssue(issue.id)
  const [photos, setPhotos] = useState<AreaPhoto[]>([])
  return (
    <section className="space-y-3 rounded-xl border border-neutral-200 bg-white p-4">
      <div>
        <h2 className="font-semibold text-neutral-900">Fixed? Send an “after” photo</h2>
        <p className="text-sm text-neutral-600">
          Photograph the same place now that it has been dealt with. The issue is then marked
          resolved for an administrator to check and close.
        </p>
      </div>
      {photos.length > 0 && (
        <ul className="flex gap-2">
          {photos.map((photo) => (
            <li key={photo.id}>
              <AuthImage
                path={`/area-checks/photos/${photo.id}/thumbnail`}
                alt="After photo"
                className="size-24 rounded-lg object-cover"
              />
            </li>
          ))}
        </ul>
      )}
      <ErrorNote>{upload.isError && errorMessage(upload.error)}</ErrorNote>
      <ErrorNote>{resolve.isError && errorMessage(resolve.error)}</ErrorNote>
      {photos.length < 2 && (
        <CameraCapture
          busy={upload.isPending}
          onCapture={(image) =>
            upload.mutate(image, { onSuccess: (photo) => setPhotos([...photos, photo]) })
          }
        />
      )}
      {photos.length > 0 && (
        <Button
          className="w-full"
          disabled={resolve.isPending}
          onClick={() => resolve.mutate(photos.map((p) => p.id))}
        >
          {resolve.isPending ? 'Sending…' : 'Mark as resolved'}
        </Button>
      )}
    </section>
  )
}

function ManageDialog({ issue, onClose }: { issue: IssueDetail; onClose: () => void }) {
  const update = useUpdateIssue(issue.id)
  const { data: users } = useUsers('')
  const [assignee, setAssignee] = useState(String(issue.assignee?.id ?? ''))
  const [severity, setSeverity] = useState<Severity>(issue.severity)
  const [due, setDue] = useState(issue.due_date)
  const [assetId, setAssetId] = useState(issue.item?.asset_id ?? '')
  const [repair, setRepair] = useState(false)
  const [itemError, setItemError] = useState<string | null>(null)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setItemError(null)
    const body: Parameters<typeof update.mutate>[0] = {}
    if (String(issue.assignee?.id ?? '') !== assignee) {
      body.assignee_id = assignee ? Number(assignee) : null
    }
    if (severity !== issue.severity) body.severity = severity
    if (due !== issue.due_date) body.due_date = due
    const wanted = assetId.trim()
    if (wanted !== (issue.item?.asset_id ?? '') || repair) {
      if (!wanted) body.item_id = null
      else {
        try {
          const found = await api.get<{ id: number }>(
            `/items/by-asset-id/${encodeURIComponent(wanted)}`,
          )
          body.item_id = found.id
          body.create_repair = repair
        } catch (caught) {
          setItemError(errorMessage(caught, 'No item has that asset id.'))
          return
        }
      }
    }
    update.mutate(body, { onSuccess: onClose })
  }

  return (
    <Modal title={`Issue #${issue.id}`} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <SelectField label="Assigned to" value={assignee} onChange={(e) => setAssignee(e.target.value)}>
          <option value="">Nobody</option>
          {users?.items
            .filter((u) => u.is_active)
            .map((u) => (
              <option key={u.id} value={u.id}>
                {u.full_name}
                {u.department ? ` (${u.department.name})` : ''}
              </option>
            ))}
        </SelectField>
        <SelectField
          label="Severity"
          value={severity}
          hint="Changing it resets the due date to the time allowed for that severity."
          onChange={(e) => setSeverity(e.target.value as Severity)}
        >
          {SEVERITIES.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </SelectField>
        <TextField
          label="Due date"
          type="date"
          required
          value={due}
          onChange={(e) => setDue(e.target.value)}
        />
        <TextField
          label="Inventory item (asset id)"
          placeholder="PIMS-MED-2026-000123"
          hint="For equipment issues. Clear it to remove the link."
          value={assetId}
          onChange={(e) => setAssetId(e.target.value)}
        />
        {assetId.trim() && issue.repair_log_id === null && (
          <label className="flex items-center gap-2 text-sm text-neutral-800">
            <input
              type="checkbox"
              className="size-4 accent-secondary-600"
              checked={repair}
              onChange={(e) => setRepair(e.target.checked)}
            />
            Also log a repair for this item
          </label>
        )}
        <ErrorNote>{itemError}</ErrorNote>
        <ErrorNote>{update.isError && errorMessage(update.error)}</ErrorNote>
        <FormActions onCancel={onClose} submitLabel="Save" pending={update.isPending} />
      </form>
    </Modal>
  )
}

function StatusDialog({
  issue,
  target,
  onClose,
}: {
  issue: IssueDetail
  target: 'closed' | 'in_progress'
  onClose: () => void
}) {
  const change = useChangeIssueStatus(issue.id)
  const [comment, setComment] = useState('')
  const closing = target === 'closed'
  function onSubmit(event: FormEvent) {
    event.preventDefault()
    change.mutate({ status: target, comment: comment.trim() || null }, { onSuccess: onClose })
  }
  return (
    <Modal title={closing ? 'Close the issue' : 'Not fixed: send it back'} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm text-neutral-600">
          {closing
            ? 'Close it once you are satisfied from the “after” photo that the problem is dealt with. A closed issue cannot be reopened; a new flag would raise a new one.'
            : 'The issue goes back to “in progress” and a new “after” photo will be needed.'}
        </p>
        <TextAreaField
          label={closing ? 'Note (optional)' : 'What still needs doing? *'}
          required={!closing}
          maxLength={1000}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
        <ErrorNote>{change.isError && errorMessage(change.error)}</ErrorNote>
        <FormActions
          onCancel={onClose}
          submitLabel={closing ? 'Close issue' : 'Send back'}
          pending={change.isPending}
          danger={!closing}
        />
      </form>
    </Modal>
  )
}

export function IssueDetailPage() {
  const id = Number(useParams().id)
  const { user, can } = useAuth()
  const { data: issue, isPending, isError, error } = useIssue(id)
  const change = useChangeIssueStatus(id)
  const addComment = useCommentOnIssue(id)
  const [comment, setComment] = useState('')
  const [dialog, setDialog] = useState<'manage' | 'closed' | 'in_progress' | null>(null)
  const reviewer = can('area_checks:review')

  if (isPending) return <p className="text-sm text-neutral-500">Loading…</p>
  if (isError || !issue) return <ErrorNote>{errorMessage(error, 'Issue not found')}</ErrorNote>

  const mine = issue.assignee?.id === user?.id
  const active = ['open', 'assigned', 'in_progress'].includes(issue.status)
  const before = issue.evidence.filter((e) => e.kind === 'before')
  const after = issue.evidence.filter((e) => e.kind === 'after')
  const place = locationLabel(issue.location)

  function onComment(event: FormEvent) {
    event.preventDefault()
    addComment.mutate(comment.trim(), { onSuccess: () => setComment('') })
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <Link to={reviewer ? '/area-checks/issues' : '/area-checks/my-issues'} className={LINK}>
          ← {reviewer ? 'Issues' : 'My issues'}
        </Link>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <h1 className="text-2xl font-semibold tracking-tight text-neutral-900">
            <span className="font-mono text-lg text-neutral-500">#{issue.id}</span>{' '}
            {issue.checklist_item.title}
          </h1>
          <SeverityBadge severity={issue.severity} />
          <IssueStatusBadge status={issue.status} />
          {issue.is_overdue && (
            <span className="rounded-full bg-danger-100 px-2 py-0.5 text-xs font-medium text-danger-800">
              Overdue
            </span>
          )}
        </div>
        {issue.checklist_item.source_reference && (
          <p className="mt-1 text-xs text-neutral-500">
            <span className="font-medium text-neutral-600">Standard:</span>{' '}
            {issue.checklist_item.source_reference}
          </p>
        )}
        <p className="mt-1 text-sm text-neutral-700">{issue.description}</p>
      </div>

      <dl className="grid gap-x-6 gap-y-3 rounded-xl border border-neutral-200 bg-white p-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <dt className="text-xs text-neutral-500">Where</dt>
          <dd className="font-medium text-neutral-900">{place}</dd>
        </div>
        <div>
          <dt className="text-xs text-neutral-500">Assigned to</dt>
          <dd className="font-medium text-neutral-900">{issue.assignee?.full_name ?? 'Nobody'}</dd>
        </div>
        <div>
          <dt className="text-xs text-neutral-500">Due</dt>
          <dd className="font-medium text-neutral-900">{shortDate(issue.due_date)}</dd>
        </div>
        <div>
          <dt className="text-xs text-neutral-500">Inventory item</dt>
          <dd className="font-medium text-neutral-900">
            {issue.item ? (
              <Link className={LINK} to={`/inventory/${issue.item.id}`}>
                {issue.item.asset_id}
              </Link>
            ) : (
              '-'
            )}
            {issue.repair_log_id !== null && ' · repair logged'}
          </dd>
        </div>
      </dl>

      <ErrorNote>{change.isError && errorMessage(change.error)}</ErrorNote>
      <div className="flex flex-wrap gap-2">
        {reviewer && issue.status !== 'closed' && (
          <Button variant="secondary" onClick={() => setDialog('manage')}>
            Assign / edit
          </Button>
        )}
        {(reviewer || mine) && ['open', 'assigned'].includes(issue.status) && (
          <Button
            variant="secondary"
            disabled={change.isPending}
            onClick={() => change.mutate({ status: 'in_progress' })}
          >
            Start work
          </Button>
        )}
        {reviewer && issue.status === 'resolved' && (
          <>
            <Button
              onClick={() => setDialog('closed')}
              disabled={['queued', 'running'].includes(issue.after_result?.analysis_status ?? '')}
              title="Available once the model has checked the “after” photo"
            >
              Close issue
            </Button>
            <Button variant="secondary" onClick={() => setDialog('in_progress')}>
              Not fixed
            </Button>
          </>
        )}
      </div>

      {issue.status === 'resolved' || issue.status === 'closed' ? <AfterResult issue={issue} /> : null}

      <section>
        <h2 className="mb-2 text-sm font-semibold tracking-wide text-neutral-500 uppercase">
          Before
        </h2>
        <div className="grid gap-4 sm:grid-cols-2">
          {before.map((evidence) => (
            <figure key={evidence.id}>
              <PhotoWithBoxes
                photoId={evidence.photo.id}
                alt={`${issue.checklist_item.title} at ${place}`}
                purged={evidence.photo.purged_at !== null}
                regions={
                  evidence.box
                    ? [
                        {
                          box: evidence.box,
                          label: issue.checklist_item.code,
                          severity: issue.severity,
                        },
                      ]
                    : []
                }
              />
              <figcaption className="mt-1 text-xs text-neutral-500">
                {when(evidence.created_at)}
              </figcaption>
            </figure>
          ))}
        </div>
      </section>

      {after.length > 0 && (
        <section>
          <h2 className="mb-2 text-sm font-semibold tracking-wide text-neutral-500 uppercase">
            After
          </h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {after.map((evidence) => (
              <figure key={evidence.id}>
                <PhotoWithBoxes
                  photoId={evidence.photo.id}
                  alt={`After photo at ${place}`}
                  purged={evidence.photo.purged_at !== null}
                  regions={[]}
                />
                <figcaption className="mt-1 text-xs text-neutral-500">
                  {when(evidence.created_at)}
                </figcaption>
              </figure>
            ))}
          </div>
        </section>
      )}

      {active && (reviewer || mine) && <ResolvePanel issue={issue} />}

      <section className="rounded-xl border border-neutral-200 bg-white p-4">
        <h2 className="mb-3 font-semibold text-neutral-900">History</h2>
        <ol className="space-y-3">
          {issue.events.map((event) => (
            <li key={event.id} className="text-sm">
              <div className="text-neutral-900">
                <span className="font-medium">{event.user?.full_name ?? 'System'}</span> ·{' '}
                {describe(event)}
                <span className="ml-2 text-xs text-neutral-500">{when(event.created_at)}</span>
              </div>
              {event.comment && (
                <p className="mt-1 rounded-lg bg-neutral-50 px-3 py-2 text-neutral-700">
                  {event.comment}
                </p>
              )}
            </li>
          ))}
        </ol>
        <form onSubmit={onComment} className="mt-4 space-y-2">
          <TextAreaField
            label="Add a comment"
            maxLength={2000}
            rows={2}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
          <ErrorNote>{addComment.isError && errorMessage(addComment.error)}</ErrorNote>
          <div className="flex justify-end">
            <Button type="submit" variant="secondary" disabled={!comment.trim() || addComment.isPending}>
              Comment
            </Button>
          </div>
        </form>
      </section>

      {dialog === 'manage' && <ManageDialog issue={issue} onClose={() => setDialog(null)} />}
      {(dialog === 'closed' || dialog === 'in_progress') && (
        <StatusDialog issue={issue} target={dialog} onClose={() => setDialog(null)} />
      )}
    </div>
  )
}
