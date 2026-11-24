import { type FormEvent, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

import { CloseButton } from '@/features/camera/CameraParts'
import { useScanSearch } from '@/features/scan/api'
import { BIG_BUTTON } from '@/features/scan/ScanItemCard'
import { useStaffText } from '@/lib/i18n/staffText'

/**
 * "Type asset ID" for a sticker that will not scan: the items whose asset id
 * (or serial number) contains what has been typed so far, and a Find button
 * for the whole code. Choosing either is the same as scanning it.
 */
export function TypeCode({ onCode, onClose }: { onCode: (code: string) => void; onClose: () => void }) {
  const { t, language, dir } = useStaffText()
  const [text, setText] = useState('')
  const [debounced, setDebounced] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const suggestions = useScanSearch(debounced)

  useEffect(() => input.current?.focus(), [])
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(text), 200)
    return () => clearTimeout(timer)
  }, [text])

  function submit(event: FormEvent) {
    event.preventDefault()
    if (text.trim()) onCode(text.trim())
  }

  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t.typeTitle}
      lang={language}
      dir={dir}
      className="fixed inset-0 z-[110] flex flex-col overflow-y-auto bg-white px-4 pb-8 pt-[calc(env(safe-area-inset-top)+1rem)]"
    >
      <CloseButton onClose={onClose} />
      <h1 className="mt-14 text-2xl font-semibold text-neutral-900">{t.typeTitle}</h1>
      <p className="mt-2 text-base text-neutral-600">{t.typeNote}</p>
      <form onSubmit={submit} className="mt-5 flex flex-col gap-3">
        <input
          ref={input}
          value={text}
          onChange={(event) => setText(event.target.value.toUpperCase())}
          placeholder="PIMS-MED-2026-000123"
          dir="ltr"
          autoCapitalize="characters"
          autoComplete="off"
          spellCheck={false}
          inputMode="text"
          aria-label={t.assetId}
          className="rounded-2xl border-2 border-neutral-300 px-4 py-4 font-mono text-xl focus:border-secondary-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={!text.trim()}
          className={`${BIG_BUTTON} bg-primary-800 text-white`}
        >
          {t.find}
        </button>
      </form>
      {suggestions.data && suggestions.data.length > 0 && (
        <ul className="mt-5 flex flex-col divide-y divide-neutral-100 rounded-2xl border border-neutral-200">
          {suggestions.data.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => onCode(item.asset_id)}
                className="flex w-full flex-col items-start gap-1 px-4 py-3 text-start active:bg-neutral-100"
              >
                <span className="font-mono text-lg text-neutral-900" dir="ltr">
                  {item.asset_id}
                </span>
                <span className="text-base text-neutral-600">{item.name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>,
    document.body,
  )
}
