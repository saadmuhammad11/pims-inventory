import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'

import { STATUS_LABELS } from '@/features/items/format'
import { locationLabel } from '@/features/reference/api'
import { useDownload } from '@/features/reports/api'
import {
  type Counts,
  type ScanOutcome,
  scanInto,
  useEndVerification,
  useFlagEntry,
  useTransferHere,
  useVerification,
  type VerificationDetail,
  type VerificationEntry,
} from '@/features/scan/api'
import { signal, type Tone } from '@/features/scan/feedback'
import { BIG_BUTTON } from '@/features/scan/ScanItemCard'
import { ScannerView } from '@/features/scan/ScannerView'
import { TypeCode } from '@/features/scan/TypeCode'
import { ApiError, errorMessage } from '@/lib/api/client'
import { fillIsolated } from '@/features/scan/Isolated'
import { type StaffText, useStaffText } from '@/lib/i18n/staffText'
import { useTr } from '@/lib/i18n/tr'
import { VERIFICATION_STATUS, VERIFICATION_STATUS_STYLE } from '@/pages/scan/VerificationsPage'

const OUTCOME_TEXT: Record<ScanOutcome, keyof StaffText> = {
  found: 'outcomeFound',
  elsewhere: 'outcomeElsewhere',
  already_scanned: 'outcomeAgain',
  not_found: 'outcomeNotFound',
}
const OUTCOME_STYLE: Record<ScanOutcome, string> = {
  found: 'bg-success-600 text-white',
  elsewhere: 'bg-attention-500 text-white',
  already_scanned: 'bg-neutral-700 text-white',
  not_found: 'bg-danger-600 text-white',
}
const OUTCOME_TONE: Record<ScanOutcome, Tone> = {
  found: 'found',
  elsewhere: 'elsewhere',
  already_scanned: 'again',
  not_found: 'missing',
}

interface Scanned {
  key: number
  code: string
  outcome: ScanOutcome
  name: string | null
}

/**
 * One stock-take. While it is open: "Scan items" opens the camera, which
 * stays open from one sticker to the next, with the running count and the
 * last few scans at the bottom. Finished: the three lists, moving or flagging
 * what was found in the wrong place, and the PDF / Excel report.
 */
export function VerificationPage() {
  const id = Number(useParams().id)
  const { t, language, dir, locale } = useStaffText()
  const { tr } = useTr()
  const verification = useVerification(id)
  const end = useEndVerification(id)
  const { download, busy, error: downloadError } = useDownload()
  const [params, setParams] = useSearchParams()
  const [scanning, setScanning] = useState(params.has('scan'))

  // `?scan=1` (from "Start counting") opens the camera once.
  useEffect(() => {
    if (!params.has('scan')) return
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        next.delete('scan')
        return next
      },
      { replace: true },
    )
  }, [params, setParams])

  const stop = useCallback(() => {
    setScanning(false)
    void verification.refetch()
  }, [verification])

  if (verification.isPending) return <p className="text-neutral-600">{t.loading}</p>
  if (verification.isError)
    return (
      <p role="alert" className="text-danger-700">
        {errorMessage(verification.error)}
      </p>
    )
  const data = verification.data
  const isOpen = data.status === 'open'

  async function finish() {
    if (!window.confirm(t.finishConfirm)) return
    await end.mutateAsync('finish')
    await verification.refetch()
  }
  async function cancelCount() {
    if (!window.confirm(t.cancelConfirm)) return
    await end.mutateAsync('cancel')
    await verification.refetch()
  }

  return (
    <div lang={language} dir={dir} className="mx-auto flex max-w-3xl flex-col gap-5">
      <div className="flex flex-col gap-1">
        <Link to="/verifications" className="text-sm font-medium text-primary-700">
          ← {t.stockTakeTitle}
        </Link>
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-semibold text-neutral-900">
            <bdi>{locationLabel(data.location, tr)}</bdi>
          </h1>
          <span
            className={`rounded-full px-3 py-1 text-sm font-medium ${VERIFICATION_STATUS_STYLE[data.status]}`}
          >
            {t[VERIFICATION_STATUS[data.status]]}
          </span>
        </div>
        <p className="text-sm text-neutral-600">
          <bdi>{data.department.name}</bdi> ·{' '}
          <bdi>{new Date(data.started_at).toLocaleString(locale)}</bdi> ·{' '}
          {fillIsolated(t.startedBy, { name: data.started_by.full_name })}
        </p>
      </div>

      <CountTiles counts={data.counts} />

      {isOpen && (
        <div className="flex flex-col gap-3 sm:flex-row">
          <button
            type="button"
            onClick={() => setScanning(true)}
            className={`${BIG_BUTTON} bg-primary-800 text-white`}
          >
            {t.scanItems}
          </button>
          <button
            type="button"
            onClick={() => void finish()}
            disabled={end.isPending}
            className={`${BIG_BUTTON} bg-success-600 text-white`}
          >
            {t.finishCount}
          </button>
        </div>
      )}
      {end.isError && (
        <p role="alert" className="text-danger-700">
          {errorMessage(end.error)}
        </p>
      )}

      {!isOpen && (
        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            disabled={busy !== null}
            onClick={() =>
              void download(`verification-${id}`, `/exports/verifications/${id}/pdf`, 'pdf')
            }
            className="rounded-xl bg-primary-800 px-5 py-3 text-base font-semibold text-white disabled:opacity-60"
          >
            {t.downloadPdf}
          </button>
          <button
            type="button"
            disabled={busy !== null}
            onClick={() =>
              void download(`verification-${id}`, `/exports/verifications/${id}/xlsx`, 'xlsx')
            }
            className="rounded-xl border border-primary-800 px-5 py-3 text-base font-semibold text-primary-800 disabled:opacity-60"
          >
            {t.downloadExcel}
          </button>
          {downloadError && (
            <p role="alert" className="w-full text-danger-700">
              {downloadError}
            </p>
          )}
        </div>
      )}

      <EntryList title={t.elsewhereList} entries={data.elsewhere} verification={data} highlight />
      <EntryList
        title={isOpen ? t.notScannedYet : t.missingList}
        entries={data.missing}
        verification={data}
      />
      <EntryList title={t.foundList} entries={data.found} verification={data} />

      {isOpen && (
        <button
          type="button"
          onClick={() => void cancelCount()}
          className="self-start py-2 text-base font-medium text-danger-700 underline"
        >
          {t.cancelCount}
        </button>
      )}

      {scanning && isOpen && <StockTakeCamera verificationId={id} start={data.counts} onClose={stop} />}
    </div>
  )
}

