import { type ReactNode, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

import { CameraProblem, CloseButton, SAFE_BOTTOM, SAFE_TOP, Svg } from '@/features/camera/CameraParts'
import { useCamera, useFullScreen } from '@/features/camera/useCamera'
import { createDetector, type Detector } from '@/features/scan/detect'
import { createReadGate, primeSound } from '@/features/scan/feedback'
import { useStaffText } from '@/lib/i18n/staffText'

// How often the picture is looked at: the browser's own reader is quick; the
// bundled one is given more time so a cheap phone keeps up.
const LOOK_EVERY_MS = { native: 120, bundled: 220 }

interface ScannerViewProps {
  /** One call per sticker read: the same code held in view is not read again. */
  onCode: (code: string) => void
  /** While true the picture stays on screen but nothing is read (an answer is awaited). */
  paused?: boolean
  onClose: () => void
  /** "Type asset ID", for a sticker that will not scan. */
  onType: () => void
  /** Over the picture, under the frame: the last result. */
  banner?: ReactNode
  /** At the bottom: e.g. the stock-take's running count and list. */
  footer?: ReactNode
}

const Keyboard = ({ className }: { className: string }) => (
  <Svg className={className}>
    <rect x="2.5" y="6" width="19" height="12" rx="2" />
    <path d="M6 10h.01M9.5 10h.01M13 10h.01M16.5 10h.01M7.5 14h9" />
  </Svg>
)

/**
 * The rear camera over the whole screen with one frame guide in the middle.
 * Reads QR codes and barcodes by itself - nothing to press - with the
 * browser's BarcodeDetector where there is one and the bundled reader
 * everywhere else (iPhone, Firefox, most desktops).
 */
export function ScannerView({ onCode, paused = false, onClose, onType, banner, footer }: ScannerViewProps) {
  const { t, language, dir } = useStaffText()
  const root = useRef<HTMLDivElement>(null)
  const video = useRef<HTMLVideoElement>(null)
  const camera = useCamera(video)
  useFullScreen(root)
  const [readerFailed, setReaderFailed] = useState(false)

  // The loop reads these through refs, so a new callback or a pause does not
  // restart the camera or the reader.
  const onCodeRef = useRef(onCode)
  onCodeRef.current = onCode
  const pausedRef = useRef(paused)
  pausedRef.current = paused
  const gate = useRef(createReadGate())

  useEffect(() => primeSound(), [])

  useEffect(() => {
    if (camera.stage !== 'live') return
    let stopped = false
    let detector: Detector
    async function loop() {
      try {
        detector = await createDetector()
      } catch {
        setReaderFailed(true)
        return
      }
      while (!stopped) {
        const element = video.current
        if (element && element.readyState >= 2 && !pausedRef.current) {
          let code: string | null = null
          try {
            code = await detector.detect(element)
          } catch {
            code = null // a frame that could not be read; the next one may be
          }
          if (stopped) break
          if (code && gate.current.accept(code, performance.now())) onCodeRef.current(code)
          else if (!code) gate.current.accept(null, performance.now())
        }
        await new Promise((resolve) => setTimeout(resolve, LOOK_EVERY_MS[detector.kind]))
      }
    }
    void loop()
    return () => {
      stopped = true
    }
  }, [camera.stage])

  let body: ReactNode
  if (camera.stage === 'denied' || camera.stage === 'failed') {
    body = (
      <CameraProblem
        stage={camera.stage}
        problem={camera.problem}
        onRetry={() => void camera.start()}
        onClose={onClose}
      >
        <button
          type="button"
          onClick={onType}
          className="rounded-2xl border-2 border-white px-8 py-4 text-lg font-semibold text-white"
        >
          {t.typeAssetId}
        </button>
      </CameraProblem>
    )
  } else {
    body = (
      <div className="relative h-full bg-black" onPointerDown={primeSound}>
        {/* playsInline: without it an iPhone opens the video in its own player. */}
        <video ref={video} playsInline muted className="h-full w-full object-cover" />
        <CloseButton onClose={onClose} />
        <div
          className={`pointer-events-none absolute inset-x-0 top-0 flex flex-col items-center gap-4 px-4 ${SAFE_TOP}`}
        >
          <p className="mt-14 rounded-full bg-black/55 px-4 py-2 text-center text-lg font-medium text-white">
            {readerFailed ? t.cameraFailed : t.scanHint}
          </p>
        </div>
        {/* The frame guide: four corners around the middle of the picture. */}
        <div
          aria-hidden="true"
          className={`pointer-events-none absolute start-1/2 top-[40%] size-[min(70vw,18rem)] -translate-x-1/2 -translate-y-1/2 rtl:translate-x-1/2 ${paused ? 'opacity-50' : ''}`}
        >
          <span className="absolute start-0 top-0 size-10 rounded-ss-2xl border-s-4 border-t-4 border-white" />
          <span className="absolute end-0 top-0 size-10 rounded-se-2xl border-e-4 border-t-4 border-white" />
          <span className="absolute bottom-0 start-0 size-10 rounded-es-2xl border-b-4 border-s-4 border-white" />
          <span className="absolute bottom-0 end-0 size-10 rounded-ee-2xl border-b-4 border-e-4 border-white" />
        </div>
        <div className={`absolute inset-x-0 bottom-0 flex flex-col items-stretch gap-3 px-4 ${SAFE_BOTTOM}`}>
          {banner}
          <button
            type="button"
            onClick={onType}
            className="mx-auto flex items-center gap-3 rounded-2xl bg-black/60 px-6 py-4 text-lg font-semibold text-white shadow-lg active:scale-95"
          >
            <Keyboard className="size-7" />
            {t.typeAssetId}
          </button>
          {footer}
        </div>
      </div>
    )
  }

  return createPortal(
    <div
      ref={root}
      role="dialog"
      aria-modal="true"
      aria-label={t.navScan}
      lang={language}
      dir={dir}
      className="fixed inset-0 z-[100] h-dvh w-screen overflow-hidden bg-black"
    >
      {body}
    </div>,
    document.body,
  )
}
