import type { ReactNode } from 'react'

import type { CameraStage } from '@/features/camera/useCamera'
import { useStaffText } from '@/lib/i18n/staffText'

export function Svg({ children, className }: { children: ReactNode; className: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      {children}
    </svg>
  )
}

export const Cross = ({ className }: { className: string }) => (
  <Svg className={className}>
    <path d="M6 6l12 12M18 6L6 18" />
  </Svg>
)

const CameraBlocked = ({ className }: { className: string }) => (
  <Svg className={className}>
    <path d="M4 8h3l1.5-2h7L17 8h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z" />
    <circle cx="12" cy="13" r="3.5" />
    <path d="M3 3l18 18" />
  </Svg>
)

// Room for a notch at the top and the home bar at the bottom.
export const SAFE_TOP = 'pt-[calc(env(safe-area-inset-top)+0.75rem)]'
export const SAFE_BOTTOM = 'pb-[calc(env(safe-area-inset-bottom)+1.5rem)]'
export const ROUND =
  'flex items-center justify-center rounded-full shadow-lg transition-transform active:scale-95 disabled:opacity-60'

/** The X in the corner of a full-screen camera. */
export function CloseButton({ onClose }: { onClose: () => void }) {
  const { t } = useStaffText()
  return (
    <button
      type="button"
      aria-label={t.close}
      onClick={onClose}
      className={`absolute right-4 z-10 size-12 bg-black/55 text-white ${ROUND} top-[calc(env(safe-area-inset-top)+0.75rem)]`}
    >
      <Cross className="size-7" />
    </button>
  )
}

/**
 * What a full-screen camera shows instead of the picture when the camera is
 * blocked ("Allow the camera", with the steps) or cannot be used.
 */
export function CameraProblem({
  stage,
  problem,
  onRetry,
  onClose,
  children,
}: {
  stage: Extract<CameraStage, 'denied' | 'failed'>
  problem: string | null
  onRetry: () => void
  onClose: () => void
  /** Another way forward, under "Try again" (e.g. typing the asset id). */
  children?: ReactNode
}) {
  const { t } = useStaffText()
  return (
    <div
      className={`flex h-full flex-col items-center justify-center gap-5 bg-neutral-950 px-6 text-center text-white ${SAFE_TOP} ${SAFE_BOTTOM}`}
    >
      <CloseButton onClose={onClose} />
      <CameraBlocked className="size-28 text-warning-300" />
      {stage === 'denied' ? (
        <>
          <h1 className="text-2xl font-semibold">{t.allowCamera}</h1>
          <ol className="max-w-sm list-decimal space-y-2 ps-6 text-start text-lg">
            <li>{t.allowStep1}</li>
            <li>{t.allowStep2}</li>
            <li>{t.allowStep3}</li>
          </ol>
          <p className="max-w-sm text-sm text-neutral-300">{t.allowIphone}</p>
        </>
      ) : (
        <p className="max-w-sm text-lg">{problem}</p>
      )}
      <button
        type="button"
        onClick={onRetry}
        className="mt-2 rounded-2xl bg-white px-8 py-4 text-lg font-semibold text-neutral-900"
      >
        {t.tryAgain}
      </button>
      {children}
    </div>
  )
}
