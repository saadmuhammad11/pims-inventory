import { type FormEvent, useState } from 'react'

import { ErrorNote, Modal, SelectField, TextField } from '@/components/ui'
import {
  type Shift,
  shiftTime,
  useAllLocations,
  useShifts,
} from '@/features/areaChecks/api'
import type { User } from '@/features/auth/types'
import { EmptyState, FormActions, LINK } from '@/features/reference/adminUi'
import { type Location, locationLabel } from '@/features/reference/api'
import { useUpdateUser, useUsers } from '@/features/users/api'
import { errorMessage } from '@/lib/api/client'
import { type Tr, useTr } from '@/lib/i18n/tr'

/** "Excused", "On leave until 1 Dec", or which shifts they are asked at. */
function summary(
  user: User,
  shifts: Shift[],
  today: string,
  tr: Tr,
): { text: string; excused: boolean } {
  if (user.area_check_exempt) return { text: tr('Excused'), excused: true }
  if (user.area_check_exempt_until && user.area_check_exempt_until >= today) {
    return {
      text: tr('On leave until {day}', { day: user.area_check_exempt_until }),
      excused: true,
    }
  }
  const own = user.area_check_shift_ids
  if (!own) return { text: tr('Every shift'), excused: false }
  const names = shifts.filter((s) => own.includes(s.id)).map((s) => s.name)
  return { text: names.join(', ') || tr('No active shift'), excused: names.length === 0 }
}

function PersonForm({
  user,
  shifts,
  locations,
  onClose,
}: {
  user: User
  shifts: Shift[]
  locations: Location[]
  onClose: () => void
}) {
  const { tr } = useTr()
  const update = useUpdateUser()
  const [locationId, setLocationId] = useState(String(user.location_id ?? ''))
  const [exempt, setExempt] = useState(user.area_check_exempt)
  const [until, setUntil] = useState(user.area_check_exempt_until ?? '')
  const [shiftIds, setShiftIds] = useState<number[]>(
    user.area_check_shift_ids ?? shifts.map((s) => s.id),
  )
  // Their own department's places first; they may still be working elsewhere.
  const sorted = [...locations].sort(
    (a, b) =>
      Number(b.department_id === user.department?.id) -
      Number(a.department_id === user.department?.id),
  )

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const every = shifts.every((s) => shiftIds.includes(s.id))
    update.mutate(
      {
        id: user.id,
        location_id: locationId ? Number(locationId) : null,
        area_check_exempt: exempt,
        area_check_exempt_until: until || null,
        area_check_shift_ids: every ? null : shiftIds,
      },
      { onSuccess: onClose },
    )
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <SelectField
        label={tr('Usual location')}
        hint={tr('Where their check starts from. They can change it if they have moved.')}
        value={locationId}
        onChange={(e) => setLocationId(e.target.value)}
      >
        <option value="">{tr('Not set')}</option>
        {sorted.map((location) => (
          <option key={location.id} value={location.id}>
            {locationLabel(location)}
          </option>
        ))}
      </SelectField>

      <fieldset>
        <legend className="mb-1 text-sm font-medium text-neutral-700">
          {tr('Shifts they work')}
        </legend>
        {shifts.map((shift) => (
          <label key={shift.id} className="flex items-center gap-2 py-1 text-sm text-neutral-800">
            <input
              type="checkbox"
              className="size-4 accent-secondary-600"
              checked={shiftIds.includes(shift.id)}
              onChange={(e) =>
                setShiftIds(
                  e.target.checked ? [...shiftIds, shift.id] : shiftIds.filter((id) => id !== shift.id),
                )
              }
            />
            {shift.name} <span dir="ltr">({shiftTime(shift)})</span>
          </label>
        ))}
        <p className="mt-1 text-xs text-neutral-500">
          {tr('They are only asked - and only counted as missed - at these shifts.')}
        </p>
      </fieldset>

      <TextField
        label={tr('On leave until')}
        type="date"
        hint={tr('Not asked up to and including this day. Clear it when they are back early.')}
        value={until}
        onChange={(e) => setUntil(e.target.value)}
      />

      <label className="flex items-start gap-3 text-sm text-neutral-800">
        <input
          type="checkbox"
          className="mt-1 size-4 accent-secondary-600"
          checked={exempt}
          onChange={(e) => setExempt(e.target.checked)}
        />
        <span>
          <span className="font-medium">{tr('Excused from area checks')}</span>
          <span className="block text-neutral-600">
            {tr('Never asked, until this is switched off.')}
          </span>
        </span>
      </label>

      <ErrorNote>{update.isError && errorMessage(update.error)}</ErrorNote>
      <FormActions onCancel={onClose} submitLabel={tr('Save')} pending={update.isPending} />
    </form>
  )
}

export function PeopleTab() {
  const { tr } = useTr()
  const [search, setSearch] = useState('')
  const { data, isPending, isError, error } = useUsers(search)
  const { data: shifts = [] } = useShifts()
  const { data: locations = [] } = useAllLocations()
  const [editing, setEditing] = useState<User | null>(null)
  const today = new Date().toLocaleDateString('en-CA') // YYYY-MM-DD, local
  const places = new Map(locations.map((l) => [l.id, locationLabel(l)]))
  // Administrators review; they are not asked to submit checks.
  const people = data?.items.filter((user) => user.role !== 'admin' && user.is_active)

  return (
    <>
      <p className="mb-4 text-sm text-neutral-600">
        {tr(
          'Managers and staff are asked for a check at each shift they work. Administrators are not.',
        )}
      </p>
      <div className="mb-4 sm:w-72">
        <TextField
          label={tr('Find a person')}
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {people?.length === 0 && <EmptyState>{tr('Nobody matches.')}</EmptyState>}

      <ul className="divide-y divide-neutral-200 rounded-xl border border-neutral-200 bg-white">
        {people?.map((user) => {
          const state = summary(user, shifts, today, tr)
          return (
            <li key={user.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 p-3">
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium text-neutral-900">{user.full_name}</div>
                <div className="truncate text-xs text-neutral-500">
                  {user.department?.name ?? tr('No department')} ·{' '}
                  {user.location_id ? places.get(user.location_id) : tr('No usual location')}
                </div>
              </div>
              <span
                className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                  state.excused ? 'bg-neutral-200 text-neutral-700' : 'bg-success-50 text-success-700'
                }`}
              >
                {state.text}
              </span>
              <button type="button" className={LINK} onClick={() => setEditing(user)}>
                {tr('Edit')}
              </button>
            </li>
          )
        })}
      </ul>

      {editing && (
        <Modal title={editing.full_name} onClose={() => setEditing(null)}>
          <PersonForm
            user={editing}
            shifts={shifts}
            locations={locations}
            onClose={() => setEditing(null)}
          />
        </Modal>
      )}
    </>
  )
}
