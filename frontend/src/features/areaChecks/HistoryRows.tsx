import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'

import { AuthImage } from '@/components/AuthImage'
import type { HistoryEntry } from '@/features/areaChecks/capture'
import { useStaffText } from '@/lib/i18n/staffText'

type Status = HistoryEntry['status']

// Green tick, orange exclamation mark, grey dash: the shape says it as well
// as the colour.
const MARK: Record<Status, { style: string; path: string }> = {
  ok: { style: 'bg-success-600', path: 'M5 12.5l4.5 4.5L19 7.5' },
  problem: { style: 'bg-attention-500', path: 'M12 5.5v8M12 17.6v.4' },
  missed: { style: 'bg-neutral-400', path: 'M6.5 12h11' },
}

function StatusMark({ status, label }: { status: Status; label: string }) {
  const mark = MARK[status]
  return (
    <span
      role="img"
      aria-label={label}
      data-status={status}
      className={`flex size-11 shrink-0 items-center justify-center rounded-full text-white ${mark.style}`}
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="3"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
        className="size-7"
      >
        <path d={mark.path} />
      </svg>
    </span>
  )
}

/** One photo over the whole screen; a tap anywhere, or Escape, closes it. */
function FullScreenPhoto({
  photoId,
  closeLabel,
  onClose,
}: {
  photoId: number
  closeLabel: string
  onClose: () => void
}) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && onClose()
    const before = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    window.addEventListener('keydown', onKey)
    return () => {
      document.body.style.overflow = before
      window.removeEventListener('keydown', onKey)
    }
  }, [onClose])

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      onClick={onClose}
      className="fixed inset-0 z-[100] flex h-dvh w-screen items-center justify-center bg-black"
    >
      <AuthImage
        path={`/area-checks/photos/${photoId}`}
        alt=""
        className="h-full w-full object-contain"
      />
      <button
        type="button"
        aria-label={closeLabel}
        onClick={onClose}
        className="absolute right-4 top-[calc(env(safe-area-inset-top)+0.75rem)] flex size-12 items-center justify-center rounded-full bg-black/55 text-white"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          aria-hidden="true"
          className="size-7"
        >
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
    </div>,
    document.body,
  )
}

/**
 * Rows of the person's own history: photo, date and time, one coloured mark.
 * Nothing else on purpose. Tapping a photo shows it over the whole screen.
 */
export function HistoryRows({ entries }: { entries: HistoryEntry[] }) {
  const { t, locale } = useStaffText()
  const [open, setOpen] = useState<number | null>(null)
  const label: Record<Status, string> = {
    ok: t.statusOk,
    problem: t.statusProblem,
    missed: t.statusMissed,
  }
  const day = (iso: string) =>
    new Date(iso).toLocaleDateString(locale, {
      day: 'numeric',
      month: 'long',
      year: 'numeric',
    })
  const clock = (iso: string) =>
    new Date(iso).toLocaleTimeString(locale, {
      hour: 'numeric',
      minute: '2-digit',
    })

  return (
    <>
      {open !== null && (
        <FullScreenPhoto photoId={open} closeLabel={t.close} onClose={() => setOpen(null)} />
      )}
      <ul className="space-y-2">
        {entries.map((entry) => (
          <li
            key={entry.key}
            className="flex items-center gap-4 rounded-2xl border border-neutral-200 bg-white p-3"
          >
            {entry.photo && !entry.photo.purged_at ? (
              <button
                type="button"
                aria-label={t.openPhoto}
                onClick={() => setOpen(entry.photo?.id ?? null)}
                className="shrink-0 rounded-xl focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-secondary-500"
              >
                <AuthImage
                  path={`/area-checks/photos/${entry.photo.id}/thumbnail`}
                  alt=""
                  className="size-20 rounded-xl object-cover"
                />
              </button>
            ) : (
              // Missed (no photo was sent), or the file has passed its keeping time.
              <div
                role="img"
                aria-label={entry.photo ? t.photoGone : undefined}
                className="size-20 shrink-0 rounded-xl bg-neutral-100"
              />
            )}
            <div className="min-w-0 flex-1">
              <div className="text-lg font-medium text-neutral-900">{day(entry.at)}</div>
              <div className="text-base text-neutral-600">{clock(entry.at)}</div>
            </div>
            <StatusMark status={entry.status} label={label[entry.status]} />
          </li>
        ))}
      </ul>
    </>
  )
}
