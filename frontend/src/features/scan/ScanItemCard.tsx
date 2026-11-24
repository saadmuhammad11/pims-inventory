import { type ReactNode, useState } from 'react'
import { Link } from 'react-router'

import { AuthImage } from '@/components/AuthImage'
import { STATUS_LABELS, STATUS_STYLES } from '@/features/items/format'
import { useDecideRequest } from '@/features/lifecycle/api'
import { type ScanItem, useConfirmHere } from '@/features/scan/api'
import { locationLabel } from '@/features/reference/api'
import { fillIsolated } from '@/features/scan/Isolated'
import { fill, useStaffText } from '@/lib/i18n/staffText'
import { useTr } from '@/lib/i18n/tr'

export const BIG_BUTTON =
  'flex w-full items-center justify-center gap-3 rounded-2xl px-5 py-4 text-lg font-semibold shadow-sm transition-transform active:scale-[0.98] disabled:opacity-60'

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-4 border-b border-neutral-100 py-2 last:border-0">
      <dt className="text-neutral-500">{label}</dt>
      {/* <bdi>: an English name or place keeps its own direction in Urdu. */}
      <dd className="text-end font-medium text-neutral-900">
        <bdi>{children}</bdi>
      </dd>
    </div>
  )
}

/**
 * A scanned item the staff way: the photo, the few facts that matter and big
 * buttons. A manager also sees the requests for this item waiting for them.
 * Another department's item is shown with a note and no buttons.
 */
export function ScanItemCard({
  item,
  onReport,
  onScanNext,
}: {
  item: ScanItem
  onReport: () => void
  onScanNext: () => void
}) {
  const { t, language, dir } = useStaffText()
  const { tr } = useTr()
  const confirm = useConfirmHere(item.id)
  const [here, setHere] = useState<'saved' | 'failed' | null>(null)

  async function confirmHere() {
    setHere(null)
    try {
      await confirm.mutateAsync({})
      setHere('saved')
    } catch {
      setHere('failed')
    }
  }

  return (
    <div lang={language} dir={dir} className="mx-auto flex w-full max-w-md flex-col gap-4">
      <div className="overflow-hidden rounded-2xl border border-neutral-200 bg-white shadow-sm">
        {item.primary_photo_id !== null ? (
          <AuthImage
            path={`/photos/${item.primary_photo_id}/thumbnail`}
            alt=""
            className="aspect-[4/3] w-full bg-neutral-100 object-cover"
          />
        ) : null}
        <div className="p-4">
          <h1 className="text-2xl font-semibold text-neutral-900">{item.name}</h1>
          <p className="mt-1 font-mono text-base text-neutral-600" dir="ltr">
            {item.asset_id}
          </p>
          <span
            className={`mt-3 inline-block rounded-full px-3 py-1 text-sm font-medium ${STATUS_STYLES[item.status]}`}
          >
            {tr(STATUS_LABELS[item.status])}
          </span>
          <dl className="mt-3 text-base">
            <Row label={t.category}>{item.category.name}</Row>
            <Row label={t.department}>{item.department.name}</Row>
            <Row label={t.location}>
              {item.location ? locationLabel(item.location, tr) : t.noLocation}
            </Row>
            {item.condition_rating !== null && (
              <Row label={t.condition}>
                <span dir="ltr">{item.condition_rating} / 10</span>
              </Row>
            )}
          </dl>
        </div>
      </div>

      {item.access === 'read_only' && (
        <p role="note" className="rounded-xl bg-info-50 px-4 py-3 text-base text-info-800">
          {fillIsolated(t.otherDepartment, { department: item.department.name })}
        </p>
      )}
      {item.is_deleted && (
        <p role="note" className="rounded-xl bg-neutral-100 px-4 py-3 text-base text-neutral-700">
          {t.deletedNote}
        </p>
      )}

      {item.pending_requests.length > 0 && <Approvals item={item} />}

      {item.can_report_problem && (
        <button type="button" onClick={onReport} className={`${BIG_BUTTON} bg-warning-500 text-white`}>
          {t.reportProblem}
        </button>
      )}
      {item.can_confirm_here && (
        <button
          type="button"
          onClick={() => void confirmHere()}
          disabled={confirm.isPending || here === 'saved'}
          className={`${BIG_BUTTON} bg-success-600 text-white`}
        >
          {here === 'saved' ? '✓ ' : ''}
          {t.itemHere}
        </button>
      )}
      {here && (
        <p
          role="status"
          className={`text-center text-base ${here === 'saved' ? 'text-success-700' : 'text-danger-700'}`}
        >
          {here === 'saved' ? t.hereSaved : t.saveFailed}
        </p>
      )}
      <button
        type="button"
        onClick={onScanNext}
        className={`${BIG_BUTTON} bg-primary-800 text-white`}
      >
        {t.scanNext}
      </button>
      {item.can_open_detail && (
        <Link
          to={`/inventory/${item.id}`}
          className="py-2 text-center text-base font-medium text-primary-700 underline"
        >
          {t.openDetails}
        </Link>
      )}
    </div>
  )
}

