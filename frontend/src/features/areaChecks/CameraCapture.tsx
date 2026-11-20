import { useCallback, useEffect, useRef, useState } from 'react'

import { CameraIcon } from '@/components/icons'
import { Button, ErrorNote } from '@/components/ui'

const MAX_SIDE = 1920
const JPEG_QUALITY = 0.88

function problem(error: unknown): string {
  const name = error instanceof DOMException ? error.name : ''
  if (name === 'NotAllowedError' || name === 'SecurityError') {
    return 'The camera is blocked. Allow camera access for this site in your browser settings, then try again.'
  }
  if (name === 'NotFoundError' || name === 'OverconstrainedError') {
    return 'No camera was found on this device.'
  }
  if (name === 'NotReadableError') {
    return 'The camera is being used by another app. Close it and try again.'
  }
  return 'The camera could not be started.'
}

interface CameraCaptureProps {
  /** Called with each picture taken. */
  onCapture: (image: Blob) => void
  /** Greys out the shutter (e.g. while a picture is being sent). */
  busy?: boolean
  disabled?: boolean
  /** Open the camera as soon as this is shown (the tap that showed it was the ask). */
  autoStart?: boolean
  /** Called when the camera is closed or could not be opened. */
  onClose?: () => void
}

/**
 * The live camera, and a shutter button. There is deliberately no way to pick
 * a file: an area check has to show the place as it is now.
 */
export function CameraCapture({
  onCapture,
  busy,
  disabled,
  autoStart,
  onClose,
}: CameraCaptureProps) {
  const video = useRef<HTMLVideoElement>(null)
  const stream = useRef<MediaStream | null>(null)
  const [state, setState] = useState<'off' | 'starting' | 'on'>('off')
  const [error, setError] = useState<string | null>(null)

  const stop = useCallback(() => {
    stream.current?.getTracks().forEach((track) => track.stop())
    stream.current = null
    setState('off')
  }, [])

  // The camera light must go out when the page is left.
  useEffect(() => stop, [stop])

  async function start() {
    setError(null)
    if (!navigator.mediaDevices?.getUserMedia) {
      setError('This browser cannot open the camera from a web page.')
      return
    }
    setState('starting')
    try {
      const media = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1080 } },
      })
      stream.current = media
      if (video.current) {
        video.current.srcObject = media
        await video.current.play()
      }
      setState('on')
    } catch (caught) {
      stop()
      setError(problem(caught))
    }
  }

  // Opened by the tap that brought this on screen: no second button to find.
  useEffect(() => {
    if (autoStart) void start()
    // Only when first shown.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  function shoot() {
    const element = video.current
    if (!element || !element.videoWidth) return
    const scale = Math.min(1, MAX_SIDE / Math.max(element.videoWidth, element.videoHeight))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(element.videoWidth * scale)
    canvas.height = Math.round(element.videoHeight * scale)
    canvas.getContext('2d')?.drawImage(element, 0, 0, canvas.width, canvas.height)
    canvas.toBlob((blob) => blob && onCapture(blob), 'image/jpeg', JPEG_QUALITY)
  }

  return (
    <div className="space-y-3">
      <div
        className={`relative overflow-hidden rounded-xl bg-neutral-900 ${state === 'off' ? 'hidden' : ''}`}
      >
        {/* playsInline: without it an iPhone opens the video full screen. */}
        <video ref={video} playsInline muted className="aspect-[4/3] w-full object-cover" />
        {state === 'starting' && (
          <p className="absolute inset-0 flex items-center justify-center text-sm text-white">
            Starting the camera…
          </p>
        )}
      </div>
      <ErrorNote>{error}</ErrorNote>
      {state === 'on' ? (
        <div className="flex gap-2">
          <Button className="flex-1 gap-2" onClick={shoot} disabled={busy || disabled}>
            <CameraIcon />
            {busy ? 'Sending…' : 'Take photo'}
          </Button>
          <Button
            variant="secondary"
            onClick={() => {
              stop()
              onClose?.()
            }}
          >
            Close camera
          </Button>
        </div>
      ) : (
        <Button
          className="w-full gap-2"
          onClick={start}
          disabled={state === 'starting' || disabled}
        >
          <CameraIcon />
          Open camera
        </Button>
      )}
    </div>
  )
}
