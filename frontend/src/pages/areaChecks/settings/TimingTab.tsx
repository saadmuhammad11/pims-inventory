import { type FormEvent, useState } from 'react'

import { Button, ErrorNote, Modal, TextField } from '@/components/ui'
import {
  type AreaCheckSettings,
  SEVERITIES,
  type Shift,
  shiftTime,
  useAreaCheckSettings,
  useCreateShift,
  useShifts,
  useUpdateAreaCheckSettings,
  useUpdateShift,
} from '@/features/areaChecks/api'
import { ActiveBadge, FormActions, LINK } from '@/features/reference/adminUi'
import { errorMessage } from '@/lib/api/client'

function ShiftForm({ shift, onClose }: { shift?: Shift; onClose: () => void }) {
  const create = useCreateShift()
  const update = useUpdateShift()
  const mutation = shift ? update : create
  const [name, setName] = useState(shift?.name ?? '')
  const [time, setTime] = useState(shift ? shiftTime(shift) : '')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const body = { name, start_time: time }
    if (shift) update.mutate({ id: shift.id, ...body }, { onSuccess: onClose })
    else create.mutate(body, { onSuccess: onClose })
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <TextField
        label="Name *"
        required
        maxLength={120}
        placeholder="e.g. Morning"
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <TextField
        label="Starts at *"
        type="time"
        required
        hint="Everyone on this shift is notified at this time."
        value={time}
        onChange={(e) => setTime(e.target.value)}
      />
      <ErrorNote>{mutation.isError && errorMessage(mutation.error)}</ErrorNote>
      <FormActions
        onCancel={onClose}
        submitLabel={shift ? 'Save changes' : 'Add shift'}
        pending={mutation.isPending}
      />
    </form>
  )
}

