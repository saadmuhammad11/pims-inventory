import { type FormEvent, useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, TextField } from '@/components/ui'
import type { Department } from '@/features/auth/types'
import {
  ActiveBadge,
  ConfirmDialog,
  EmptyState,
  FormActions,
  LINK,
  fill,
} from '@/features/reference/adminUi'
import {
  type Location,
  locationLabel,
  useAdminDepartments,
  useAdminLocations,
  useCreateDepartment,
  useCreateLocation,
  useUpdateDepartment,
  useUpdateLocation,
} from '@/features/reference/api'
import { ListTextField } from '@/features/lists/ListTextField'
import { errorMessage } from '@/lib/api/client'
import { msg, useTr } from '@/lib/i18n/tr'

type Dialog =
  | { kind: 'create' }
  | { kind: 'edit' | 'toggle'; department: Department }
  | { kind: 'add-location'; department: Department }
  | { kind: 'edit-location' | 'toggle-location'; department: Department; location: Location }

function DepartmentForm({ department, onClose }: { department?: Department; onClose: () => void }) {
  const create = useCreateDepartment()
  const update = useUpdateDepartment()
  const mutation = department ? update : create
  const [name, setName] = useState(department?.name ?? '')
  const [code, setCode] = useState(department?.code ?? '')
  const [component, setComponent] = useState(department?.hospital_component ?? '')
  const { tr } = useTr()

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const body = { name, code, hospital_component: component.trim() || null }
    if (department) update.mutate({ id: department.id, ...body }, { onSuccess: onClose })
    else create.mutate(body, { onSuccess: onClose })
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <TextField
        label={tr('Name *')}
        required
        maxLength={120}
        placeholder={tr('e.g. Radiology')}
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <TextField
        label={tr('Code *')}
        required
        pattern="[A-Za-z0-9\-]{2,10}"
        maxLength={10}
        autoCapitalize="characters"
        autoCorrect="off"
        spellCheck={false}
        hint={tr('A short code, 2-10 letters, digits or dashes.')}
        placeholder={tr('e.g. RAD')}
        value={code}
        onChange={(e) => setCode(e.target.value.toUpperCase())}
      />
      <ListTextField
        kind="hospital_component"
        label={tr('Hospital component')}
        maxLength={120}
        hint={tr('The hospital or unit of PIMS this department belongs to.')}
        placeholder={tr('e.g. Children Hospital')}
        value={component}
        onChange={(e) => setComponent(e.target.value)}
      />
      <ErrorNote>{mutation.isError && errorMessage(mutation.error)}</ErrorNote>
      <FormActions
        onCancel={onClose}
        submitLabel={department ? tr('Save changes') : tr('Create department')}
        pending={mutation.isPending}
      />
    </form>
  )
}

function LocationForm({
  department,
  location,
  onClose,
}: {
  department: Department
  location?: Location
  onClose: () => void
}) {
  const create = useCreateLocation()
  const update = useUpdateLocation()
  const mutation = location ? update : create
  const [block, setBlock] = useState(location?.block ?? '')
  const [unit, setUnit] = useState(location?.unit ?? '')
  const [floor, setFloor] = useState(location?.floor ?? '')
  const [room, setRoom] = useState(location?.room ?? '')
  const { data: places } = useAdminLocations(department.id)
  const units = [...new Set((places ?? []).map((p) => p.unit).filter((u): u is string => !!u))]
  const unitsId = `units-${department.id}`
  const { tr } = useTr()

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const body = { block, unit: unit.trim() || null, floor, room: room.trim() || null }
    if (location) update.mutate({ id: location.id, ...body }, { onSuccess: onClose })
    else create.mutate({ department_id: department.id, ...body }, { onSuccess: onClose })
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <p className="text-sm text-neutral-600">
        {fill(tr('In {name}.'), { name: <strong>{department.name}</strong> })}
      </p>
      <TextField
        label={tr('Block / building *')}
        required
        maxLength={80}
        placeholder={tr('e.g. Block A')}
        value={block}
        onChange={(e) => setBlock(e.target.value)}
      />
      <TextField
        label={tr('Ward / unit')}
        maxLength={120}
        list={unitsId}
        placeholder={tr('e.g. Pharmacy, Medical Ward 3')}
        hint={tr('The ward or unit this place is part of.')}
        value={unit}
        onChange={(e) => setUnit(e.target.value)}
      />
      <datalist id={unitsId}>
        {units.sort().map((u) => (
          <option key={u} value={u} />
        ))}
      </datalist>
      <TextField
        label={tr('Floor *')}
        required
        maxLength={80}
        placeholder={tr('e.g. Ground, 1, 2')}
        value={floor}
        onChange={(e) => setFloor(e.target.value)}
      />
      <TextField
        label={tr('Room')}
        maxLength={80}
        placeholder={tr('e.g. X-Ray Room 1')}
        hint={tr('Leave empty for the floor as a whole (corridors, open wards).')}
        value={room}
        onChange={(e) => setRoom(e.target.value)}
      />
      <ErrorNote>{mutation.isError && errorMessage(mutation.error)}</ErrorNote>
      <FormActions
        onCancel={onClose}
        submitLabel={location ? tr('Save changes') : tr('Add location')}
        pending={mutation.isPending}
      />
    </form>
  )
}

