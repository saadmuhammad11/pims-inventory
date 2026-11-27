import { type FormEvent, useState } from 'react'
import { placeLabel } from '@/features/reference/api'
import { Link, useParams } from 'react-router'

import { AuthImage } from '@/components/AuthImage'
import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, SelectField, TextAreaField, TextField } from '@/components/ui'
import { formatDate } from '@/features/items/format'
import { Actions } from '@/features/lifecycle/dialogs'
import {
  PROBLEM_LABELS,
  TICKET_STATUS_LABELS,
  type TicketDetail,
  type TicketEvent,
  useAssignees,
  useTicket,
  useTicketAction,
} from '@/features/tickets/api'
import { errorMessage } from '@/lib/api/client'
import { type Tr, useTr } from '@/lib/i18n/tr'
import { TicketStatusPill } from '@/pages/TicketsPage'

function eventText(event: TicketEvent, tr: Tr): string {
  switch (event.kind) {
    case 'created':
      return tr('Reported')
    case 'assigned':
      return tr('Assigned to {name}', { name: event.assignee?.full_name ?? '' })
    case 'status':
      return event.status ? tr(TICKET_STATUS_LABELS[event.status]) : ''
    case 'comment':
      return tr('Comment')
    case 'resolved':
      return tr('Resolved')
    case 'cancelled':
      return tr('Cancelled')
  }
}

function AssignDialog({ ticket, onClose }: { ticket: TicketDetail; onClose: () => void }) {
  const { tr, language } = useTr()
  const people = useAssignees(ticket.id, true)
  const action = useTicketAction(ticket.id)
  const [assignee, setAssignee] = useState(ticket.assignee?.id.toString() ?? '')
  function onSubmit(event: FormEvent) {
    event.preventDefault()
    action.mutate(
      { action: 'assign', body: { assignee_id: Number(assignee) } },
      { onSuccess: onClose },
    )
  }
  return (
    <Modal title={tr('Assign ticket')} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <SelectField
          label={tr('Who will fix it *')}
          required
          value={assignee}
          onChange={(e) => setAssignee(e.target.value)}
        >
          <option value="">{tr('Choose…')}</option>
          {people.data?.map((person) => (
            <option key={person.id} value={person.id}>
              {person.full_name}
            </option>
          ))}
        </SelectField>
        <ErrorNote>{action.isError && errorMessage(action.error, undefined, language)}</ErrorNote>
        <Actions onClose={onClose} label={tr('Assign')} pending={action.isPending} />
      </form>
    </Modal>
  )
}

function ResolveDialog({ ticket, onClose }: { ticket: TicketDetail; onClose: () => void }) {
  const { tr, language } = useTr()
  const action = useTicketAction(ticket.id)
  const [done, setDone] = useState('')
  const [cost, setCost] = useState('')
  function onSubmit(event: FormEvent) {
    event.preventDefault()
    action.mutate(
      {
        action: 'resolve',
        body: { action_taken: done.trim() || null, cost: cost || null },
      },
      { onSuccess: onClose },
    )
  }
  return (
    <Modal title={tr('Resolve ticket')} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm text-neutral-600">{tr('This also closes its repair.')}</p>
        <TextAreaField
          label={tr('What was done')}
          value={done}
          onChange={(e) => setDone(e.target.value)}
        />
        <TextField
          label={tr('Cost (PKR)')}
          type="number"
          min="0"
          step="0.01"
          inputMode="decimal"
          value={cost}
          onChange={(e) => setCost(e.target.value)}
        />
        <ErrorNote>{action.isError && errorMessage(action.error, undefined, language)}</ErrorNote>
        <Actions onClose={onClose} label={tr('Resolve')} pending={action.isPending} />
      </form>
    </Modal>
  )
}

function CancelDialog({ ticket, onClose }: { ticket: TicketDetail; onClose: () => void }) {
  const { tr, language } = useTr()
  const action = useTicketAction(ticket.id)
  const [reason, setReason] = useState('')
  function onSubmit(event: FormEvent) {
    event.preventDefault()
    action.mutate({ action: 'cancel', body: { reason } }, { onSuccess: onClose })
  }
  return (
    <Modal title={tr('Cancel ticket')} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm text-neutral-600">
          {tr('For a ticket that is not a fault, or was reported twice. Its repair entry is removed.')}
        </p>
        <TextAreaField
          label={tr('Reason *')}
          required
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        <ErrorNote>{action.isError && errorMessage(action.error, undefined, language)}</ErrorNote>
        <Actions onClose={onClose} label={tr('Cancel ticket')} pending={action.isPending} danger />
      </form>
    </Modal>
  )
}