function Shifts({ timezone }: { timezone: string }) {
  const { data: shifts, isError, error } = useShifts(true)
  const update = useUpdateShift()
  const [dialog, setDialog] = useState<{ shift?: Shift } | null>(null)

  return (
    <section className="rounded-xl border border-neutral-200 bg-white p-4">
      <div className="mb-3 flex items-center justify-between gap-3">
        <div>
          <h2 className="font-semibold text-neutral-900">Shift times</h2>
          <p className="text-sm text-neutral-600">
            A round of checks opens at each of these times ({timezone}).
          </p>
        </div>
        <Button variant="secondary" onClick={() => setDialog({})}>
          Add shift
        </Button>
      </div>
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      <ErrorNote>{update.isError && errorMessage(update.error)}</ErrorNote>
      <ul className="divide-y divide-neutral-200">
        {shifts?.map((shift) => (
          <li key={shift.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3">
            <span className="w-14 font-mono text-sm font-medium text-neutral-900">
              {shiftTime(shift)}
            </span>
            <span className="flex-1 text-sm text-neutral-800">{shift.name}</span>
            <ActiveBadge active={shift.is_active} off="Off" />
            <button type="button" className={LINK} onClick={() => setDialog({ shift })}>
              Edit
            </button>
            <button
              type="button"
              className={LINK}
              disabled={update.isPending}
              onClick={() => update.mutate({ id: shift.id, is_active: !shift.is_active })}
            >
              {shift.is_active ? 'Switch off' : 'Switch on'}
            </button>
          </li>
        ))}
      </ul>
      {dialog && (
        <Modal title={dialog.shift ? 'Edit shift' : 'Add shift'} onClose={() => setDialog(null)}>
          <ShiftForm shift={dialog.shift} onClose={() => setDialog(null)} />
        </Modal>
      )}
    </section>
  )
}

const numberProps = { type: 'number', inputMode: 'numeric', required: true } as const

function SettingsForm({ settings }: { settings: AreaCheckSettings }) {
  const update = useUpdateAreaCheckSettings()
  const [draft, setDraft] = useState(settings)
  const [saved, setSaved] = useState(false)
  const set = <K extends keyof AreaCheckSettings>(key: K, value: AreaCheckSettings[K]) => {
    setSaved(false)
    setDraft((current) => ({ ...current, [key]: value }))
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const { timezone: _timezone, ...body } = draft
    update.mutate(body, { onSuccess: () => setSaved(true) })
  }

  return (
    <form onSubmit={onSubmit} className="space-y-6">
      <section className="rounded-xl border border-neutral-200 bg-white p-4">
        <h2 className="mb-3 font-semibold text-neutral-900">Window and reminder</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField
            {...numberProps}
            label="Time allowed to submit (minutes)"
            min={15}
            max={480}
            hint="After this the check is recorded as missed."
            value={draft.window_minutes}
            onChange={(e) => set('window_minutes', Number(e.target.value))}
          />
          <TextField
            {...numberProps}
            label="Remind after (minutes)"
            min={5}
            max={Math.max(5, draft.window_minutes - 1)}
            hint="Sent only to people who have not submitted yet."
            value={draft.reminder_minutes}
            onChange={(e) => set('reminder_minutes', Number(e.target.value))}
          />
        </div>
      </section>

      <section className="rounded-xl border border-neutral-200 bg-white p-4">
        <h2 className="mb-3 font-semibold text-neutral-900">Analysis</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField
            {...numberProps}
            label="Low-confidence threshold (%)"
            min={0}
            max={100}
            hint="A flag the model is less sure of than this is still shown for review, marked “low confidence”."
            value={Math.round(draft.confidence_threshold * 100)}
            onChange={(e) => set('confidence_threshold', Number(e.target.value) / 100)}
          />
          <label className="flex items-start gap-3 text-sm text-neutral-800">
            <input
              type="checkbox"
              className="mt-1 size-4 accent-secondary-600"
              checked={draft.blur_text}
              onChange={(e) => set('blur_text', e.target.checked)}
            />
            <span>
              <span className="font-medium">Also blur readable text</span>
              <span className="block text-neutral-600">
                Screens, monitors and patient charts. Faces are always blurred. Blurring text can
                hide signs and labels the checklist needs, so leave this off unless it is needed.
              </span>
            </span>
          </label>
        </div>
      </section>

      <section className="rounded-xl border border-neutral-200 bg-white p-4">
        <h2 className="mb-1 font-semibold text-neutral-900">Days allowed to resolve an issue</h2>
        <p className="mb-3 text-sm text-neutral-600">Sets the due date when an issue is raised.</p>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          {SEVERITIES.map(({ value, label }) => (
            <TextField
              key={value}
              {...numberProps}
              label={label}
              min={0}
              max={365}
              value={draft.due_days[value]}
              onChange={(e) =>
                set('due_days', { ...draft.due_days, [value]: Number(e.target.value) })
              }
            />
          ))}
        </div>
      </section>

      <section className="rounded-xl border border-neutral-200 bg-white p-4">
        <h2 className="mb-1 font-semibold text-neutral-900">How long photos are kept</h2>
        <p className="mb-3 text-sm text-neutral-600">
          After this the photo file is deleted for good. The record of the check, what was flagged
          and what was decided are kept.
        </p>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField
            {...numberProps}
            label="Photos with no issues (days)"
            min={1}
            max={3650}
            value={draft.retention_clean_days}
            onChange={(e) => set('retention_clean_days', Number(e.target.value))}
          />
          <TextField
            {...numberProps}
            label="Photos of an issue, after it is closed (days)"
            min={1}
            max={3650}
            value={draft.retention_issue_days}
            onChange={(e) => set('retention_issue_days', Number(e.target.value))}
          />
        </div>
      </section>

      <ErrorNote>{update.isError && errorMessage(update.error)}</ErrorNote>
      <div className="flex items-center justify-end gap-3">
        {saved && (
          <span role="status" className="text-sm text-success-700">
            Saved
          </span>
        )}
        <Button type="submit" disabled={update.isPending}>
          {update.isPending ? 'Saving…' : 'Save settings'}
        </Button>
      </div>
    </form>
  )
}

export function TimingTab() {
  const { data: settings, isPending, isError, error } = useAreaCheckSettings()
  return (
    <div className="space-y-6">
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">Loading…</p>}
      {settings && (
        <>
          <Shifts timezone={settings.timezone} />
          <SettingsForm settings={settings} />
        </>
      )}
    </div>
  )
}
