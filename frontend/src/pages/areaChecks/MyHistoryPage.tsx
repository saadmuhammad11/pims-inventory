import { AuthImage } from '@/components/AuthImage'
import { PageHeader } from '@/components/PageHeader'
import { ErrorNote } from '@/components/ui'
import { type Submission, useMySubmissions } from '@/features/areaChecks/capture'
import { EmptyState } from '@/features/reference/adminUi'
import { locationLabel } from '@/features/reference/api'
import { errorMessage } from '@/lib/api/client'

function outcome(submission: Submission): { text: string; style: string } {
  if (submission.analysis_status === 'failed') {
    return { text: 'Could not be analysed', style: 'bg-neutral-200 text-neutral-700' }
  }
  if (submission.analysis_status !== 'completed') {
    return { text: 'Being analysed', style: 'bg-info-50 text-info-700' }
  }
  if (submission.issues_raised > 0) {
    return { text: 'Issue raised', style: 'bg-warning-100 text-warning-800' }
  }
  if (submission.flags_pending > 0) {
    return { text: 'Being reviewed', style: 'bg-info-50 text-info-700' }
  }
  return { text: 'No issues', style: 'bg-success-50 text-success-700' }
}

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, {
    day: 'numeric',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })

export function MyHistoryPage() {
  const { data, isPending, isError, error } = useMySubmissions()

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title="My history" description="The area checks you have sent, newest first." />
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">Loading…</p>}
      {data?.items.length === 0 && <EmptyState>You have not sent an area check yet.</EmptyState>}

      <ul className="space-y-3">
        {data?.items.map((submission) => {
          const result = outcome(submission)
          return (
            <li key={submission.id} className="rounded-xl border border-neutral-200 bg-white p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="text-sm font-medium text-neutral-900">
                    {locationLabel(submission.location)}
                  </div>
                  <div className="text-xs text-neutral-500">
                    {when(submission.created_at)}
                    {submission.round_id === null && ' · extra check'}
                  </div>
                </div>
                <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${result.style}`}>
                  {result.text}
                </span>
              </div>
              <ul className="mt-3 flex gap-2 overflow-x-auto">
                {submission.photos.map((photo, index) =>
                  photo.purged_at ? (
                    <li
                      key={photo.id}
                      className="flex size-20 shrink-0 items-center justify-center rounded-lg bg-neutral-100 text-center text-[11px] text-neutral-500"
                    >
                      Photo deleted
                    </li>
                  ) : (
                    <li key={photo.id} className="shrink-0">
                      <AuthImage
                        path={`/area-checks/photos/${photo.id}/thumbnail`}
                        alt={`Photo ${index + 1}`}
                        className="size-20 rounded-lg object-cover"
                      />
                    </li>
                  ),
                )}
              </ul>
            </li>
          )
        })}
      </ul>
    </div>
  )
}
