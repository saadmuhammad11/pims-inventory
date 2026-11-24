import { type FormEvent, type ReactNode, useState } from 'react'

import { Button, ErrorNote, Modal, SelectField, TextAreaField, TextField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { STATUS_LABELS } from '@/features/items/format'
import type { ChangeRequest, ItemDetail, ItemStatus, Repair } from '@/features/items/types'
import {
  useChangeStatus,
  useCloseRepair,
  useDecideRequest,
  useLogRepair,
  useTransferItem,
  useUpdateRepairVendor,
} from '@/features/lifecycle/api'
import { requestFrom, requestTitle } from '@/features/lifecycle/describe'
import { locationLabel, useDepartments, useLocations } from '@/features/reference/api'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

interface DialogProps {
  onClose: () => void
  /** Told what happened so the page can say "sent for approval". */
  onDone?: (request: ChangeRequest) => void
}

export function Actions({
  onClose,
  label,
  pending,
  danger,
}: {
  onClose: () => void
  label: string
  pending: boolean
  danger?: boolean
}) {
  const { tr } = useTr()
  return (
    <div className="flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end">
      <Button variant="secondary" onClick={onClose}>
        {tr('Cancel')}
      </Button>
      <Button type="submit" variant={danger ? 'danger' : 'primary'} disabled={pending}>
        {pending ? tr('Saving…') : label}
      </Button>
    </div>
  )
}

function Note({ tone, children }: { tone: 'info' | 'warn'; children: ReactNode }) {
  return (
    <p
      className={`rounded-lg px-3 py-2 text-sm ${
        tone === 'warn' ? 'bg-warning-50 text-warning-900' : 'bg-neutral-50 text-neutral-600'
      }`}
    >
      {children}
    </p>
  )
}

const today = () => new Date().toLocaleDateString('en-CA') // YYYY-MM-DD in local time

// --- status ---------------------------------------------------------------------

const RESTRICTED: ItemStatus[] = ['condemned', 'disposed']

export function StatusDialog({ item, onClose, onDone }: DialogProps & { item: ItemDetail }) {
  const { can } = useAuth()
  const { tr, language } = useTr()
  const changeStatus = useChangeStatus(item.id)
  const options = (Object.keys(STATUS_LABELS) as ItemStatus[]).filter((s) => s !== item.status)
  const [status, setStatus] = useState<ItemStatus>(options[0])
  const [reason, setReason] = useState('')

  const needsApproval =
    !can('status:approve') && (RESTRICTED.includes(status) || RESTRICTED.includes(item.status))

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    changeStatus.mutate(
      { status, reason },
      {
        onSuccess: (request) => {
          onDone?.(request)
          onClose()
        },
      },
    )
  }

  return (
    <Modal title={tr('Change status')} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm text-neutral-600">
          {tr('Currently')} <strong>{tr(STATUS_LABELS[item.status])}</strong>
          {tr('.')}
        </p>
        <SelectField
          label={tr('New status')}
          value={status}
          onChange={(e) => setStatus(e.target.value as ItemStatus)}
        >
          {options.map((option) => (
            <option key={option} value={option}>
              {tr(STATUS_LABELS[option])}
            </option>
          ))}
        </SelectField>
        <TextAreaField
          label={tr('Reason *')}
          required
          minLength={3}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          hint={tr("Recorded in the item's status history.")}
        />
        {needsApproval && (
          <Note tone="info">
            {tr(
              "This needs an administrator's approval. The status will not change until they approve.",
            )}
          </Note>
        )}
        {status === 'disposed' && (
          <Note tone="warn">
            {tr(
              "Disposal is permanent. Once disposed, the item's record becomes read-only and cannot be changed again.",
            )}
          </Note>
        )}
        <ErrorNote>{changeStatus.isError && errorMessage(changeStatus.error, undefined, language)}</ErrorNote>
        <Actions
          onClose={onClose}
          label={needsApproval ? tr('Send for approval') : tr('Change status')}
          pending={changeStatus.isPending}
          danger={status === 'disposed' && !needsApproval}
        />
      </form>
    </Modal>
  )
}

// --- transfer -------------------------------------------------------------------

