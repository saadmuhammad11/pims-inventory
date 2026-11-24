import { Link } from 'react-router'
import { type ReactNode, useCallback, useRef, useState } from 'react'

import { FullScreenCamera } from '@/features/areaChecks/FullScreenCamera'
import { Svg } from '@/features/camera/CameraParts'
import {
  type ProblemType,
  type ScanItem,
  uploadProblemPhoto,
  useReportProblem,
} from '@/features/scan/api'
import { BIG_BUTTON } from '@/features/scan/ScanItemCard'
import { type StaffText, useStaffText } from '@/lib/i18n/staffText'

const CHOICES: { type: ProblemType; label: keyof StaffText; icon: ReactNode }[] = [
  {
    type: 'broken',
    label: 'problemBroken',
    icon: <path d="M4 20l6-8-3-2 7-8M14 4l1 5 3 1-5 10" />,
  },
  {
    type: 'not_working',
    label: 'problemNotWorking',
    icon: (
      <>
        <path d="M12 3v8" />
        <path d="M7 6.5a7 7 0 1 0 10 0" />
        <path d="M4 4l16 16" />
      </>
    ),
  },
  {
    type: 'damaged',
    label: 'problemDamaged',
    icon: (
      <>
        <path d="M12 3l9.5 17h-19z" />
        <path d="M12 10v4M12 17.5h.01" />
      </>
    ),
  },
  {
    type: 'missing_parts',
    label: 'problemMissingParts',
    icon: (
      <>
        <path d="M4 4h7v7H4zM13 13h7v7h-7zM4 13h7v7H4z" />
        <path d="M13 4h7v7h-7z" strokeDasharray="2 2" />
      </>
    ),
  },
  {
    type: 'other',
    label: 'problemOther',
    icon: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6M12 17h.01" />
      </>
    ),
  },
]

/**
 * "Report a problem": one tap on what is wrong, an optional photo (the live
 * camera, like an area check) and an optional note. Sending opens a repair
 * for the item and tells the department's manager.
 */
export function ProblemForm({
  item,
  onDone,
  onCancel,
}: {
  item: ScanItem
  onDone: () => void
  onCancel: () => void
}) {
  const { t, language, dir } = useStaffText()
  const report = useReportProblem(item.id)
  const [type, setType] = useState<ProblemType | null>(null)
  const [note, setNote] = useState('')
  const [photoId, setPhotoId] = useState<number | null>(null)
  const [camera, setCamera] = useState(false)
  const [failed, setFailed] = useState(false)
  const [sent, setSent] = useState(false)
  const [ticketId, setTicketId] = useState<number | null>(null)
  const closeCamera = useCallback(() => setCamera(false), [])
  // The same picture sent twice (after a failure) is uploaded once.
  const uploaded = useRef(new WeakMap<Blob, number>())

  async function sendPhoto(image: Blob) {
    const known = uploaded.current.get(image)
    const id = known ?? (await uploadProblemPhoto(image))
    uploaded.current.set(image, id)
    setPhotoId(id)
  }

  async function send() {
    if (!type) return
    setFailed(false)
    try {
      const saved = await report.mutateAsync({
        problem_type: type,
        note: note.trim() || undefined,
        photo_id: photoId ?? undefined,
      })
      setTicketId(saved.ticket_id)
      setSent(true)
    } catch {
      setFailed(true)
    }
  }

  if (sent) {
    return (
      <div lang={language} dir={dir} className="mx-auto flex max-w-md flex-col items-center gap-6 py-10 text-center">
        <Svg className="size-28 text-success-600">
          <path d="M4 12.5l5 5L20 6.5" />
        </Svg>
        <p role="status" className="text-xl font-semibold text-neutral-900">
          {t.reportSent}
        </p>
        {ticketId !== null && (
          <Link to={`/tickets/${ticketId}`} className="text-lg font-medium text-primary-700 underline">
            {t.followTicket.replace('{number}', `T-${String(ticketId).padStart(6, '0')}`)}
          </Link>
        )}
        <button type="button" onClick={onDone} className={`${BIG_BUTTON} bg-primary-800 text-white`}>
          {t.scanNext}
        </button>
      </div>
    )
  }

  return (
    <div lang={language} dir={dir} className="mx-auto flex w-full max-w-md flex-col gap-5">
      <div>
        <h1 className="text-2xl font-semibold text-neutral-900">{t.problemTitle}</h1>
        <p className="mt-1 text-base text-neutral-600">
          <bdi>{item.name}</bdi>
        </p>
        <p className="whitespace-nowrap font-mono text-sm text-neutral-500" dir="ltr">
          {item.asset_id}
        </p>
      </div>
      <div role="radiogroup" aria-label={t.problemTitle} className="grid grid-cols-2 gap-3">
        {CHOICES.map((choice) => {
          const chosen = type === choice.type
          return (
            <button
              key={choice.type}
              type="button"
              role="radio"
              aria-checked={chosen}
              onClick={() => setType(choice.type)}
              className={`flex flex-col items-center gap-2 rounded-2xl border-2 px-3 py-4 text-base font-semibold transition-colors ${
                chosen
                  ? 'border-warning-600 bg-warning-50 text-warning-900'
                  : 'border-neutral-200 bg-white text-neutral-800'
              } ${choice.type === 'other' ? 'col-span-2' : ''}`}
            >
              <Svg className="size-10">{choice.icon}</Svg>
              {t[choice.label]}
            </button>
          )
        })}
      </div>

      <button
        type="button"
        onClick={() => setCamera(true)}
        className={`${BIG_BUTTON} border-2 border-neutral-300 bg-white text-neutral-800`}
      >
        {photoId !== null ? `✓ ${t.photoAdded}` : t.addPhoto}
      </button>

      <label className="flex flex-col gap-2 text-base font-medium text-neutral-800">
        {t.noteLabel}
        <textarea
          value={note}
          onChange={(event) => setNote(event.target.value)}
          rows={3}
          maxLength={2000}
          className="rounded-xl border border-neutral-300 px-3 py-3 text-base font-normal"
        />
      </label>

      {failed && (
        <p role="alert" className="rounded-xl bg-danger-50 px-4 py-3 text-base text-danger-700">
          {t.saveFailed}
        </p>
      )}
      <div className="grid grid-cols-2 gap-3">
        <button type="button" onClick={onCancel} className={`${BIG_BUTTON} bg-white text-neutral-800`}>
          {t.cancel}
        </button>
        <button
          type="button"
          disabled={!type || report.isPending}
          onClick={() => void send()}
          className={`${BIG_BUTTON} bg-warning-500 text-white`}
        >
          {report.isPending ? t.sending : t.sendReport}
        </button>
      </div>
      {camera && <FullScreenCamera onSend={sendPhoto} onClose={closeCamera} />}
    </div>
  )
}