function ToggleDepartment({ department, onClose }: { department: Department; onClose: () => void }) {
  const update = useUpdateDepartment()
  const deactivating = department.is_active
  const { tr } = useTr()
  const name = { name: <strong>{department.name}</strong> }
  return (
    <ConfirmDialog
      title={deactivating ? tr('Deactivate department') : tr('Reactivate department')}
      submitLabel={deactivating ? tr('Deactivate') : tr('Reactivate')}
      danger={deactivating}
      mutation={update}
      onClose={onClose}
      onConfirm={() =>
        update.mutate({ id: department.id, is_active: !department.is_active }, { onSuccess: onClose })
      }
    >
      {deactivating ? (
        <p>
          {fill(
            tr(
              '{name} can no longer be chosen for new items, transfers or users. Items and users already in it stay as they are. You can reactivate it at any time.',
            ),
            name,
          )}
        </p>
      ) : (
        <p>
          {fill(tr('{name} can be chosen again.'), name)}
        </p>
      )}
    </ConfirmDialog>
  )
}

function ToggleLocation({ location, onClose }: { location: Location; onClose: () => void }) {
  const update = useUpdateLocation()
  const deactivating = location.is_active
  const { tr } = useTr()
  const name = { name: <strong>{locationLabel(location)}</strong> }
  return (
    <ConfirmDialog
      title={deactivating ? tr('Deactivate location') : tr('Reactivate location')}
      submitLabel={deactivating ? tr('Deactivate') : tr('Reactivate')}
      danger={deactivating}
      mutation={update}
      onClose={onClose}
      onConfirm={() =>
        update.mutate({ id: location.id, is_active: !location.is_active }, { onSuccess: onClose })
      }
    >
      {deactivating ? (
        <p>
          {fill(
            tr(
              '{name} can no longer be chosen. Items recorded there keep their location. You can reactivate it at any time.',
            ),
            name,
          )}
        </p>
      ) : (
        <p>
          {fill(tr('{name} can be chosen again.'), name)}
        </p>
      )}
    </ConfirmDialog>
  )
}

/** Places grouped by unit, units alphabetical, places without a unit last. */
function byUnit(locations: Location[]): [string | null, Location[]][] {
  const groups = new Map<string | null, Location[]>()
  for (const location of locations) {
    const unit = location.unit ?? null
    groups.set(unit, [...(groups.get(unit) ?? []), location])
  }
  return [...groups.entries()].sort(([a], [b]) =>
    a === null ? 1 : b === null ? -1 : a.localeCompare(b),
  )
}

function Locations({
  department,
  open,
}: {
  department: Department
  open: (dialog: Dialog) => void
}) {
  const { data: locations, isPending, isError, error } = useAdminLocations(department.id)
  const { tr } = useTr()
  return (
    <div className="mt-3 border-t border-neutral-100 pt-3">
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {locations?.length === 0 && (
        <p className="text-sm text-neutral-500">{tr('No locations yet for this department.')}</p>
      )}
      {byUnit(locations ?? []).map(([unit, places]) => (
        <section key={unit ?? ''} className="mt-2 first:mt-0">
          <h4 className="text-xs font-semibold tracking-wide text-neutral-500 uppercase">
            {unit ?? tr('No unit')} · {places.length}
          </h4>
      <ul className="divide-y divide-neutral-100">
        {places.map((location) => (
          <li
            key={location.id}
            className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2"
          >
            <div className="flex min-w-0 items-center gap-2">
              <span
                className={`text-sm break-words ${
                  location.is_active ? 'text-neutral-800' : 'text-neutral-500 line-through'
                }`}
              >
                {locationLabel({ ...location, unit: null })}
              </span>
              {!location.is_active && <ActiveBadge active={false} />}
            </div>
            <div className="flex gap-4">
              <button
                type="button"
                className={LINK}
                onClick={() => open({ kind: 'edit-location', department, location })}
              >
                {tr('Edit')}
              </button>
              <button
                type="button"
                className={LINK}
                onClick={() => open({ kind: 'toggle-location', department, location })}
              >
                {location.is_active ? tr('Deactivate') : tr('Reactivate')}
              </button>
            </div>
          </li>
        ))}
      </ul>
        </section>
      ))}
      <Button
        variant="secondary"
        className="mt-3 w-full sm:w-auto"
        onClick={() => open({ kind: 'add-location', department })}
      >
        {tr('Add location')}
      </Button>
    </div>
  )
}

