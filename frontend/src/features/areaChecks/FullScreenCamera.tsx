import { type ReactNode, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

import {
  CameraProblem,
  CloseButton,
  ROUND,
  SAFE_BOTTOM,
  Svg,
} from '@/features/camera/CameraParts'
import { useCamera, useFullScreen } from '@/features/camera/useCamera'
import { ApiError } from '@/lib/api/client'
import { useStaffText } from '@/lib/i18n/staffText'

const MAX_SIDE = 1920
const JPEG_QUALITY = 0.88
const DONE_MS = 2000

// What is on screen once the camera itself is running.
type Step = 'camera' | 'preview' | 'sending' | 'done'

interface FullScreenCameraProps {
  /** Sends the picture; rejects with the reason if it could not be sent. */
  onSend: (image: Blob) => Promise<unknown>
  /** Closed by the person, or finished. */
  onClose: () => void
}

const Tick = ({ className }: { className: string }) => (
  <Svg className={className}>
    <path d="M4 12.5l5 5L20 6.5" />
  </Svg>
)

const Retake = ({ className }: { className: string }) => (
  <Svg className={className}>
    <path d="M4 12a8 8 0 1 0 2.6-5.9" />
    <path d="M4 4v4.5h4.5" />
  </Svg>
)

/**
 * The camera over the whole screen: a shutter and a close button, then the
 * picture with "send" and "retake", then a tick. The live camera only - there
 * is deliberately no way to pick a file.
 */
export function FullScreenCamera({ onSend, onClose }: FullScreenCameraProps) {
  const { t, language, dir } = useStaffText()
  const root = useRef<HTMLDivElement>(null)
  const video = useRef<HTMLVideoElement>(null)
  // Opened by the tap that brought this on screen; the camera light goes out
  // when this is left.
  const camera = useCamera(video)
  useFullScreen(root)
  const [step, setStep] = useState<Step>('camera')
  const [shot, setShot] = useState<{ blob: Blob; url: string } | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const stage = step === 'camera' ? camera.stage : step

  useEffect(() => {
    if (stage !== 'done') return
    const timer = setTimeout(onClose, DONE_MS)
    return () => clearTimeout(timer)
  }, [stage, onClose])

  useEffect(() => () => void (shot && URL.revokeObjectURL(shot.url)), [shot])

  function shoot() {
    const element = video.current
    if (!element || !element.videoWidth) return
    const scale = Math.min(1, MAX_SIDE / Math.max(element.videoWidth, element.videoHeight))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(element.videoWidth * scale)
    canvas.height = Math.round(element.videoHeight * scale)
    canvas.getContext('2d')?.drawImage(element, 0, 0, canvas.width, canvas.height)
    canvas.toBlob(
      (blob) => {
        if (!blob) return
        setShot({ blob, url: URL.createObjectURL(blob) })
        setStep('preview')
      },
      'image/jpeg',
      JPEG_QUALITY,
    )
  }

  function retake() {
    setProblem(null)
    setShot(null)
    // The camera is still running behind the picture.
    setStep('camera')
    if (!camera.isOpen()) void camera.start()
  }

  async function send() {
    if (!shot) return
    setProblem(null)
    setStep('sending')
    try {
      await onSend(shot.blob)
      camera.stop()
      setStep('done')
    } catch (caught) {
      // The server explains in English; this screen speaks the person's
      // language, so it says only what to do next.
      setProblem(caught instanceof ApiError && caught.status === 409 ? t.samePhoto : t.sendFailed)
      setStep('preview')
    }
  }

  const closeButton = <CloseButton onClose={onClose} />

  let body: ReactNode
  if (stage === 'done') {
    body = (
      <div
        role="status"
        className="flex h-full flex-col items-center justify-center gap-6 bg-success-600 text-white"
      >
        <Tick className="size-40" />
        <p className="text-4xl font-semibold">{t.done}</p>
      </div>
    )
  } else if (stage === 'denied' || stage === 'failed') {
    body = (
      <CameraProblem
        stage={stage}
        problem={camera.problem}
        onRetry={() => void camera.start()}
        onClose={onClose}
      />
    )
  } else {
    const showing = stage === 'preview' || stage === 'sending'
    body = (
      <div className="relative h-full bg-black">
        {/* playsInline: without it an iPhone opens the video in its own player. */}
        <video
          ref={video}
          playsInline
          muted
          className={`h-full w-full object-cover ${showing ? 'invisible' : ''}`}
        />
        {showing && shot && (
          <img src={shot.url} alt="" className="absolute inset-0 h-full w-full object-contain" />
        )}
        {stage !== 'sending' && closeButton}
        {problem && (
          <p
            role="alert"
            className="absolute inset-x-4 top-[calc(env(safe-area-inset-top)+4.5rem)] rounded-xl bg-danger-600 px-4 py-3 text-center text-base font-medium text-white"
          >
            {problem}
          </p>
        )}
        <div
          className={`absolute inset-x-0 bottom-0 flex items-end justify-center gap-16 ${SAFE_BOTTOM}`}
        >
          {stage === 'live' && (
            <button
              type="button"
              aria-label={t.shutter}
              onClick={shoot}
              className={`size-24 border-4 border-white bg-white/30 ${ROUND}`}
            >
              <span className="size-[4.25rem] rounded-full bg-white" />
            </button>
          )}
          {showing && (
            <>
              <button
                type="button"
                onClick={retake}
                disabled={stage === 'sending'}
                className="flex flex-col items-center gap-2 text-white"
              >
                <span className={`size-20 bg-white/20 ${ROUND}`}>
                  <Retake className="size-10" />
                </span>
                <span className="text-base font-medium drop-shadow">{t.retake}</span>
              </button>
              <button
                type="button"
                onClick={() => void send()}
                disabled={stage === 'sending'}
                className="flex flex-col items-center gap-2 text-white"
              >
                <span className={`size-24 bg-success-600 ${ROUND}`}>
                  <Tick className="size-14" />
                </span>
                <span className="text-base font-medium drop-shadow">
                  {stage === 'sending' ? t.sending : t.send}
                </span>
              </button>
            </>
          )}
        </div>
      </div>
    )
  }

  return createPortal(
    <div
      ref={root}
      role="dialog"
      aria-modal="true"
      aria-label={t.camera}
      lang={language}
      dir={dir}
      className="fixed inset-0 z-[100] h-dvh w-screen overflow-hidden bg-black"
    >
      {body}
    </div>,
    document.body,
  )
}