function CountTiles({ counts, dark = false }: { counts: Counts; dark?: boolean }) {
  const { t } = useStaffText()
  const tiles: [keyof StaffText, number, string][] = [
    ['countExpected', counts.expected, dark ? 'text-white' : 'text-neutral-900'],
    ['countFound', counts.found, dark ? 'text-success-300' : 'text-success-700'],
    ['countMissing', counts.missing, dark ? 'text-danger-300' : 'text-danger-700'],
    ['countElsewhere', counts.elsewhere, dark ? 'text-attention-100' : 'text-attention-800'],
  ]
  return (
    <dl className="grid grid-cols-4 gap-2">
      {tiles.map(([label, value, style]) => (
        <div
          key={label}
          className={`flex flex-col items-center rounded-xl px-1 py-2 text-center ${dark ? 'bg-white/10' : 'border border-neutral-200 bg-white'}`}
        >
          <dd className={`text-2xl font-bold tabular-nums ${style}`}>{value}</dd>
          <dt className={`text-xs leading-tight ${dark ? 'text-neutral-200' : 'text-neutral-600'}`}>
            {t[label]}
          </dt>
        </div>
      ))}
    </dl>
  )
}

function EntryList({
  title,
  entries,
  verification,
  highlight = false,
}: {
  title: string
  entries: VerificationEntry[]
  verification: VerificationDetail
  highlight?: boolean
}) {
  const { t } = useStaffText()
  return (
    <section>
      <h2 className="mb-2 text-lg font-semibold text-neutral-900">
        {title} ({entries.length})
      </h2>
      {entries.length === 0 ? (
        <p className="text-base text-neutral-500">{t.noneHere}</p>
      ) : (
        <ul
          className={`flex flex-col divide-y divide-neutral-100 rounded-2xl border bg-white ${highlight ? 'border-attention-500' : 'border-neutral-200'}`}
        >
          {entries.map((entry) => (
            <EntryRow key={`${entry.item.id}`} entry={entry} verification={verification} />
          ))}
        </ul>
      )}
    </section>
  )
}