const DIALOG_TITLES = {
  create: msg('Add department'),
  edit: msg('Edit department'),
  'add-location': msg('Add location'),
  'edit-location': msg('Edit location'),
} as const

export function DepartmentsPage() {
  const { data: departments, isPending, isError, error } = useAdminDepartments()
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const [expanded, setExpanded] = useState<ReadonlySet<number>>(new Set())
  const close = () => setDialog(null)
  const { tr } = useTr()

  function toggleExpanded(id: number) {
    setExpanded((current) => {
      const next = new Set(current)
      if (!next.delete(id)) next.add(id)
      return next
    })
  }

  return (
    <>
      <PageHeader
        title={tr('Departments & locations')}
        description={tr('Who owns items, and the blocks, floors and rooms where items can be.')}
      />
      <div className="mb-4 flex justify-end">
        <Button className="w-full sm:w-auto" onClick={() => setDialog({ kind: 'create' })}>
          {tr('Add department')}
        </Button>
      </div>

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {departments?.length === 0 && <EmptyState>
          {tr('No departments yet. Add the first one.')}
        </EmptyState>}

      <ul className="space-y-3">
        {departments?.map((department) => {
          const isOpen = expanded.has(department.id)
          return (
            <li
              key={department.id}
              className={`rounded-xl border border-neutral-200 p-4 ${
                department.is_active ? 'bg-white' : 'bg-neutral-100/70'
              }`}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="font-medium break-words text-neutral-900">{department.name}</div>
                  <span className="rounded bg-neutral-100 px-1.5 py-0.5 font-mono text-xs text-neutral-700">
                    {department.code}
                  </span>
                  {department.hospital_component && (
                    <span className="ms-2 text-xs text-neutral-600">
                      {department.hospital_component}
                    </span>
                  )}
                </div>
                <ActiveBadge active={department.is_active} />
              </div>
              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2">
                <button
                  type="button"
                  className={LINK}
                  aria-expanded={isOpen}
                  onClick={() => toggleExpanded(department.id)}
                >
                  {isOpen ? tr('Hide locations') : tr('Locations')}
                </button>
                <button
                  type="button"
                  className={LINK}
                  onClick={() => setDialog({ kind: 'edit', department })}
                >
                  {tr('Edit')}
                </button>
                <button
                  type="button"
                  className={LINK}
                  onClick={() => setDialog({ kind: 'toggle', department })}
                >
                  {department.is_active ? tr('Deactivate') : tr('Reactivate')}
                </button>
              </div>
              {isOpen && <Locations department={department} open={setDialog} />}
            </li>
          )
        })}
      </ul>

      {dialog?.kind === 'toggle' && (
        <ToggleDepartment department={dialog.department} onClose={close} />
      )}
      {dialog?.kind === 'toggle-location' && (
        <ToggleLocation location={dialog.location} onClose={close} />
      )}
      {dialog && dialog.kind !== 'toggle' && dialog.kind !== 'toggle-location' && (
        <Modal title={tr(DIALOG_TITLES[dialog.kind])} onClose={close}>
          {dialog.kind === 'create' && <DepartmentForm onClose={close} />}
          {dialog.kind === 'edit' && (
            <DepartmentForm department={dialog.department} onClose={close} />
          )}
          {dialog.kind === 'add-location' && (
            <LocationForm department={dialog.department} onClose={close} />
          )}
          {dialog.kind === 'edit-location' && (
            <LocationForm
              department={dialog.department}
              location={dialog.location}
              onClose={close}
            />
          )}
        </Modal>
      )}
    </>
  )
}
