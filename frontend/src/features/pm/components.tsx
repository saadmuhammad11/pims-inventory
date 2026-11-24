import { type FormEvent, useState } from 'react'

import { Button, ErrorNote, Modal, TextAreaField, TextField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { formatDate, formatMoney } from '@/features/items/format'
import type { ItemDetail } from '@/features/items/types'
import { Actions } from '@/features/lifecycle/dialogs'
import {
  type ItemPmTask,
  PM_STATUS_LABELS,
  PM_STATUS_STYLE,
  type PmTask,
  useCreatePmTask,
  useDeletePmRecord,
  useItemPm,
  useItemPmRecords,
  usePmTasks,
  useRecordPm,
  useSetItemPm,
  useUpdatePmTask,
} from '@/features/pm/api'
import { Check } from '@/features/reference/FieldForm'
import type { Category } from '@/features/reference/api'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

const today = () => new Date().toLocaleDateString('en-CA')

export function PmStatusPill({ status }: { status: keyof typeof PM_STATUS_LABELS }) {
  const { tr } = useTr()
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${PM_STATUS_STYLE[status]}`}>
      {tr(PM_STATUS_LABELS[status])}
    </span>
  )
}

export function everyMonths(months: number, tr: ReturnType<typeof useTr>['tr']): string {
  if (months === 12) return tr('Every year')
  if (months % 12 === 0) return tr('Every {count} years', { count: months / 12 })
  return months === 1 ? tr('Every month') : tr('Every {count} months', { count: months })
}

// --- the item page ---------------------------------------------------------------

/** The item's planned maintenance: each task, when it is next due, and "Done". */
export function ItemPmSection({ item }: { item: ItemDetail }) {
  const { tr, locale } = useTr()
  const { can } = useAuth()
  const schedule = useItemPm(item.id)
  const [recording, setRecording] = useState<ItemPmTask | null>(null)
  const [changing, setChanging] = useState<ItemPmTask | null>(null)
  const writable = item.status !== 'disposed' && !item.deleted_at
  const tasks = schedule.data ?? []
  if (schedule.isPending || tasks.length === 0) return null

  return (
    <>
      <ul className="divide-y divide-neutral-100">
        {tasks.map((task) => (
          <li key={task.task_id} className="py-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm font-medium text-neutral-900">{task.name}</span>
              {task.status ? (
                <PmStatusPill status={task.status} />
              ) : (
                <span className="text-xs text-neutral-500">{tr('Switched off for this item')}</span>
              )}
            </div>
            <div className="mt-0.5 text-xs text-neutral-600">
              {everyMonths(task.interval_months, tr)}
              {task.interval_overridden && ` (${tr('this item')})`}
              {task.next_due_on &&
                ` · ${tr('next {date}', { date: formatDate(task.next_due_on, locale) })}`}
              {' · '}
              {task.last_done_on
                ? tr('last done {date}', { date: formatDate(task.last_done_on, locale) })
                : tr('never recorded')}
            </div>
            <div className="mt-1 flex flex-wrap gap-2">
              {writable && task.is_active && can('repairs:log') && (
                <Button variant="secondary" onClick={() => setRecording(task)}>
                  {tr('Record done')}
                </Button>
              )}
              {writable && can('items:edit_any') && (
                <Button variant="secondary" onClick={() => setChanging(task)}>
                  {tr('Change for this item')}
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
      {recording && (
        <RecordPmDialog item={item} task={recording} onClose={() => setRecording(null)} />
      )}
      {changing && (
        <ItemPmSettingDialog item={item} task={changing} onClose={() => setChanging(null)} />
      )}
    </>
  )
}

function RecordPmDialog({
  item,
  task,
  onClose,
}: {
  item: ItemDetail
  task: ItemPmTask
  onClose: () => void
}) {
  const { tr, language } = useTr()
  const record = useRecordPm(item.id)
  const [doneOn, setDoneOn] = useState(today)
  const [notes, setNotes] = useState('')
  const [vendor, setVendor] = useState('')
  const [cost, setCost] = useState('')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    record.mutate(
      {
        taskId: task.task_id,
        done_on: doneOn,
        notes: notes.trim() || null,
        vendor: vendor.trim() || null,
        cost: cost || null,
      },
      { onSuccess: onClose },
    )
  }

  return (
    <Modal title={tr('Record: {task}', { task: task.name })} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <TextField
          label={tr('Done on *')}
          type="date"
          required
          min={task.last_done_on ?? undefined}
          max={today()}
          value={doneOn}
          onChange={(e) => setDoneOn(e.target.value)}
        />
        <TextAreaField
          label={tr('What was done')}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
        />
        <div className="grid grid-cols-2 gap-4">
          <TextField
            label={tr('Vendor company')}
            maxLength={200}
            value={vendor}
            onChange={(e) => setVendor(e.target.value)}
          />
          <TextField
            label={tr('Cost (PKR)')}
            type="number"
            min="0"
            step="0.01"
            inputMode="decimal"
            value={cost}
            onChange={(e) => setCost(e.target.value)}
          />
        </div>
        <ErrorNote>{record.isError && errorMessage(record.error, undefined, language)}</ErrorNote>
        <Actions onClose={onClose} label={tr('Save')} pending={record.isPending} />
      </form>
    </Modal>
  )
}

function ItemPmSettingDialog({
  item,
  task,
  onClose,
}: {
  item: ItemDetail
  task: ItemPmTask
  onClose: () => void
}) {
  const { tr, language } = useTr()
  const set = useSetItemPm(item.id)
  const [own, setOwn] = useState(task.interval_overridden ? String(task.interval_months) : '')
  const [active, setActive] = useState(task.is_active)

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    set.mutate(
      { taskId: task.task_id, interval_months: own ? Number(own) : null, is_active: active },
      { onSuccess: onClose },
    )
  }

  return (
    <Modal title={tr('{task}: this item only', { task: task.name })} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <Check
          label={tr('This item is due this task')}
          hint={tr('Untick for an item that does not need it.')}
          checked={active}
          onChange={setActive}
        />
        <TextField
          label={tr('Every … months, for this item')}
          type="number"
          inputMode="numeric"
          min={1}
          max={120}
          disabled={!active}
          value={own}
          onChange={(e) => setOwn(e.target.value)}
          hint={tr('Empty: as the category.')}
        />
        <ErrorNote>{set.isError && errorMessage(set.error, undefined, language)}</ErrorNote>
        <Actions onClose={onClose} label={tr('Save')} pending={set.isPending} />
      </form>
    </Modal>
  )
}

/** The item's history tab: maintenance done, newest first. */
export function PmRecordsTimeline({ item }: { item: ItemDetail }) {
  const { tr, locale } = useTr()
  const { can } = useAuth()
  const records = useItemPmRecords(item.id)
  const remove = useDeletePmRecord()
  if (records.isPending) return <p className="p-4 text-sm text-neutral-500">{tr('Loading…')}</p>
  if (!records.data?.length)
    return <p className="p-4 text-sm text-neutral-500">{tr('No planned maintenance recorded yet.')}</p>
  return (
    <ol className="divide-y divide-neutral-100">
      {records.data.map((record) => (
        <li key={record.id} className="p-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-neutral-900">{record.task_name}</span>
            <span className="text-neutral-600">{formatDate(record.done_on, locale)}</span>
            <span
              className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                record.on_time ? 'bg-success-50 text-success-700' : 'bg-warning-100 text-warning-900'
              }`}
            >
              {record.on_time ? tr('On time') : tr('Late')}
            </span>
          </div>
          <div className="mt-0.5 text-xs text-neutral-600">
            {tr('Was due {date}', { date: formatDate(record.due_on, locale) })}
            {record.vendor && ` · ${record.vendor}`}
            {record.cost !== null && ` · ${formatMoney(record.cost)}`}
            {` · ${tr('by {name}', { name: record.done_by.full_name })}`}
          </div>
          {record.notes && <p className="mt-1 text-neutral-700">{record.notes}</p>}
          {can('items:delete') && (
            <button
              type="button"
              className="mt-1 text-xs font-medium text-danger-700 hover:underline"
              disabled={remove.isPending}
              onClick={() => remove.mutate(record.id)}
            >
              {tr('Remove (entered by mistake)')}
            </button>
          )}
        </li>
      ))}
    </ol>
  )
}

