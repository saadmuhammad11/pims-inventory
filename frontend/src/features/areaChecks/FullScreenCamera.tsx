import { type ReactNode, useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

import { errorMessage } from '@/lib/api/client'

const MAX_SIDE = 1920
const JPEG_QUALITY = 0.88
const DONE_MS = 2000

type Stage = 'starting' | 'live' | 'preview' | 'sending' | 'done' | 'denied' | 'failed'

interface FullScreenCameraProps {
  /** Sends the picture; rejects with the reason if it could not be sent. */
  onSend: (image: Blob) => Promise<unknown>
  /** Closed by the person, or finished. */
  onClose: () => void
}

function Svg({ children, className }: { children: ReactNode; className: string }) {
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

const Cross = ({ className }: { className: string }) => (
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
const SAFE_TOP = 'pt-[calc(env(safe-area-inset-top)+0.75rem)]'
const SAFE_BOTTOM = 'pb-[calc(env(safe-area-inset-bottom)+1.5rem)]'
const ROUND =
  'flex items-center justify-center rounded-full shadow-lg transition-transform active:scale-95 disabled:opacity-60'

/**
 * The camera over the whole screen: a shutter and a close button, then the
 * picture with "send" and "retake", then a tick. The live camera only - there
 * is deliberately no way to pick a file.
 */
export function FullScreenCamera({ onSend, onClose }: FullScreenCameraProps) {
  const root = useRef<HTMLDivElement>(null)
  const video = useRef<HTMLVideoElement>(null)
  const stream = useRef<MediaStream | null>(null)
  const [stage, setStage] = useState<Stage>('starting')
  const [shot, setShot] = useState<{ blob: Blob; url: string } | null>(null)
  const [problem, setProblem] = useState<string | null>(null)

  const stopCamera = useCallback(() => {
    stream.current?.getTracks().forEach((track) => track.stop())
    stream.current = null
  }, [])

  const startCamera = useCallback(async () => {
    setProblem(null)
    setStage('starting')
    if (!navigator.mediaDevices?.getUserMedia) {
      setProblem('This browser cannot open the camera from a web page.')
      setStage('failed')
      return
    }
    try {
      const media = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: {
          facingMode: { ideal: 'environment' },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
        },
      })
      stream.current = media
      if (video.current) {
        video.current.srcObject = media
        await video.current.play()
      }
      setStage('live')
    } catch (caught) {
      stopCamera()
      const name = caught instanceof DOMException ? caught.name : ''
      if (name === 'NotAllowedError' || name === 'SecurityError') {
        setStage('denied')
        return
      }
      setProblem(
        name === 'NotFoundError' || name === 'OverconstrainedError'
          ? 'No camera was found on this device.'
          : name === 'NotReadableError'
            ? 'The camera is being used by another app. Close it and try again.'
            : 'The camera could not be started.',
      )
      setStage('failed')
    }
  }, [stopCamera])

  // Opened by the tap that brought this on screen. True full screen where the
  // browser has it (an iPhone does not, for a page: the fixed layout covers
  // the app there). The camera light must go out when this is left.
  useEffect(() => {
    const element = root.current
    element?.requestFullscreen?.({ navigationUI: 'hide' }).catch(() => undefined)
    void startCamera()
    return () => {
      stopCamera()
      if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined)
    }
  }, [startCamera, stopCamera])

  // Nothing of the page behind may scroll.
  useEffect(() => {
    const before = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = before
    }
  }, [])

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
        setStage('preview')
      },
      'image/jpeg',
      JPEG_QUALITY,
    )
  }

  function retake() {
    setProblem(null)
    setShot(null)
    // The camera is still running behind the picture.
    if (stream.current) setStage('live')
    else void startCamera()
  }

  async function send() {
    if (!shot) return
    setProblem(null)
    setStage('sending')
    try {
      await onSend(shot.blob)
      stopCamera()
      setStage('done')
    } catch (caught) {
      setProblem(errorMessage(caught))
      setStage('preview')
    }
  }

  const closeButton = (
    <button
      type="button"
      aria-label="Close"
      onClick={onClose}
      className={`absolute right-4 z-10 size-12 bg-black/55 text-white ${ROUND} top-[calc(env(safe-area-inset-top)+0.75rem)]`}
    >
      <Cross className="size-7" />
    </button>
  )

  let body: ReactNode
  if (stage === 'done') {
    body = (
      <div
        role="status"
        className="flex h-full flex-col items-center justify-center gap-6 bg-success-600 text-white"
      >
        <Tick className="size-40" />
        <p className="text-4xl font-semibold">
          Done / <span lang="ur" dir="rtl">ہو گیا</span>
        </p>
      </div>
    )
  } else if (stage === 'denied') {
    body = (
      <div
        className={`flex h-full flex-col items-center justify-center gap-5 bg-neutral-950 px-6 text-center text-white ${SAFE_TOP} ${SAFE_BOTTOM}`}
      >
        {closeButton}
        <CameraBlocked className="size-28 text-warning-300" />
        <h1 className="text-2xl font-semibold">Allow the camera</h1>
        <ol className="max-w-sm list-decimal space-y-2 pl-6 text-left text-lg">
          <li>Tap the lock or settings icon beside the web address at the top.</li>
          <li>
            Open <strong>Permissions</strong> and set <strong>Camera</strong> to{' '}
            <strong>Allow</strong>.
          </li>
          <li>Come back here and tap Try again.</li>
        </ol>
        <p className="max-w-sm text-sm text-neutral-300">
          iPhone: Settings &gt; Apps &gt; Safari &gt; Camera &gt; Allow.
        </p>
        <button
          type="button"
          onClick={() => void startCamera()}
          className="mt-2 rounded-2xl bg-white px-8 py-4 text-lg font-semibold text-neutral-900"
        >
          Try again
        </button>
      </div>
    )
  } else if (stage === 'failed') {
    body = (
      <div className="flex h-full flex-col items-center justify-center gap-5 bg-neutral-950 px-6 text-center text-white">
        {closeButton}
        <CameraBlocked className="size-28 text-warning-300" />
        <p className="max-w-sm text-lg">{problem}</p>
        <button
          type="button"
          onClick={() => void startCamera()}
          className="rounded-2xl bg-white px-8 py-4 text-lg font-semibold text-neutral-900"
        >
          Try again
        </button>
      </div>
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
              aria-label="Take photo"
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
                <span className="text-base font-medium drop-shadow">
                  Retake / <span lang="ur" dir="rtl">دوبارہ</span>
                </span>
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
                  {stage === 'sending' ? 'Sending…' : 'Send / '}
                  {stage !== 'sending' && (
                    <span lang="ur" dir="rtl">
                      بھیجیں
                    </span>
                  )}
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
      aria-label="Camera"
      className="fixed inset-0 z-[100] h-dvh w-screen overflow-hidden bg-black"
    >
      {body}
    </div>,
    document.body,
  )
}
