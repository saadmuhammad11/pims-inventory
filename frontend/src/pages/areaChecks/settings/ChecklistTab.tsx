import { type FormEvent, useState } from 'react'

import { Button, ErrorNote, Modal, SelectField, TextAreaField, TextField } from '@/components/ui'
import {
  type AreaType,
  type ChecklistItem,
  DOMAINS,
  type Domain,
  SEVERITIES,
  type Severity,
  domainLabel,
  useAreaTypes,
  useChecklist,
  useCreateChecklistItem,
  useUpdateChecklistItem,
} from '@/features/areaChecks/api'
import { SeverityBadge } from '@/features/areaChecks/SeverityBadge'
import {
  ActiveBadge,
  ConfirmDialog,
  EmptyState,
  FormActions,
  LINK,
} from '@/features/reference/adminUi'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

type Dialog = { kind: 'create' } | { kind: 'edit' | 'toggle'; item: ChecklistItem }

function AreaTypePicker({
  areaTypes,
  value,
  onChange,
}: {
  areaTypes: AreaType[]
  value: string[]
  onChange: (next: string[]) => void
}) {
  const { tr } = useTr()
  const all = value.length === areaTypes.length
  return (
    <fieldset>
      <legend className="mb-1 flex w-full items-center justify-between text-sm font-medium text-neutral-700">
        {tr('Checked in these areas *')}
        <button
          type="button"
          className={LINK}
          onClick={() => onChange(all ? [] : areaTypes.map((a) => a.value))}
        >
          {all ? tr('Clear all') : tr('Select all')}
        </button>
      </legend>
      <div className="grid grid-cols-1 gap-x-4 gap-y-1 sm:grid-cols-2">
        {areaTypes.map((area) => (
          <label key={area.value} className="flex items-center gap-2 py-1 text-sm text-neutral-800">
            <input
              type="checkbox"
              className="size-4 accent-secondary-600"
              checked={value.includes(area.value)}
              onChange={(e) =>
                onChange(
                  e.target.checked ? [...value, area.value] : value.filter((v) => v !== area.value),
                )
              }
            />
            {tr(area.label)}
          </label>
        ))}
      </div>
    </fieldset>
  )
}

function ItemForm({
  item,
  areaTypes,
  onClose,
}: {
  item?: ChecklistItem
  areaTypes: AreaType[]
  onClose: () => void
}) {
  const { tr } = useTr()
  const create = useCreateChecklistItem()
  const update = useUpdateChecklistItem()
  const mutation = item ? update : create
  const [domain, setDomain] = useState<Domain>(item?.domain ?? 'ipc')
  const [title, setTitle] = useState(item?.title ?? '')
  const [cues, setCues] = useState(item?.visual_cues ?? '')
  const [severity, setSeverity] = useState<Severity>(item?.default_severity ?? 'medium')
  const [source, setSource] = useState(item?.source_reference ?? '')
  const [areas, setAreas] = useState<string[]>(item?.area_types ?? [])

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const body = {
      title,
      visual_cues: cues,
      default_severity: severity,
      source_reference: source.trim() || null,
      area_types: areas,
    }
    if (item) update.mutate({ id: item.id, ...body }, { onSuccess: onClose })
    else create.mutate({ domain, ...body }, { onSuccess: onClose })
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      {item ? (
        <p className="text-sm text-neutral-600">
          <span dir="ltr" className="font-mono font-medium text-neutral-900">
            {item.code}
          </span>{' '}
          · {tr(domainLabel(item.domain))}. {tr('The code and group cannot be changed.')}
        </p>
      ) : (
        <SelectField
          label={tr('Group *')}
          value={domain}
          onChange={(e) => setDomain(e.target.value as Domain)}
          hint={tr('The code is given automatically (for example IPC-18).')}
        >
          {DOMAINS.map((d) => (
            <option key={d.value} value={d.value}>
              {tr(d.label)}
            </option>
          ))}
        </SelectField>
      )}
      <TextField
        label={tr('What is wrong *')}
        required
        minLength={3}
        maxLength={120}
        placeholder={tr('e.g. Overflowing waste bin')}
        value={title}
        onChange={(e) => setTitle(e.target.value)}
      />
      <TextAreaField
        label={tr('What the model should look for *')}
        required
        minLength={10}
        maxLength={600}
        rows={4}
        hint={tr(
          'Describe what it looks like in a photo. Only add things that can be seen - nothing that needs a document or a measurement.',
        )}
        value={cues}
        onChange={(e) => setCues(e.target.value)}
      />
      <SelectField
        label={tr('Severity *')}
        value={severity}
        onChange={(e) => setSeverity(e.target.value as Severity)}
        hint={tr('Critical items are sent to every administrator the moment they are flagged.')}
      >
        {SEVERITIES.map((s) => (
          <option key={s.value} value={s.value}>
            {tr(s.label)}
          </option>
        ))}
      </SelectField>
      <AreaTypePicker areaTypes={areaTypes} value={areas} onChange={setAreas} />
      <TextField
        label={tr('Source standard')}
        maxLength={500}
        placeholder={tr('e.g. WHO Hospital Safety Index, Module 3')}
        value={source}
        onChange={(e) => setSource(e.target.value)}
      />
      <ErrorNote>{mutation.isError && errorMessage(mutation.error)}</ErrorNote>
      <FormActions
        onCancel={onClose}
        submitLabel={item ? tr('Save changes') : tr('Add item|checklist')}
        pending={mutation.isPending}
        disabled={areas.length === 0}
      />
    </form>
  )
}

