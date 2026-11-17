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
import { errorMessage } from '@/lib/api/client'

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

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (department) update.mutate({ id: department.id, name, code }, { onSuccess: onClose })
    else create.mutate({ name, code }, { onSuccess: onClose })
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <TextField
        label="Name *"
        required
        maxLength={120}
        placeholder="e.g. Radiology"
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <TextField
        label="Code *"
        required
        pattern="[A-Za-z0-9\-]{2,10}"
        maxLength={10}
        autoCapitalize="characters"
        autoCorrect="off"
        spellCheck={false}
        hint="A short code, 2-10 letters, digits or dashes."
        placeholder="e.g. RAD"
        value={code}
        onChange={(e) => setCode(e.target.value.toUpperCase())}
      />
      <ErrorNote>{mutation.isError && errorMessage(mutation.error)}</ErrorNote>
      <FormActions
        onCancel={onClose}
        submitLabel={department ? 'Save changes' : 'Create department'}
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
  const [floor, setFloor] = useState(location?.floor ?? '')
  const [room, setRoom] = useState(location?.room ?? '')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const body = { block, floor, room: room.trim() || null }
    if (location) update.mutate({ id: location.id, ...body }, { onSuccess: onClose })
    else create.mutate({ department_id: department.id, ...body }, { onSuccess: onClose })
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <p className="text-sm text-neutral-600">
        In <strong>{department.name}</strong>.
      </p>
      <TextField
        label="Block / building *"
        required
        maxLength={80}
        placeholder="e.g. Block A"
        value={block}
        onChange={(e) => setBlock(e.target.value)}
      />
      <TextField
        label="Floor *"
        required
        maxLength={80}
        placeholder="e.g. Ground, 1, 2"
        value={floor}
        onChange={(e) => setFloor(e.target.value)}
      />
      <TextField
        label="Room"
        maxLength={80}
        placeholder="e.g. X-Ray Room 1"
        hint="Leave empty for the floor as a whole (corridors, open wards)."
        value={room}
        onChange={(e) => setRoom(e.target.value)}
      />
      <ErrorNote>{mutation.isError && errorMessage(mutation.error)}</ErrorNote>
      <FormActions
        onCancel={onClose}
        submitLabel={location ? 'Save changes' : 'Add location'}
        pending={mutation.isPending}
      />
    </form>
  )
}

function ToggleDepartment({ department, onClose }: { department: Department; onClose: () => void }) {
  const update = useUpdateDepartment()
  const deactivating = department.is_active
  return (
    <ConfirmDialog
      title={deactivating ? 'Deactivate department' : 'Reactivate department'}
      submitLabel={deactivating ? 'Deactivate' : 'Reactivate'}
      danger={deactivating}
      mutation={update}
      onClose={onClose}
      onConfirm={() =>
        update.mutate({ id: department.id, is_active: !department.is_active }, { onSuccess: onClose })
      }
    >
      {deactivating ? (
        <p>
          <strong>{department.name}</strong> can no longer be chosen for new items, transfers or
          users. Items and users already in it stay as they are. You can reactivate it at any time.
        </p>
      ) : (
        <p>
          <strong>{department.name}</strong> can be chosen again.
        </p>
      )}
    </ConfirmDialog>
  )
}

function ToggleLocation({ location, onClose }: { location: Location; onClose: () => void }) {
  const update = useUpdateLocation()
  const deactivating = location.is_active
  return (
    <ConfirmDialog
      title={deactivating ? 'Deactivate location' : 'Reactivate location'}
      submitLabel={deactivating ? 'Deactivate' : 'Reactivate'}
      danger={deactivating}
      mutation={update}
      onClose={onClose}
      onConfirm={() =>
        update.mutate({ id: location.id, is_active: !location.is_active }, { onSuccess: onClose })
      }
    >
      {deactivating ? (
        <p>
          <strong>{locationLabel(location)}</strong> can no longer be chosen. Items recorded there
          keep their location. You can reactivate it at any time.
        </p>
      ) : (
        <p>
          <strong>{locationLabel(location)}</strong> can be chosen again.
        </p>
      )}
    </ConfirmDialog>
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
  return (
    <div className="mt-3 border-t border-neutral-100 pt-3">
      {isPending && <p className="text-sm text-neutral-500">Loading…</p>}
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {locations?.length === 0 && (
        <p className="text-sm text-neutral-500">No locations yet for this department.</p>
      )}
      <ul className="divide-y divide-neutral-100">
        {locations?.map((location) => (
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
                {locationLabel(location)}
              </span>
              {!location.is_active && <ActiveBadge active={false} />}
            </div>
            <div className="flex gap-4">
              <button
                type="button"
                className={LINK}
                onClick={() => open({ kind: 'edit-location', department, location })}
              >
                Edit
              </button>
              <button
                type="button"
                className={LINK}
                onClick={() => open({ kind: 'toggle-location', department, location })}
              >
                {location.is_active ? 'Deactivate' : 'Reactivate'}
              </button>
            </div>
          </li>
        ))}
      </ul>
      <Button
        variant="secondary"
        className="mt-3 w-full sm:w-auto"
        onClick={() => open({ kind: 'add-location', department })}
      >
        Add location
      </Button>
    </div>
  )
}

const DIALOG_TITLES = {
  create: 'Add department',
  edit: 'Edit department',
  'add-location': 'Add location',
  'edit-location': 'Edit location',
} as const

export function DepartmentsPage() {
  const { data: departments, isPending, isError, error } = useAdminDepartments()
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const [expanded, setExpanded] = useState<ReadonlySet<number>>(new Set())
  const close = () => setDialog(null)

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
        title="Departments & locations"
        description="Who owns items, and the blocks, floors and rooms where items can be."
      />
      <div className="mb-4 flex justify-end">
        <Button className="w-full sm:w-auto" onClick={() => setDialog({ kind: 'create' })}>
          Add department
        </Button>
      </div>

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">Loading…</p>}
      {departments?.length === 0 && <EmptyState>No departments yet. Add the first one.</EmptyState>}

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
                  {isOpen ? 'Hide locations' : 'Locations'}
                </button>
                <button
                  type="button"
                  className={LINK}
                  onClick={() => setDialog({ kind: 'edit', department })}
                >
                  Edit
                </button>
                <button
                  type="button"
                  className={LINK}
                  onClick={() => setDialog({ kind: 'toggle', department })}
                >
                  {department.is_active ? 'Deactivate' : 'Reactivate'}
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
        <Modal title={DIALOG_TITLES[dialog.kind]} onClose={close}>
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