/** Requests for this item that the person may decide, with the two answers. */
function Approvals({ item }: { item: ScanItem }) {
  const { t } = useStaffText()
  const { tr } = useTr()
  const decide = useDecideRequest()
  const [rejecting, setRejecting] = useState<number | null>(null)
  const [remarks, setRemarks] = useState('')
  const [done, setDone] = useState<Set<number>>(new Set())
  const [failed, setFailed] = useState(false)

  async function answer(id: number, decision: 'approve' | 'reject') {
    setFailed(false)
    try {
      await decide.mutateAsync({ id, decision, remarks: decision === 'reject' ? remarks : '' })
      setDone((current) => new Set(current).add(id))
      setRejecting(null)
      setRemarks('')
    } catch {
      setFailed(true)
    }
  }

  return (
    <section className="rounded-2xl border-2 border-attention-500 bg-attention-50 p-4">
      <h2 className="text-lg font-semibold text-attention-900">{t.forApproval}</h2>
      <ul className="mt-3 flex flex-col gap-4">
        {item.pending_requests.map((request) => (
          <li key={request.id} className="flex flex-col gap-3">
            <p className="text-base font-medium text-neutral-900">
              {request.request_type === 'status_change' && request.target_status
                ? fill(t.askChangeStatus, { status: tr(STATUS_LABELS[request.target_status]) })
                : fillIsolated(t.askTransfer, {
                    place: request.to_location
                      ? locationLabel(request.to_location, tr)
                      : (request.to_department?.name ?? ''),
                  })}
            </p>
            <p className="text-sm text-neutral-700">
              {fillIsolated(t.askedBy, {
                name: request.requested_by.full_name,
                // The quotes go inside the isolated value, so they stay round it.
                reason: `“${request.reason}”`,
              })}
            </p>
            {done.has(request.id) ? (
              <p role="status" className="text-base font-medium text-success-700">
                {t.decided}
              </p>
            ) : rejecting === request.id ? (
              <div className="flex flex-col gap-2">
                <label className="text-sm font-medium text-neutral-700" htmlFor={`why-${request.id}`}>
                  {t.rejectReason}
                </label>
                <input
                  id={`why-${request.id}`}
                  value={remarks}
                  onChange={(event) => setRemarks(event.target.value)}
                  className="rounded-xl border border-neutral-300 px-3 py-3 text-base"
                />
                <div className="grid grid-cols-2 gap-3">
                  <button
                    type="button"
                    onClick={() => setRejecting(null)}
                    className={`${BIG_BUTTON} bg-white text-neutral-800`}
                  >
                    {t.cancel}
                  </button>
                  <button
                    type="button"
                    disabled={remarks.trim().length === 0 || decide.isPending}
                    onClick={() => void answer(request.id, 'reject')}
                    className={`${BIG_BUTTON} bg-danger-600 text-white`}
                  >
                    {t.reject}
                  </button>
                </div>
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-3">
                <button
                  type="button"
                  onClick={() => setRejecting(request.id)}
                  className={`${BIG_BUTTON} bg-white text-danger-700`}
                >
                  {t.reject}
                </button>
                <button
                  type="button"
                  disabled={decide.isPending}
                  onClick={() => void answer(request.id, 'approve')}
                  className={`${BIG_BUTTON} bg-success-600 text-white`}
                >
                  {t.approve}
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {failed && (
        <p role="alert" className="mt-3 text-base text-danger-700">
          {t.saveFailed}
        </p>
      )}
    </section>
  )
}
