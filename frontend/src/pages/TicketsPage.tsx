import { Link } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { ErrorNote } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { formatDate } from '@/features/items/format'
import { useParamState } from '@/features/reports/planningUi'
import {
  PROBLEM_LABELS,
  TICKET_STATUS_LABELS,
  TICKET_STATUS_STYLE,
  type TicketStatus,
  useTickets,
} from '@/features/tickets/api'
import { errorMessage } from '@/lib/api/client'
import { msg, useTr } from '@/lib/i18n/tr'

export function TicketStatusPill({ status }: { status: TicketStatus }) {
  const { tr } = useTr()
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${TICKET_STATUS_STYLE[status]}`}>
      {tr(TICKET_STATUS_LABELS[status])}
    </span>
  )
}

const VIEWS = [
  ['queue', msg('To handle')],
  ['assigned', msg('Assigned to me')],
  ['reported', msg('Reported by me')],
] as const

function Chips({
  options,
  value,
  onChange,
}: {
  options: readonly (readonly [string, string])[]
  value: string
  onChange: (value: string) => void
}) {
  const { tr } = useTr()
  return (
    <div className="flex flex-wrap gap-2">
      {options.map(([key, label]) => (
        <button
          key={key}
          type="button"
          aria-pressed={value === key}
          onClick={() => onChange(key)}
          className={`rounded-full border px-3 py-1.5 text-sm ${
            value === key
              ? 'border-secondary-600 bg-secondary-50 text-secondary-800'
              : 'border-neutral-300 bg-white text-neutral-700'
          }`}
        >
          {tr(label)}
        </button>
      ))}
    </div>
  )
}

export function TicketsPage() {
  const { tr, locale } = useTr()
  const { can } = useAuth()
  const manages = can('tickets:manage')
  const [params, set] = useParamState()
  const view = params.get('view') ?? (manages ? 'queue' : 'reported')
  const status = params.get('status') ?? 'active'
  const tickets = useTickets({ view, status })
  const views = VIEWS.filter(([key]) => manages || key !== 'queue')

  return (
    <>
      <PageHeader
        title={tr('Fault tickets')}
        description={tr(
          'Problems reported from a scan: who is fixing them, and where each one stands.',
        )}
      />
      <div className="mb-3">
        <Chips options={views} value={view} onChange={(value) => set('view', value)} />
      </div>
      <div className="mb-4">
        <Chips
          options={[
            ['active', msg('Not closed')],
            ['closed', msg('Closed')],
          ]}
          value={status}
          onChange={(value) => set('status', value === 'active' ? '' : value)}
        />
      </div>

      {tickets.isError && <ErrorNote>{errorMessage(tickets.error)}</ErrorNote>}
      {tickets.data?.items.length === 0 && (
        <p className="rounded-xl border border-dashed border-neutral-300 bg-white p-6 text-center text-sm text-neutral-600">
          {tr('No tickets here.')}
        </p>
      )}
      <ul className="space-y-2">
        {tickets.data?.items.map((ticket) => (
          <li key={ticket.id}>
            <Link
              to={`/tickets/${ticket.id}`}
              className="block rounded-xl border border-neutral-200 bg-white p-3 hover:border-secondary-600"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium text-neutral-900">
                  <span dir="ltr" className="font-mono text-xs text-neutral-500">
                    {ticket.number}
                  </span>{' '}
                  {ticket.item.name}
                </span>
                <TicketStatusPill status={ticket.status} />
              </div>
              <div className="mt-0.5 text-sm text-neutral-700">
                {tr(PROBLEM_LABELS[ticket.problem_type] ?? ticket.problem_type)}
                {ticket.note && `: ${ticket.note}`}
              </div>
              <div className="text-xs text-neutral-500">
                {ticket.item.department} · {formatDate(ticket.created_at, locale)} ·{' '}
                {ticket.assignee
                  ? tr('assigned to {name}', { name: ticket.assignee.full_name })
                  : tr('not assigned')}
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </>
  )
}