export function TicketPage() {
  const { tr, locale, language } = useTr()
  const id = Number(useParams().id)
  const ticket = useTicket(id)
  const action = useTicketAction(id)
  const [dialog, setDialog] = useState<'assign' | 'resolve' | 'cancel' | null>(null)
  const [comment, setComment] = useState('')
  const data = ticket.data

  if (ticket.isError) return <ErrorNote>{errorMessage(ticket.error)}</ErrorNote>
  if (!data) return <p className="text-sm text-neutral-500">{tr('Loading…')}</p>
  const closed = data.status === 'resolved' || data.status === 'cancelled'

  return (
    <>
      <PageHeader
        title={`${data.number} · ${tr(PROBLEM_LABELS[data.problem_type] ?? data.problem_type)}`}
        description={data.note ?? undefined}
      />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <TicketStatusPill status={data.status} />
        <Link
          to={`/inventory/${data.item.id}`}
          className="text-sm font-medium text-primary-700 hover:underline"
        >
          {data.item.name}
        </Link>
        <span dir="ltr" className="font-mono text-xs text-neutral-500">
          {data.item.asset_id}
        </span>
      </div>
      <dl className="mb-4 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-3">
        <div>
          <dt className="text-neutral-500">{tr('Reported by')}</dt>
          <dd>
            {data.reported_by.full_name}, {formatDate(data.created_at, locale)}
          </dd>
        </div>
        <div>
          <dt className="text-neutral-500">{tr('Assigned to')}</dt>
          <dd>{data.assignee?.full_name ?? tr('Nobody yet')}</dd>
        </div>
        <div>
          <dt className="text-neutral-500">{tr('Where')}</dt>
          <dd>
            {data.item.department}
            {`, ${placeLabel(data.item.location, tr)}`}
          </dd>
        </div>
      </dl>
      {data.photo_id !== null && (
        <AuthImage
          path={`/photos/${data.photo_id}/thumbnail`}
          alt={tr('Photo of the problem')}
          className="mb-4 max-h-64 rounded-xl border border-neutral-200"
        />
      )}

      {!closed && (
        <div className="mb-6 flex flex-wrap gap-2">
          {data.can_manage && (
            <Button onClick={() => setDialog('assign')}>
              {data.assignee ? tr('Reassign') : tr('Assign')}
            </Button>
          )}
          {data.can_work && data.status !== 'in_progress' && (
            <Button
              variant="secondary"
              disabled={action.isPending}
              onClick={() => action.mutate({ action: 'status', body: { status: 'in_progress' } })}
            >
              {tr('Working on it')}
            </Button>
          )}
          {data.can_work && data.status !== 'waiting_vendor' && (
            <Button
              variant="secondary"
              disabled={action.isPending}
              onClick={() =>
                action.mutate({ action: 'status', body: { status: 'waiting_vendor' } })
              }
            >
              {tr('Waiting for vendor')}
            </Button>
          )}
          {data.can_work && <Button onClick={() => setDialog('resolve')}>{tr('Resolve')}</Button>}
          {data.can_manage && (
            <Button variant="secondary" onClick={() => setDialog('cancel')}>
              {tr('Cancel ticket')}
            </Button>
          )}
        </div>
      )}
      <ErrorNote>{action.isError && errorMessage(action.error, undefined, language)}</ErrorNote>

      <section>
        <h2 className="mb-2 text-base font-semibold text-neutral-900">{tr('History')}</h2>
        <ol className="space-y-3 border-s-2 border-neutral-200 ps-4">
          {data.events.map((event) => (
            <li key={event.id} className="text-sm">
              <div className="font-medium text-neutral-900">{eventText(event, tr)}</div>
              {event.text && <p className="whitespace-pre-wrap text-neutral-700">{event.text}</p>}
              <div className="text-xs text-neutral-500">
                {event.actor.full_name} · {formatDate(event.created_at, locale)}
              </div>
            </li>
          ))}
        </ol>
        <form
          className="mt-4 flex flex-col gap-2 sm:flex-row sm:items-end"
          onSubmit={(event) => {
            event.preventDefault()
            action.mutate(
              { action: 'comments', body: { text: comment } },
              { onSuccess: () => setComment('') },
            )
          }}
        >
          <div className="flex-1">
            <TextField
              label={tr('Add a comment')}
              required
              maxLength={2000}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
            />
          </div>
          <Button type="submit" disabled={action.isPending || !comment.trim()}>
            {tr('Send')}
          </Button>
        </form>
      </section>

      {dialog === 'assign' && <AssignDialog ticket={data} onClose={() => setDialog(null)} />}
      {dialog === 'resolve' && <ResolveDialog ticket={data} onClose={() => setDialog(null)} />}
      {dialog === 'cancel' && <CancelDialog ticket={data} onClose={() => setDialog(null)} />}
    </>
  )
}