export function TransferDialog({ item, onClose, onDone }: DialogProps & { item: ItemDetail }) {
  const { tr, language } = useTr()
  const transfer = useTransferItem(item.id)
  const { data: departments } = useDepartments()
  const [departmentId, setDepartmentId] = useState(String(item.department.id))
  const [locationId, setLocationId] = useState('')
  const [reason, setReason] = useState('')
  const { data: locations } = useLocations(departmentId ? Number(departmentId) : null)

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    transfer.mutate(
      {
        to_department_id: Number(departmentId),
        to_location_id: locationId ? Number(locationId) : null,
        reason,
      },
      {
        onSuccess: (request) => {
          onDone?.(request)
          onClose()
        },
      },
    )
  }

  return (
    <Modal title={tr('Transfer item')} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm text-neutral-600">
          {tr('Currently at')} <strong>{item.department.name}</strong>
          {item.location && `, ${locationLabel(item.location)}`}
          {tr('.')}
        </p>
        <SelectField
          label={tr('To department')}
          value={departmentId}
          onChange={(e) => {
            setDepartmentId(e.target.value)
            setLocationId('')
          }}
        >
          {departments?.map((department) => (
            <option key={department.id} value={department.id}>
              {department.name}
            </option>
          ))}
        </SelectField>
        <SelectField
          label={tr('To location')}
          value={locationId}
          onChange={(e) => setLocationId(e.target.value)}
        >
          <option value="">{tr('Not specified')}</option>
          {locations?.map((location) => (
            <option key={location.id} value={location.id}>
              {locationLabel(location)}
            </option>
          ))}
        </SelectField>
        <TextAreaField
          label={tr('Reason *')}
          required
          minLength={3}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        <ErrorNote>{transfer.isError && errorMessage(transfer.error, undefined, language)}</ErrorNote>
        <Actions onClose={onClose} label={tr('Transfer')} pending={transfer.isPending} />
      </form>
    </Modal>
  )
}

// --- repairs --------------------------------------------------------------------

function RepairDetails({
  action,
  setAction,
  technician,
  setTechnician,
  cost,
  setCost,
  downtime,
  setDowntime,
  downtimeHint,
}: {
  action: string
  setAction: (value: string) => void
  technician: string
  setTechnician: (value: string) => void
  cost: string
  setCost: (value: string) => void
  downtime: string
  setDowntime: (value: string) => void
  downtimeHint?: string
}) {
  const { tr } = useTr()
  return (
    <>
      <TextAreaField
        label={tr('Action taken')}
        value={action}
        onChange={(e) => setAction(e.target.value)}
      />
      <TextField
        label={tr('Technician')}
        hint={tr('Who did the work: a person or a company.')}
        value={technician}
        onChange={(e) => setTechnician(e.target.value)}
      />
      <div className="grid grid-cols-2 gap-4">
        <TextField
          label={tr('Cost (PKR)')}
          type="number"
          min="0"
          step="0.01"
          inputMode="decimal"
          value={cost}
          onChange={(e) => setCost(e.target.value)}
        />
        <TextField
          label={tr('Downtime (days)')}
          type="number"
          min="0"
          step="1"
          inputMode="numeric"
          value={downtime}
          onChange={(e) => setDowntime(e.target.value)}
          hint={downtimeHint}
        />
      </div>
    </>
  )
}

// The vendor responsible and when it was called and came: the downtime
// report's turnaround (PATCH /repairs/{id} keeps them up to date).
export interface VendorState {
  vendor: string
  called: string
  attended: string
}

export const vendorState = (repair?: Repair): VendorState => ({
  vendor: repair?.vendor ?? '',
  called: repair?.vendor_called_on ?? '',
  attended: repair?.vendor_attended_on ?? '',
})

export const vendorInput = (state: VendorState) => ({
  vendor: state.vendor.trim() || null,
  vendor_called_on: state.called || null,
  vendor_attended_on: state.attended || null,
})