// --- a category's tasks (administrators) ---------------------------------------

export function PmTasksDialog({ category, onClose }: { category: Category; onClose: () => void }) {
  const { tr, language } = useTr()
  const tasks = usePmTasks(category.id)
  const create = useCreatePmTask(category.id)
  const update = useUpdatePmTask()
  const [name, setName] = useState('')
  const [months, setMonths] = useState('6')
  const [description, setDescription] = useState('')
  const [editing, setEditing] = useState<PmTask | null>(null)

  function onAdd(event: FormEvent) {
    event.preventDefault()
    create.mutate(
      { name, interval_months: Number(months), description: description.trim() || null },
      {
        onSuccess: () => {
          setName('')
          setDescription('')
        },
      },
    )
  }

  return (
    <Modal title={tr('Maintenance schedule: {category}', { category: category.name })} onClose={onClose}>
      <div className="space-y-4">
        <p className="text-sm text-neutral-600">
          {tr(
            'Every item of this category in service is due each task, counted from when it was last done (never done: from its purchase date).',
          )}
        </p>
        {tasks.data?.length ? (
          <ul className="divide-y divide-neutral-100 rounded-lg border border-neutral-200">
            {tasks.data.map((task) =>
              editing?.id === task.id ? (
                <li key={task.id} className="space-y-2 p-3">
                  <TextField
                    label={tr('Name *')}
                    value={editing.name}
                    onChange={(e) => setEditing({ ...editing, name: e.target.value })}
                  />
                  <TextField
                    label={tr('Every … months *')}
                    type="number"
                    min={1}
                    max={120}
                    value={String(editing.interval_months)}
                    onChange={(e) =>
                      setEditing({ ...editing, interval_months: Number(e.target.value) })
                    }
                  />
                  <div className="flex gap-2">
                    <Button
                      onClick={() =>
                        update.mutate(
                          {
                            id: task.id,
                            name: editing.name,
                            interval_months: editing.interval_months,
                          },
                          { onSuccess: () => setEditing(null) },
                        )
                      }
                    >
                      {tr('Save')}
                    </Button>
                    <Button variant="secondary" onClick={() => setEditing(null)}>
                      {tr('Cancel')}
                    </Button>
                  </div>
                </li>
              ) : (
                <li key={task.id} className="flex flex-wrap items-center justify-between gap-2 p-3">
                  <div className={task.is_active ? '' : 'opacity-60'}>
                    <div className="text-sm font-medium text-neutral-900">{task.name}</div>
                    <div className="text-xs text-neutral-600">
                      {everyMonths(task.interval_months, tr)}
                      {!task.is_active && ` · ${tr('switched off')}`}
                    </div>
                  </div>
                  <div className="flex gap-3 text-sm">
                    <button
                      type="button"
                      className="font-medium text-primary-600 hover:underline"
                      onClick={() => setEditing(task)}
                    >
                      {tr('Edit')}
                    </button>
                    <button
                      type="button"
                      className="font-medium text-primary-600 hover:underline"
                      onClick={() => update.mutate({ id: task.id, is_active: !task.is_active })}
                    >
                      {task.is_active ? tr('Switch off') : tr('Switch on')}
                    </button>
                  </div>
                </li>
              ),
            )}
          </ul>
        ) : (
          <p className="text-sm text-neutral-500">{tr('No maintenance tasks yet.')}</p>
        )}
        <form onSubmit={onAdd} className="space-y-3 rounded-lg border border-neutral-200 p-3">
          <div className="text-sm font-medium text-neutral-800">{tr('Add a task')}</div>
          <div className="grid gap-3 sm:grid-cols-2">
            <TextField
              label={tr('Name *')}
              required
              minLength={2}
              maxLength={120}
              placeholder={tr('e.g. Preventive service')}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
            <TextField
              label={tr('Every … months *')}
              type="number"
              required
              min={1}
              max={120}
              value={months}
              onChange={(e) => setMonths(e.target.value)}
            />
          </div>
          <TextAreaField
            label={tr('What it involves')}
            maxLength={2000}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <ErrorNote>
            {(create.isError && errorMessage(create.error, undefined, language)) ||
              (update.isError && errorMessage(update.error, undefined, language))}
          </ErrorNote>
          <Button type="submit" disabled={create.isPending}>
            {tr('Add task')}
          </Button>
        </form>
      </div>
    </Modal>
  )
}
