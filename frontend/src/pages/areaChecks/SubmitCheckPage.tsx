import { useCallback, useState } from 'react'
import { Link } from 'react-router'

import { CameraIcon } from '@/components/icons'
import { FullScreenCamera } from '@/features/areaChecks/FullScreenCamera'
import { useSubmitCheck, useUploadAreaPhoto } from '@/features/areaChecks/capture'

/**
 * The staff screen: Take Photo, and History. Nothing else. One photo is one
 * check, sent the moment it is taken; it answers the round that is open, or
 * is recorded as an extra check when none is - so the button always works.
 */
export function SubmitCheckPage() {
  const upload = useUploadAreaPhoto()
  const submit = useSubmitCheck()
  const [camera, setCamera] = useState(false)
  const close = useCallback(() => setCamera(false), [])

  // One photo is one check, recorded for the person's assigned location
  // (the server knows it; an administrator can correct it afterwards).
  async function send(image: Blob) {
    const photo = await upload.mutateAsync(image)
    await submit.mutateAsync({ photo_ids: [photo.id] })
  }

  return (
    <div className="mx-auto flex min-h-[calc(100dvh-11rem)] max-w-xl flex-col gap-4">
      {camera && <FullScreenCamera onSend={send} onClose={close} />}
      <button
        type="button"
        onClick={() => setCamera(true)}
        className="flex flex-1 flex-col items-center justify-center gap-4 rounded-3xl bg-primary-800 text-white shadow-lg transition-colors hover:bg-primary-900 active:bg-primary-900 disabled:opacity-60"
      >
        <span className="[&>svg]:size-28">
          <CameraIcon />
        </span>
        <span className="text-3xl font-semibold">Take Photo</span>
      </button>
      <Link
        to="/area-checks/history"
        className="rounded-2xl border border-neutral-300 bg-white py-4 text-center text-lg font-medium text-neutral-800 hover:bg-neutral-50"
      >
        History
      </Link>
    </div>
  )
}
