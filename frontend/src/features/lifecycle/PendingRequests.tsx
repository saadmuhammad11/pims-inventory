import { useState } from 'react'

import { Button, ErrorNote } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { formatDate } from '@/features/items/format'
import type { ChangeRequest } from '@/features/items/types'
import { useCancelRequest } from '@/features/lifecycle/api'
import { requestTitle } from '@/features/lifecycle/describe'
import { DecisionDialog } from '@/features/lifecycle/dialogs'
import { errorMessage } from '@/lib/api/client'

/** Banner on the item page for requests still waiting for an administrator. */
export function PendingRequests({ requests }: { requests: ChangeRequest[] }) {
  const { user, can } = useAuth()
  const cancel = useCancelRequest()
  const [deciding, setDeciding] = useState<{
    request: ChangeRequest
    decision: 'approve' | 'reject'
  } | null>(null)

  if (requests.length === 0) return null
  return (
    <div className="space-y-2">
      {requests.map((request) => {
        const canDecide = can(
          request.request_type === 'transfer' ? 'transfers:approve' : 'status:approve',
        )
        return (
          <div
            key={request.id}
            className="rounded-xl border border-warning-300 bg-warning-50 p-3 text-sm text-warning-900"
          >
            <div className="font-medium">Waiting for approval: {requestTitle(request)}</div>
            <div className="mt-0.5">“{request.reason}”</div>
            <div className="mt-0.5 text-xs text-warning-800">
              Requested by {request.requested_by.full_name} on {formatDate(request.requested_at)}
            </div>
            <div className="mt-2 flex flex-wrap gap-2">
              {canDecide && (
                <>
                  <Button onClick={() => setDeciding({ request, decision: 'approve' })}>
                    Approve
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={() => setDeciding({ request, decision: 'reject' })}
                  >
                    Reject
                  </Button>
                </>
              )}
              {request.requested_by.id === user?.id && (
                <Button
                  variant="secondary"
                  disabled={cancel.isPending}
                  onClick={() => cancel.mutate(request.id)}
                >
                  Withdraw request
                </Button>
              )}
            </div>
          </div>
        )
      })}
      <ErrorNote>{cancel.isError && errorMessage(cancel.error)}</ErrorNote>
      {deciding && <DecisionDialog {...deciding} onClose={() => setDeciding(null)} />}
    </div>
  )
}
