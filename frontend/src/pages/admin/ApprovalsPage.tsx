import { useState } from 'react'
import { Link } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, PartialList } from '@/components/ui'
import { formatDate } from '@/features/items/format'
import type { ChangeRequest } from '@/features/items/types'
import { useChangeRequests } from '@/features/lifecycle/api'
import { requestFrom, requestTitle } from '@/features/lifecycle/describe'
import { DecisionDialog } from '@/features/lifecycle/dialogs'
import { errorMessage } from '@/lib/api/client'
import { msg, useTr } from '@/lib/i18n/tr'

const STATUS_STYLES: Record<ChangeRequest['status'], string> = {
  pending: 'bg-warning-50 text-warning-800',
  approved: 'bg-success-50 text-success-700',
  rejected: 'bg-danger-50 text-danger-700',
  cancelled: 'bg-neutral-100 text-neutral-600',
}

// What the server calls each state, in words (English keys for `tr`).
const STATUS_WORDS: Record<ChangeRequest['status'], string> = {
  pending: msg('pending'),
  approved: msg('approved'),
  rejected: msg('rejected'),
  cancelled: msg('cancelled'),
}

const TYPE_STYLES = {
  transfer: 'bg-info-50 text-info-700',
  condemn: 'bg-danger-50 text-danger-700',
  status: 'bg-neutral-100 text-neutral-700',
}

function typeBadge(request: ChangeRequest): { label: string; style: string } {
  if (request.request_type === 'transfer') return { label: msg('Transfer|request type'), style: TYPE_STYLES.transfer }
  if (request.target_status === 'condemned') return { label: msg('Condemn'), style: TYPE_STYLES.condemn }
  if (request.target_status === 'disposed') return { label: msg('Dispose'), style: TYPE_STYLES.condemn }
  return { label: msg('Status'), style: TYPE_STYLES.status }
}

export function ApprovalsPage() {
  const { tr, language, locale } = useTr()
  const [show, setShow] = useState<'pending' | 'all'>('pending')
  const { data, isPending, isError, error } = useChangeRequests(show)
  const [deciding, setDeciding] = useState<{
    request: ChangeRequest
    decision: 'approve' | 'reject'
  } | null>(null)
  // "All" includes changes that needed no approval; those are not decisions.
  const requests = data?.items ?? []

  return (
    <>
      <PageHeader
        title={tr('Approvals')}
        description={tr('Requests to condemn, dispose of or transfer items.')}
      />

      <div className="mb-4 inline-flex rounded-lg border border-neutral-300 bg-white p-0.5" role="group">
        {(['pending', 'all'] as const).map((option) => (
          <button
            key={option}
            type="button"
            aria-pressed={show === option}
            onClick={() => setShow(option)}
            className={`rounded-md px-4 py-2 text-sm font-medium ${
              show === option ? 'bg-neutral-900 text-white' : 'text-neutral-600 hover:bg-neutral-100'
            }`}
          >
            {option === 'pending' ? tr('Waiting for you') : tr('All requests')}
          </button>
        ))}
      </div>

      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {isError && <ErrorNote>{errorMessage(error, undefined, language)}</ErrorNote>}
      <PartialList page={data} />
      {data && requests.length === 0 && (
        <div className="rounded-xl border border-dashed border-neutral-300 p-8 text-center text-sm text-neutral-600">
          {show === 'pending' ? tr('Nothing is waiting for approval.') : tr('No requests yet.')}
        </div>
      )}

      <ul className="space-y-3">
        {requests.map((request) => {
          const badge = typeBadge(request)
          return (
            <li key={request.id} className="rounded-xl border border-neutral-200 bg-white p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${badge.style}`}>
                      {tr(badge.label)}
                    </span>
                    {show === 'all' && (
                      <span
                        className={`rounded-full px-2 py-0.5 text-xs font-medium capitalize ${STATUS_STYLES[request.status]}`}
                      >
                        {tr(STATUS_WORDS[request.status])}
                      </span>
                    )}
                  </div>
                  <div className="mt-2 font-medium text-neutral-900">{requestTitle(request, tr)}</div>
                  <Link
                    to={`/inventory/${request.item.id}`}
                    className="text-sm text-primary-600 hover:underline"
                  >
                    {request.item.name} ·{' '}
                    <span className="font-mono" dir="ltr">
                      {request.item.asset_id}
                    </span>
                  </Link>
                  <div className="text-sm text-neutral-500">{requestFrom(request, tr)}</div>
                  <p className="mt-2 text-sm break-words text-neutral-700">“{request.reason}”</p>
                  <div className="mt-1 text-xs text-neutral-500">
                    {tr('Requested by {name} on {date}', {
                      name: request.requested_by.full_name,
                      date: formatDate(request.requested_at, locale),
                    })}
                  </div>
                  {request.decided_at && request.status !== 'pending' && (
                    <div className="mt-1 text-xs text-neutral-500">
                      <span className="capitalize">{tr(STATUS_WORDS[request.status])}</span>{' '}
                      {request.decided_by
                        ? tr('by {name} on {date}', {
                            name: request.decided_by.full_name,
                            date: formatDate(request.decided_at, locale),
                          })
                        : tr('on {date}', { date: formatDate(request.decided_at, locale) })}
                      {request.decision_remarks && ` — “${request.decision_remarks}”`}
                    </div>
                  )}
                </div>
                {request.status === 'pending' && (
                  <div className="flex w-full gap-2 sm:w-auto">
                    <Button
                      className="flex-1 sm:flex-none"
                      onClick={() => setDeciding({ request, decision: 'approve' })}
                    >
                      {tr('Approve')}
                    </Button>
                    <Button
                      variant="secondary"
                      className="flex-1 sm:flex-none"
                      onClick={() => setDeciding({ request, decision: 'reject' })}
                    >
                      {tr('Reject')}
                    </Button>
                  </div>
                )}
              </div>
            </li>
          )
        })}
      </ul>

      {deciding && <DecisionDialog {...deciding} onClose={() => setDeciding(null)} />}
    </>
  )
}
