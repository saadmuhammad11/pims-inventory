import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { CameraIcon } from '@/components/icons'
import { FullScreenCamera } from '@/features/areaChecks/FullScreenCamera'
import { HistoryRows } from '@/features/areaChecks/HistoryRows'
import {
  useMyHistory,
  useMyStatus,
  useSubmitCheck,
  useUploadAreaPhoto,
} from '@/features/areaChecks/capture'
import { useStaffText } from '@/lib/i18n/staffText'
import { useTr } from '@/lib/i18n/tr'

/**
 * The staff screen: a card saying whether a photo is due now, the Take Photo
 * button, and the last few checks. One photo is one check, sent the moment it
 * is taken; it answers the round that is open, or is recorded as an extra
 * check when none is - so the button always works.
 *
 * `?camera=1` (the link in the "take a photo" notification) opens the camera
 * at once, without this page being seen first.
 */
export function SubmitCheckPage() {
  const { t, language, dir, locale } = useStaffText()
  const { tr } = useTr()
  const status = useMyStatus()
  const recent = useMyHistory(3)
  const upload = useUploadAreaPhoto()
  const submit = useSubmitCheck()
  const [params, setParams] = useSearchParams()
  const asked = params.has('camera')
  const [camera, setCamera] = useState(asked)
  const close = useCallback(() => setCamera(false), [])

  // The mark is used once: taken out of the address, so going back or
  // reloading does not open the camera again. Also covers a notification
  // tapped while this page is already on screen.
  useEffect(() => {
    if (!asked) return
    setCamera(true)
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        next.delete('camera')
        return next
      },
      { replace: true },
    )
  }, [asked, setParams])

  // One photo is one check, recorded for the person's assigned location
  // (the server knows it; an administrator can correct it afterwards).
  // "Send" may be tapped again after a failure with the same picture: it is
  // uploaded once only (the server refuses the same picture twice), and the
  // second try just records the check.
  const uploaded = useRef(new WeakMap<Blob, number>())
  async function send(image: Blob) {
    let photoId = uploaded.current.get(image)
    if (photoId === undefined) {
      photoId = (await upload.mutateAsync(image)).id
      uploaded.current.set(image, photoId)
    }
    await submit.mutateAsync({ photo_ids: [photoId] })
  }

  // What is asked of the person right now, in one card.
  const due = status.data?.due ?? null
  // Until the answer is in, the card must not claim that nothing is due.
  const state = status.isPending
    ? 'loading'
    : status.isError && !status.data
      ? 'unknown'
      : !due
        ? 'idle'
        : status.data?.status === 'pending'
          ? 'due'
          : status.data?.status === 'submitted'
            ? 'sent'
            : 'idle'
  const card = {
    due: {
      style: 'border-attention-500 bg-attention-50 text-attention-900',
      dot: 'bg-attention-500',
      title: t.dueTitle,
      note: due
        ? `${t.dueBefore} ${new Date(due.closes_at).toLocaleTimeString(locale, { hour: 'numeric', minute: '2-digit' })}`
        : '',
    },
    sent: {
      style: 'border-success-300 bg-success-50 text-success-900',
      dot: 'bg-success-600',
      title: t.sentTitle,
      note: t.sentNote,
    },
    idle: {
      style: 'border-neutral-200 bg-white text-neutral-800',
      dot: 'bg-neutral-400',
      title: t.idleTitle,
      note: t.idleNote,
    },
    loading: {
      style: 'border-neutral-200 bg-white text-neutral-600',
      dot: 'animate-pulse bg-neutral-300',
      title: t.loading,
      note: '',
    },
    unknown: {
      style: 'border-neutral-200 bg-white text-neutral-800',
      dot: 'bg-neutral-400',
      title: tr('Could not check whether a photo is due'),
      note: tr('You can still take a photo.'),
    },
  }[state]

  return (
    <div lang={language} dir={dir} className="mx-auto flex max-w-xl flex-col gap-5">
      {camera && <FullScreenCamera onSend={send} onClose={close} />}

      <div
        role="status"
        data-state={state}
        className={`flex items-start gap-3 rounded-2xl border p-4 ${card.style}`}
      >
        <span className={`mt-2 size-3 shrink-0 rounded-full ${card.dot}`} aria-hidden="true" />
        <div>
          <div className="text-xl font-semibold">{card.title}</div>
          <div className="text-base">{card.note}</div>
        </div>
      </div>

      <button
        type="button"
        onClick={() => setCamera(true)}
        className="flex min-h-20 items-center justify-center gap-3 rounded-2xl bg-primary-800 px-6 text-white shadow-md transition-colors hover:bg-primary-900 active:bg-primary-900"
      >
        <span className="[&>svg]:size-9">
          <CameraIcon />
        </span>
        <span className="text-2xl font-semibold">{t.takePhoto}</span>
      </button>

      {recent.data && recent.data.items.length > 0 && (
        <section>
          <div className="mb-2 flex items-center justify-between">
            <h2 className="text-lg font-semibold text-neutral-900">{t.recent}</h2>
            <Link
              to="/area-checks/history"
              className="rounded-lg px-2 py-2 text-base font-medium text-primary-700 hover:underline"
            >
              {t.seeAll}
            </Link>
          </div>
          <HistoryRows entries={recent.data.items} />
        </section>
      )}
    </div>
  )
}
