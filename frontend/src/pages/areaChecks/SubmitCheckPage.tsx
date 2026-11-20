import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import { AuthImage } from '@/components/AuthImage'
import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, SelectField } from '@/components/ui'
import { useAllLocations } from '@/features/areaChecks/api'
import { CameraCapture } from '@/features/areaChecks/CameraCapture'
import {
  type AreaPhoto,
  type MyStatus,
  timeLeft,
  useMyStatus,
  useSubmitCheck,
  useUploadAreaPhoto,
} from '@/features/areaChecks/capture'
import { useAuth } from '@/features/auth/useAuth'
import { LINK } from '@/features/reference/adminUi'
import { locationLabel, useDepartments } from '@/features/reference/api'
import { errorMessage } from '@/lib/api/client'

function useNow(): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return now
}

function DueBanner({ status }: { status: MyStatus }) {
  const now = useNow()
  const left = status.due ? timeLeft(status.due.closes_at, now) : null

  if (!status.due || !left) {
    return (
      <p className="rounded-xl bg-neutral-100 px-4 py-3 text-sm text-neutral-700">
        No check is due right now. You can still send one if you have seen something.
      </p>
    )
  }
  if (status.status === 'submitted') {
    return (
      <p className="rounded-xl bg-success-50 px-4 py-3 text-sm text-success-800">
        Your {status.due.shift_name.toLowerCase()} check is done. Thank you. You can send another
        if you have seen something.
      </p>
    )
  }
  return (
    <div
      role="timer"
      className="flex items-center justify-between gap-4 rounded-xl bg-warning-50 px-4 py-3 text-warning-900"
    >
      <span className="text-sm font-medium">{status.due.shift_name} check is due</span>
      <span className="text-right text-sm">
        <span className="block font-mono text-lg font-semibold tabular-nums">{left}</span>
        left to send it
      </span>
    </div>
  )
}

function Received({ waiting, onAnother }: { waiting: boolean; onAnother: () => void }) {
  return (
    <div className="rounded-xl border border-success-200 bg-success-50 p-6 text-center">
      <h2 className="text-lg font-semibold text-success-900">
        {waiting ? 'Received' : 'Received, being analysed'}
      </h2>
      <p className="mt-2 text-sm text-success-800">
        {waiting
          ? 'Thank you - your check is recorded. This location is not set up for checking yet, so the photo will be analysed once an administrator has set its area type.'
          : 'Thank you. You do not need to wait: the result will appear under My history.'}
      </p>
      <div className="mt-4 flex flex-col justify-center gap-2 sm:flex-row">
        <Link
          to="/area-checks/history"
          className="rounded-lg bg-primary-800 px-4 py-2.5 text-sm font-medium text-white hover:bg-primary-900"
        >
          My history
        </Link>
        <Button variant="secondary" onClick={onAnother}>
          Send another check
        </Button>
      </div>
    </div>
  )
}

export function SubmitCheckPage() {
  const { user } = useAuth()
  const { data: status } = useMyStatus()
  const { data: locations } = useAllLocations()
  const { data: departments = [] } = useDepartments()
  const upload = useUploadAreaPhoto()
  const submit = useSubmitCheck()
  const [chosen, setChosen] = useState<string | null>(null)
  const [photos, setPhotos] = useState<AreaPhoto[]>([])
  const [done, setDone] = useState(false)

  const maxPhotos = status?.max_photos ?? 4
  // Starts at the person's usual place until they pick another.
  const locationId = chosen ?? String(status?.default_location_id ?? '')
  // Their own department's places first.
  const ordered = [...departments].sort(
    (a, b) => Number(b.id === user?.department?.id) - Number(a.id === user?.department?.id),
  )

  const here = locations?.find((l) => String(l.id) === locationId)

  function onCapture(image: Blob) {
    upload.mutate(image, { onSuccess: (photo) => setPhotos((current) => [...current, photo]) })
  }

  function send() {
    submit.mutate(
      { location_id: Number(locationId), photo_ids: photos.map((p) => p.id) },
      {
        onSuccess: () => {
          setDone(true)
          setPhotos([])
        },
      },
    )
  }

  return (
    <div className="mx-auto max-w-xl">
      <PageHeader
        title="Area check"
        description="Photograph the area you are working in, as it is right now."
      />
      {done ? (
        <Received
          waiting={submit.data?.analysis_status === 'failed'}
          onAnother={() => {
            setDone(false)
            submit.reset()
          }}
        />
      ) : (
        <div className="space-y-5">
          {status && <DueBanner status={status} />}

          <SelectField
            label="Where are you? *"
            hint="Change this if you are not at your usual place."
            value={locationId}
            onChange={(e) => setChosen(e.target.value)}
          >
            <option value="">Choose a location</option>
            {ordered.map((department) => {
              const rows = locations?.filter((l) => l.department_id === department.id) ?? []
              if (rows.length === 0) return null
              return (
                <optgroup key={department.id} label={department.name}>
                  {rows.map((location) => (
                    <option key={location.id} value={location.id}>
                      {locationLabel(location)}
                    </option>
                  ))}
                </optgroup>
              )
            })}
          </SelectField>

          <section className="space-y-3">
            <div>
              <h2 className="text-sm font-medium text-neutral-700">
                Photos ({photos.length} of {maxPhotos})
              </h2>
              <p className="text-xs text-neutral-500">
                Step back and take a wide shot that shows the floor, the walls and what is in the
                room. Add up to {maxPhotos} photos for a large area. Faces are blurred
                automatically before a photo is kept.
              </p>
            </div>

            {photos.length > 0 && (
              <ul className="grid grid-cols-2 gap-3">
                {photos.map((photo, index) => (
                  <li key={photo.id} className="overflow-hidden rounded-lg border border-neutral-200">
                    <AuthImage
                      path={`/area-checks/photos/${photo.id}/thumbnail`}
                      alt={`Photo ${index + 1}`}
                      className="aspect-[4/3] w-full object-cover"
                    />
                    <div className="flex items-center justify-between px-2 py-1.5 text-xs text-neutral-600">
                      <span>
                        {photo.faces_blurred > 0
                          ? `${photo.faces_blurred} face${photo.faces_blurred === 1 ? '' : 's'} blurred`
                          : 'No faces found'}
                      </span>
                      <button
                        type="button"
                        className={LINK}
                        onClick={() => setPhotos(photos.filter((p) => p.id !== photo.id))}
                      >
                        Remove
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}

            <ErrorNote>{upload.isError && errorMessage(upload.error)}</ErrorNote>
            {photos.length < maxPhotos && (
              <CameraCapture onCapture={onCapture} busy={upload.isPending} />
            )}
          </section>

          <ErrorNote>{submit.isError && errorMessage(submit.error)}</ErrorNote>
          <Button
            className="w-full"
            onClick={send}
            disabled={!locationId || photos.length === 0 || submit.isPending || upload.isPending}
          >
            {submit.isPending ? 'Sending…' : 'Submit check'}
          </Button>
          {here && photos.length > 0 && (
            <p className="text-center text-xs text-neutral-600">
              This check will be recorded for <strong>{locationLabel(here)}</strong>. Change the
              location above if that is not where you are.
            </p>
          )}
        </div>
      )}
    </div>
  )
}