function EntryRow({
  entry,
  verification,
}: {
  entry: VerificationEntry
  verification: VerificationDetail
}) {
  const { t } = useStaffText()
  const { tr } = useTr()
  const move = useTransferHere(verification.id)
  const flag = useFlagEntry(verification.id)
  const [flagging, setFlagging] = useState(false)
  const [note, setNote] = useState(entry.flag_note ?? '')
  const canFlag =
    entry.id !== null && entry.outcome !== 'found' && verification.status !== 'cancelled'

  return (
    <li className="flex flex-col gap-2 px-4 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <bdi className="text-base font-semibold text-neutral-900">{entry.item.name}</bdi>
        <span className="font-mono text-sm text-neutral-600" dir="ltr">
          {entry.item.asset_id}
        </span>
      </div>
      <p className="text-sm text-neutral-600">
        <bdi>{entry.item.category.name}</bdi> · <bdi>{entry.item.department.name}</bdi> ·{' '}
        <bdi>{tr(STATUS_LABELS[entry.item.status])}</bdi>
      </p>
      {entry.outcome === 'elsewhere' && (
        <p className="text-sm text-attention-800">
          {fillIsolated(t.registeredAt, {
            place: entry.registered_location
              ? locationLabel(entry.registered_location, tr)
              : t.noLocation,
          })}
        </p>
      )}
      {entry.flagged && (
        <p className="text-sm font-medium text-danger-700">
          ⚑ {t.flagged}
          {entry.flag_note ? `: ${entry.flag_note}` : ''}
        </p>
      )}
      {(entry.can_transfer || canFlag) && !flagging && (
        <div className="flex flex-wrap gap-2">
          {entry.can_transfer && (
            <button
              type="button"
              disabled={move.isPending}
              onClick={() => move.mutate({ entry, to: verification.location })}
              className="rounded-xl bg-secondary-600 px-4 py-2.5 text-base font-semibold text-white disabled:opacity-60"
            >
              {t.moveHere}
            </button>
          )}
          {canFlag && (
            <button
              type="button"
              onClick={() => setFlagging(true)}
              className="rounded-xl border border-neutral-300 px-4 py-2.5 text-base font-semibold text-neutral-800"
            >
              {t.flag}
            </button>
          )}
        </div>
      )}
      {move.isError && (
        <p role="alert" className="text-sm text-danger-700">
          {errorMessage(move.error)}
        </p>
      )}
      {flagging && entry.id !== null && (
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            flag.mutate(
              { entryId: entry.id as number, note },
              { onSuccess: () => setFlagging(false) },
            )
          }}
        >
          <label className="flex flex-col gap-1 text-sm font-medium text-neutral-700">
            {t.flagNote}
            <input
              value={note}
              onChange={(event) => setNote(event.target.value)}
              className="rounded-xl border border-neutral-300 px-3 py-2.5 text-base font-normal"
            />
          </label>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setFlagging(false)}
              className="rounded-xl border border-neutral-300 px-4 py-2.5 text-base"
            >
              {t.cancel}
            </button>
            <button
              type="submit"
              disabled={flag.isPending}
              className="rounded-xl bg-danger-600 px-4 py-2.5 text-base font-semibold text-white"
            >
              {t.save}
            </button>
          </div>
        </form>
      )}
    </li>
  )
}

/**
 * The camera for counting: each sticker read is added to the count at once,
 * with a sound that says which list it went on, and the camera stays open
 * for the next one.
 */
function StockTakeCamera({
  verificationId,
  start,
  onClose,
}: {
  verificationId: number
  start: Counts
  onClose: () => void
}) {
  const { t } = useStaffText()
  const [counts, setCounts] = useState(start)
  const [scanned, setScanned] = useState<Scanned[]>([])
  const [busy, setBusy] = useState(false)
  const [typing, setTyping] = useState(false)
  const [failed, setFailed] = useState<null | 'lookup' | 'tooMany'>(null)
  const key = useRef(0)

  const read = useCallback(
    async (code: string) => {
      setTyping(false)
      setBusy(true)
      setFailed(null)
      try {
        const answer = await scanInto(verificationId, code)
        signal(OUTCOME_TONE[answer.outcome])
        setCounts(answer.counts)
        key.current += 1
        const row = { key: key.current, code, outcome: answer.outcome, name: answer.item?.name ?? null }
        setScanned((current) => [row, ...current].slice(0, 30))
      } catch (caught) {
        signal('missing')
        setFailed(caught instanceof ApiError && caught.status === 429 ? 'tooMany' : 'lookup')
      } finally {
        setBusy(false)
      }
    },
    [verificationId],
  )

  const last = scanned[0]
  const banner = failed ? (
    <p role="alert" className="rounded-xl bg-danger-600 px-4 py-3 text-center text-lg font-semibold text-white">
      {failed === 'tooMany' ? t.tooManyLookups : t.lookupFailed}
    </p>
  ) : last ? (
    <p
      key={last.key}
      role="status"
      className={`rounded-xl px-4 py-3 text-center text-lg font-semibold ${OUTCOME_STYLE[last.outcome]}`}
    >
      {t[OUTCOME_TEXT[last.outcome]]}
      {last.name ? ` · ${last.name}` : ''}
    </p>
  ) : null

  const footer = (
    <div className="flex flex-col gap-3 rounded-2xl bg-black/70 p-3">
      <CountTiles counts={counts} dark />
      <div className="max-h-28 overflow-y-auto">
        {scanned.length === 0 ? (
          <p className="text-center text-sm text-neutral-300">{t.nothingScanned}</p>
        ) : (
          <ul aria-label={t.lastScanned} className="flex flex-col gap-1 text-sm text-white">
            {scanned.map((row) => (
              <li key={row.key} className="flex justify-between gap-3">
                <span className="truncate">{row.name ?? row.code}</span>
                <span className="shrink-0 text-neutral-300">{t[OUTCOME_TEXT[row.outcome]]}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <button
        type="button"
        onClick={onClose}
        className="rounded-xl bg-white px-4 py-3 text-lg font-semibold text-neutral-900"
      >
        {t.done}
      </button>
    </div>
  )

  return (
    <>
      <ScannerView
        onCode={(code) => void read(code)}
        paused={busy || typing}
        onClose={onClose}
        onType={() => setTyping(true)}
        banner={banner}
        footer={footer}
      />
      {typing && <TypeCode onCode={(code) => void read(code)} onClose={() => setTyping(false)} />}
    </>
  )
}