function ToggleItem({ item, onClose }: { item: ChecklistItem; onClose: () => void }) {
  const { tr } = useTr()
  const update = useUpdateChecklistItem()
  const deactivating = item.is_active
  return (
    <ConfirmDialog
      title={deactivating ? tr('Stop checking this item') : tr('Check this item again')}
      submitLabel={deactivating ? tr('Stop checking') : tr('Reactivate')}
      danger={deactivating}
      mutation={update}
      onClose={onClose}
      onConfirm={() =>
        update.mutate({ id: item.id, is_active: !item.is_active }, { onSuccess: onClose })
      }
    >
      {deactivating ? (
        <p>
          <strong>
            <span dir="ltr">{item.code}</span> {item.title}
          </strong>
          :{' '}
          {tr(
            'This will no longer be looked for in new photos. What was already flagged and any issues stay as they are. You can reactivate it at any time.',
          )}
        </p>
      ) : (
        <p>
          <strong>
            <span dir="ltr">{item.code}</span> {item.title}
          </strong>
          : {tr('This will be looked for in new photos again.')}
        </p>
      )}
    </ConfirmDialog>
  )
}

export function ChecklistTab() {
  const { tr } = useTr()
  const { data: items, isPending, isError, error } = useChecklist(true)
  const { data: areaTypes = [] } = useAreaTypes()
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const [area, setArea] = useState('')
  const close = () => setDialog(null)
  const labels = new Map(areaTypes.map((a) => [a.value, tr(a.label)]))
  const shown = items?.filter((item) => !area || item.area_types.includes(area))

  return (
    <>
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="sm:w-64">
          <SelectField
            label={tr('Show items for')}
            value={area}
            onChange={(e) => setArea(e.target.value)}
          >
            <option value="">{tr('Every kind of area')}</option>
            {areaTypes.map((a) => (
              <option key={a.value} value={a.value}>
                {tr(a.label)}
              </option>
            ))}
          </SelectField>
        </div>
        <Button className="w-full sm:w-auto" onClick={() => setDialog({ kind: 'create' })}>
          {tr('Add checklist item')}
        </Button>
      </div>

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {shown?.length === 0 && <EmptyState>{tr('No checklist items for this kind of area.')}</EmptyState>}

      {DOMAINS.map((domain) => {
        const rows = shown?.filter((item) => item.domain === domain.value) ?? []
        if (rows.length === 0) return null
        return (
          <section key={domain.value} className="mb-8">
            <h2 className="mb-2 text-sm font-semibold tracking-wide text-neutral-500 uppercase">
              {tr(domain.label)} ·{' '}
              {tr('{count} active', { count: rows.filter((r) => r.is_active).length })}
            </h2>
            <ul className="divide-y divide-neutral-200 rounded-xl border border-neutral-200 bg-white">
              {rows.map((item) => (
                <li key={item.id} className={`p-4 ${item.is_active ? '' : 'bg-neutral-50'}`}>
                  <div className="flex flex-wrap items-center gap-2">
                    <span dir="ltr" className="font-mono text-xs font-medium text-neutral-500">
                      {item.code}
                    </span>
                    <span
                      className={`font-medium ${item.is_active ? 'text-neutral-900' : 'text-neutral-500'}`}
                    >
                      {item.title}
                    </span>
                    <SeverityBadge severity={item.default_severity} />
                    {!item.is_active && <ActiveBadge active={false} off={tr('Not checked')} />}
                  </div>
                  <p className="mt-1 text-sm text-neutral-600">{item.visual_cues}</p>
                  <p className="mt-2 text-xs text-neutral-500">
                    {item.area_types.length === areaTypes.length
                      ? tr('Every kind of area')
                      : item.area_types.map((a) => labels.get(a) ?? a).join(' · ')}
                  </p>
                  {item.source_reference && (
                    <p className="mt-1 text-xs text-neutral-500">
                      {tr('Source:')} {item.source_reference}
                    </p>
                  )}
                  <div className="mt-2 flex gap-4">
                    <button
                      type="button"
                      className={LINK}
                      onClick={() => setDialog({ kind: 'edit', item })}
                    >
                      {tr('Edit')}
                    </button>
                    <button
                      type="button"
                      className={LINK}
                      onClick={() => setDialog({ kind: 'toggle', item })}
                    >
                      {item.is_active ? tr('Stop checking') : tr('Reactivate')}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        )
      })}

      {dialog?.kind === 'create' && (
        <Modal title={tr('Add checklist item')} onClose={close}>
          <ItemForm areaTypes={areaTypes} onClose={close} />
        </Modal>
      )}
      {dialog?.kind === 'edit' && (
        <Modal title={tr('Edit checklist item')} onClose={close}>
          <ItemForm item={dialog.item} areaTypes={areaTypes} onClose={close} />
        </Modal>
      )}
      {dialog?.kind === 'toggle' && <ToggleItem item={dialog.item} onClose={close} />}
    </>
  )
}