function VendorFields({
  state,
  setState,
  attended = true,
}: {
  state: VendorState
  setState: (state: VendorState) => void
  attended?: boolean
}) {
  const { tr } = useTr()
  return (
    <fieldset className="space-y-3 rounded-lg border border-neutral-200 p-3">
      <legend className="px-1 text-sm font-medium text-neutral-800">{tr('Vendor')}</legend>
      <TextField
        label={tr('Vendor company')}
        maxLength={200}
        placeholder={tr('e.g. Siemens Healthineers')}
        value={state.vendor}
        onChange={(e) => setState({ ...state, vendor: e.target.value })}
      />
      <div className="grid grid-cols-2 gap-4">
        <TextField
          label={tr('Called on')}
          type="date"
          max={today()}
          value={state.called}
          onChange={(e) => setState({ ...state, called: e.target.value })}
        />
        {attended && (
          <TextField
            label={tr('Came on')}
            type="date"
            min={state.called || undefined}
            max={today()}
            value={state.attended}
            onChange={(e) => setState({ ...state, attended: e.target.value })}
          />
        )}
      </div>
    </fieldset>
  )
}

/** Record the vendor's visit (or correct its details) on an open or closed repair. */
export function VendorDialog({ repair, onClose }: DialogProps & { repair: Repair }) {
  const { tr, language } = useTr()
  const update = useUpdateRepairVendor()
  const [state, setState] = useState(vendorState(repair))

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    update.mutate({ id: repair.id, ...vendorInput(state) }, { onSuccess: onClose })
  }

  return (
    <Modal title={tr('Vendor details')} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm text-neutral-600">{repair.issue}</p>
        <VendorFields state={state} setState={setState} />
        <ErrorNote>{update.isError && errorMessage(update.error, undefined, language)}</ErrorNote>
        <Actions onClose={onClose} label={tr('Save')} pending={update.isPending} />
      </form>
    </Modal>
  )
}

export function RepairDialog({ item, onClose }: DialogProps & { item: ItemDetail }) {
  const { tr, language } = useTr()
  const logRepair = useLogRepair(item.id)
  const [date, setDate] = useState(today)
  const [issue, setIssue] = useState('')
  const [action, setAction] = useState('')
  const [technician, setTechnician] = useState('')
  const [cost, setCost] = useState('')
  const [downtime, setDowntime] = useState('')
  const [completed, setCompleted] = useState(false)
  const [vendor, setVendor] = useState(vendorState())
  const canMove = item.status === 'in_use' || item.status === 'in_store'
  const [moveToRepair, setMoveToRepair] = useState(canMove)

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    logRepair.mutate(
      {
        repair_date: date,
        issue,
        action_taken: action,
        technician,
        cost: cost || null,
        downtime_days: downtime === '' ? null : Number(downtime),
        set_under_repair: canMove && moveToRepair && !completed,
        completed,
        ...vendorInput(vendor),
      },
      { onSuccess: onClose },
    )
  }

  return (
    <Modal title={tr('Log repair')} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <TextField
          label={tr('Date *')}
          type="date"
          required
          max={today()}
          value={date}
          onChange={(e) => setDate(e.target.value)}
        />
        <TextAreaField
          label={tr('Issue *')}
          required
          minLength={3}
          placeholder={tr('What is wrong with the item?')}
          value={issue}
          onChange={(e) => setIssue(e.target.value)}
        />
        <label className="flex min-h-11 items-center gap-3 text-sm text-neutral-700">
          <input
            type="checkbox"
            className="size-5 accent-secondary-600"
            checked={completed}
            onChange={(e) => setCompleted(e.target.checked)}
          />
          {tr('The repair is already finished')}
        </label>
        {canMove && !completed && (
          <label className="flex min-h-11 items-center gap-3 text-sm text-neutral-700">
            <input
              type="checkbox"
              className="size-5 accent-secondary-600"
              checked={moveToRepair}
              onChange={(e) => setMoveToRepair(e.target.checked)}
            />
            <span>
              {tr('Mark the item as')} <strong>{tr('Under repair')}</strong>
              <span className="block text-xs text-neutral-500">
                {tr('It returns to {status} when the repair is closed.', {
                  status: tr(STATUS_LABELS[item.status]),
                })}
              </span>
            </span>
          </label>
        )}
        <RepairDetails
          action={action}
          setAction={setAction}
          technician={technician}
          setTechnician={setTechnician}
          cost={cost}
          setCost={setCost}
          downtime={downtime}
          setDowntime={setDowntime}
          downtimeHint={completed ? undefined : tr('Can be filled in when closing.')}
        />
        <VendorFields state={vendor} setState={setVendor} />
        <ErrorNote>{logRepair.isError && errorMessage(logRepair.error, undefined, language)}</ErrorNote>
        <Actions onClose={onClose} label={tr('Log repair')} pending={logRepair.isPending} />
      </form>
    </Modal>
  )
}

