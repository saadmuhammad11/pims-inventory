import { useCallback, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'

import { useAuth } from '@/features/auth/useAuth'
import { lookUp, type ScanItem, type ScanResult } from '@/features/scan/api'
import { ApiError } from '@/lib/api/client'
import { signal } from '@/features/scan/feedback'
import { ProblemForm } from '@/features/scan/ProblemForm'
import { BIG_BUTTON, ScanItemCard } from '@/features/scan/ScanItemCard'
import { ScannerView } from '@/features/scan/ScannerView'
import { TypeCode } from '@/features/scan/TypeCode'
import { useStaffText } from '@/lib/i18n/staffText'

type Step =
  | { kind: 'camera' }
  | { kind: 'type' }
  | { kind: 'looking'; code: string }
  | { kind: 'failed'; code: string; tooMany: boolean }
  | { kind: 'result'; result: ScanResult; item: ScanItem | null }
  | { kind: 'problem'; result: ScanResult; item: ScanItem }

/**
 * Scan (every role): the camera opens at once and reads a sticker by itself.
 * Then the item - administrators go to the full item page; managers and
 * staff get a simple card with big buttons. A code that matches nothing gets
 * an "Item not found" screen.
 */
export function ScanPage() {
  const { t, language, dir } = useStaffText()
  const { can } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [step, setStep] = useState<Step>({ kind: 'camera' })

  const leave = useCallback(() => {
    // Opened from a link inside the app: back; opened directly: home.
    if (location.key !== 'default') navigate(-1)
    else navigate('/')
  }, [location.key, navigate])

  const read = useCallback(
    async (code: string) => {
      signal('read')
      setStep({ kind: 'looking', code })
      try {
        const result = await lookUp(code)
        const only = result.items.length === 1 ? result.items[0] : null
        // The administration works from the full item page and its actions.
        if (only && only.access === 'full' && can('items:edit_any')) {
          navigate(`/inventory/${only.id}`)
          return
        }
        if (result.items.length === 0) signal('missing')
        setStep({ kind: 'result', result, item: only })
      } catch (caught) {
        const tooMany = caught instanceof ApiError && caught.status === 429
        setStep({ kind: 'failed', code, tooMany })
      }
    },
    [can, navigate],
  )

  const again = () => setStep({ kind: 'camera' })

  if (step.kind === 'camera') {
    return (
      <ScannerView
        onCode={(code) => void read(code)}
        onClose={leave}
        onType={() => setStep({ kind: 'type' })}
      />
    )
  }
  if (step.kind === 'type') {
    return <TypeCode onCode={(code) => void read(code)} onClose={again} />
  }

  let body
  if (step.kind === 'looking') {
    body = (
      <p role="status" className="py-16 text-center text-xl text-neutral-700">
        {t.looking}
      </p>
    )
  } else if (step.kind === 'failed') {
    body = (
      <div className="flex flex-col gap-4 py-8 text-center">
        <p role="alert" className="text-lg text-danger-700">
          {step.tooMany ? t.tooManyLookups : t.lookupFailed}
        </p>
        <button
          type="button"
          onClick={() => void read(step.code)}
          className={`${BIG_BUTTON} bg-primary-800 text-white`}
        >
          {t.tryAgain}
        </button>
        <button type="button" onClick={again} className={`${BIG_BUTTON} bg-white text-neutral-800`}>
          {t.scanNext}
        </button>
      </div>
    )
  } else if (step.kind === 'problem') {
    body = (
      <ProblemForm
        item={step.item}
        onDone={again}
        onCancel={() => setStep({ kind: 'result', result: step.result, item: step.item })}
      />
    )
  } else if (step.item) {
    const { result, item } = step
    body = (
      <ScanItemCard
        item={item}
        onScanNext={again}
        onReport={() => setStep({ kind: 'problem', result, item })}
      />
    )
  } else if (step.result.items.length > 1) {
    // A maker's serial number shared by several items: which one is this?
    const { result } = step
    body = (
      <div className="mx-auto flex max-w-md flex-col gap-4">
        <p className="text-lg text-neutral-800">{t.pickOne}</p>
        <ul className="flex flex-col gap-3">
          {result.items.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                onClick={() =>
                  item.access === 'full' && can('items:edit_any')
                    ? navigate(`/inventory/${item.id}`)
                    : setStep({ kind: 'result', result, item })
                }
                className="flex w-full flex-col items-start gap-1 rounded-2xl border border-neutral-200 bg-white px-4 py-4 text-start shadow-sm"
              >
                <span className="text-lg font-semibold text-neutral-900">{item.name}</span>
                <span className="font-mono text-base text-neutral-600" dir="ltr">
                  {item.asset_id}
                </span>
                <span className="text-sm text-neutral-500">{item.department.name}</span>
              </button>
            </li>
          ))}
        </ul>
        <button type="button" onClick={again} className={`${BIG_BUTTON} bg-primary-800 text-white`}>
          {t.scanNext}
        </button>
      </div>
    )
  } else {
    body = (
      <div className="mx-auto flex max-w-md flex-col gap-4 py-6 text-center">
        <h1 className="text-2xl font-semibold text-neutral-900">{t.notFoundTitle}</h1>
        <p className="text-base text-neutral-600">{t.notFoundNote}</p>
        <p className="break-all rounded-xl bg-neutral-100 px-4 py-3 font-mono text-lg" dir="ltr">
          {step.result.code}
        </p>
        <button type="button" onClick={again} className={`${BIG_BUTTON} bg-primary-800 text-white`}>
          {t.scanNext}
        </button>
        <button
          type="button"
          onClick={() => setStep({ kind: 'type' })}
          className={`${BIG_BUTTON} border-2 border-neutral-300 bg-white text-neutral-800`}
        >
          {t.typeAssetId}
        </button>
        {/* Administrators and managers (the roles that run stock-takes). */}
        {can('items:create') && can('verifications:manage') && (
          <Link to="/inventory/new" className={`${BIG_BUTTON} bg-secondary-600 text-white`}>
            {t.registerNew}
          </Link>
        )}
      </div>
    )
  }

  return (
    <div lang={language} dir={dir} className="px-1 py-2">
      {body}
    </div>
  )
}
