import { type RefObject, useCallback, useEffect, useRef, useState } from 'react'

import { useStaffText } from '@/lib/i18n/staffText'

export type CameraStage = 'starting' | 'live' | 'denied' | 'failed'

/**
 * The rear camera shown in a <video>: start, stop, and what went wrong. Shared
 * by the area-check camera and the scanner. The camera starts when the screen
 * using it mounts and its light goes out when that screen is left - also when
 * it is left while the browser is still asking for permission (the stream
 * that arrives afterwards is stopped at once).
 */
export function useCamera(video: RefObject<HTMLVideoElement | null>) {
  const { t } = useStaffText()
  // The camera must not restart because the language changed: read through a ref.
  const text = useRef(t)
  text.current = t
  const stream = useRef<MediaStream | null>(null)
  // Counts starts; a start that is no longer the latest one gives its stream back.
  const run = useRef(0)
  const [stage, setStage] = useState<CameraStage>('starting')
  const [problem, setProblem] = useState<string | null>(null)

  const stop = useCallback(() => {
    run.current += 1
    stream.current?.getTracks().forEach((track) => track.stop())
    stream.current = null
  }, [])

  const start = useCallback(async () => {
    stop()
    const mine = run.current
    setProblem(null)
    setStage('starting')
    if (!navigator.mediaDevices?.getUserMedia) {
      setProblem(text.current.noCameraSupport)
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
      if (mine !== run.current) {
        // Closed (or started again) while the browser was still asking.
        media.getTracks().forEach((track) => track.stop())
        return
      }
      stream.current = media
      if (video.current) {
        video.current.srcObject = media
        await video.current.play()
      }
      if (mine === run.current) setStage('live')
    } catch (caught) {
      if (mine !== run.current) return
      stop()
      const name = caught instanceof DOMException ? caught.name : ''
      if (name === 'NotAllowedError' || name === 'SecurityError') {
        setStage('denied')
        return
      }
      setProblem(
        name === 'NotFoundError' || name === 'OverconstrainedError'
          ? text.current.noCameraFound
          : name === 'NotReadableError'
            ? text.current.cameraBusy
            : text.current.cameraFailed,
      )
      setStage('failed')
    }
  }, [stop, video])

  useEffect(() => {
    void start()
    return stop
  }, [start, stop])

  return {
    stage,
    problem,
    start,
    stop,
    /** Is the camera still running (e.g. behind a picture being looked at)? */
    isOpen: () => stream.current !== null,
  }
}

/**
 * For a view that covers the whole screen: real full screen where the browser
 * has it (an iPhone does not, for a page - the fixed layout covers the app
 * there), and nothing of the page behind may scroll.
 */
export function useFullScreen(root: RefObject<HTMLElement | null>) {
  useEffect(() => {
    root.current?.requestFullscreen?.({ navigationUI: 'hide' }).catch(() => undefined)
    const before = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = before
      if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined)
    }
  }, [root])
}