export function CloseRepairDialog({ repair, onClose }: DialogProps & { repair: Repair }) {
  const { tr, language } = useTr()
  const closeRepair = useCloseRepair()
  const [action, setAction] = useState(repair.action_taken ?? '')
  const [technician, setTechnician] = useState(repair.technician ?? '')
  const [cost, setCost] = useState(repair.cost ?? '')
  const [downtime, setDowntime] = useState(
    repair.downtime_days === null ? '' : String(repair.downtime_days),
  )
  const [vendor, setVendor] = useState(vendorState(repair))

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    closeRepair.mutate(
      {
        id: repair.id,
        action_taken: action,
        technician,
        cost: cost || null,
        downtime_days: downtime === '' ? null : Number(downtime),
        // Closing replaces only what is given: an empty vendor field keeps what was there.
        ...Object.fromEntries(
          Object.entries(vendorInput(vendor)).filter(([, value]) => value !== null),
        ),
      },
      { onSuccess: onClose },
    )
  }

  return (
    <Modal title={tr('Close repair')} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm text-neutral-600">{repair.issue}</p>
        <RepairDetails
          action={action}
          setAction={setAction}
          technician={technician}
          setTechnician={setTechnician}
          cost={cost}
          setCost={setCost}
          downtime={downtime}
          setDowntime={setDowntime}
          downtimeHint={tr('Leave empty to count the days since the repair date.')}
        />
        <VendorFields state={vendor} setState={setVendor} />
        <Note tone="info">
          {tr('If this repair put the item under repair, it goes back to its earlier status.')}
        </Note>
        <ErrorNote>{closeRepair.isError && errorMessage(closeRepair.error, undefined, language)}</ErrorNote>
        <Actions onClose={onClose} label={tr('Close repair')} pending={closeRepair.isPending} />
      </form>
    </Modal>
  )
}

// --- approve / reject ---------------------------------------------------------------

export function DecisionDialog({
  request,
  decision,
  onClose,
}: {
  request: ChangeRequest
  decision: 'approve' | 'reject'
  onClose: () => void
}) {
  const { tr, language } = useTr()
  const decide = useDecideRequest()
  const [remarks, setRemarks] = useState('')
  const approving = decision === 'approve'
  const disposing = approving && request.target_status === 'disposed'

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    decide.mutate({ id: request.id, decision, remarks }, { onSuccess: onClose })
  }

  return (
    <Modal title={approving ? tr('Approve request') : tr('Reject request')} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <div className="rounded-lg bg-neutral-50 p-3 text-sm">
          <div className="font-medium text-neutral-900">{requestTitle(request, tr)}</div>
          <div className="text-neutral-600">
            {request.item.name} ·{' '}
            <span className="font-mono" dir="ltr">
              {request.item.asset_id}
            </span>
          </div>
          <div className="text-neutral-600">{requestFrom(request, tr)}</div>
          <div className="mt-2 text-neutral-700">“{request.reason}”</div>
          <div className="text-xs text-neutral-500">— {request.requested_by.full_name}</div>
        </div>
        <TextAreaField
          label={approving ? tr('Remarks (optional)') : tr('Reason for rejecting *')}
          required={!approving}
          value={remarks}
          onChange={(e) => setRemarks(e.target.value)}
        />
        {disposing && (
          <Note tone="warn">
            {tr('Approving disposes the item permanently. Its record becomes read-only.')}
          </Note>
        )}
        <ErrorNote>{decide.isError && errorMessage(decide.error, undefined, language)}</ErrorNote>
        <Actions
          onClose={onClose}
          label={approving ? tr('Approve') : tr('Reject')}
          pending={decide.isPending}
          danger={!approving || disposing}
        />
      </form>
    </Modal>
  )
}
