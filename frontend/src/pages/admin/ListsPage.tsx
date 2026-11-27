import { type FormEvent, useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, SelectField, TextAreaField, TextField } from '@/components/ui'
import {
  LISTS,
  type ListKind,
  type ListValue,
  useAdminListValues,
  useCreateListValue,
  useUnlistedValues,
  useUpdateListValue,
} from '@/features/lists/api'
import {
  ActiveBadge,
  ConfirmDialog,
  EmptyState,
  FormActions,
  LINK,
  fill,
} from '@/features/reference/adminUi'
import { useAdminCategories } from '@/features/reference/api'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

type Dialog =
  | { kind: 'create'; value?: string }
  | { kind: 'edit' | 'toggle'; entry: ListValue }

function ValueForm({
  listKind,
  entry,
  initialValue,
  onClose,
}: {
  listKind: ListKind
  entry?: ListValue
  initialValue?: string
  onClose: () => void
}) {
  const create = useCreateListValue(listKind)
  const update = useUpdateListValue(listKind)
  const mutation = entry ? update : create
  const { data: categories } = useAdminCategories()
  const [value, setValue] = useState(entry?.value ?? initialValue ?? '')
  const [code, setCode] = useState(entry?.code ?? '')
  const [categoryId, setCategoryId] = useState(entry?.category_id?.toString() ?? '')
  const [aliases, setAliases] = useState(entry?.aliases ?? '')
  const [details, setDetails] = useState(entry?.details ?? '')
  const { tr } = useTr()

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const body = {
      value,
      code: code.trim() || null,
      category_id: listKind === 'item_name' && categoryId ? Number(categoryId) : null,
      aliases: aliases.trim() || null,
      details: details.trim() || null,
    }
    if (entry) update.mutate({ id: entry.id, ...body }, { onSuccess: onClose })
    else create.mutate(body, { onSuccess: onClose })
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <TextField
        label={tr('Value *')}
        required
        maxLength={200}
        hint={tr('Spelled exactly as it should appear on every record.')}
        value={value}
        onChange={(e) => setValue(e.target.value)}
      />
      <TextField
        label={tr('Code')}
        maxLength={40}
        hint={tr('The hospital’s own code for it, if any.')}
        value={code}
        onChange={(e) => setCode(e.target.value)}
      />
      {listKind === 'item_name' && (
        <SelectField
          label={tr('Category')}
          value={categoryId}
          onChange={(e) => setCategoryId(e.target.value)}
        >
          <option value="">{tr('Any category')}</option>
          {categories?.map((category) => (
            <option key={category.id} value={category.id}>
              {category.name}
            </option>
          ))}
        </SelectField>
      )}
      <TextField
        label={tr('Other names')}
        maxLength={1000}
        hint={tr('Separated by commas. Typed on a form, they are saved as the value above.')}
        value={aliases}
        onChange={(e) => setAliases(e.target.value)}
      />
      <TextAreaField
        label={tr('Details')}
        maxLength={1000}
        value={details}
        onChange={(e) => setDetails(e.target.value)}
      />
      <ErrorNote>{mutation.isError && errorMessage(mutation.error)}</ErrorNote>
      <FormActions
        onCancel={onClose}
        submitLabel={entry ? tr('Save changes') : tr('Add to the list')}
        pending={mutation.isPending}
      />
    </form>
  )
}

function Unlisted({ listKind, onAdd }: { listKind: ListKind; onAdd: (value: string) => void }) {
  const { data } = useUnlistedValues(listKind)
  const { tr } = useTr()
  if (!data || data.length === 0) return null
  return (
    <details className="mb-4 rounded-xl border border-warning-200 bg-warning-50 p-4">
      <summary className="cursor-pointer text-sm font-semibold text-warning-800">
        {tr('{count} values in use are not on this list', { count: data.length })}
      </summary>
      <p className="mt-2 text-sm text-neutral-700">
        {tr(
          'Typed on items as “Other”. Add the right ones to the list; correct misspellings on the items.',
        )}
      </p>
      <ul className="mt-3 divide-y divide-warning-100">
        {data.map((entry) => (
          <li key={entry.value} className="flex items-center justify-between gap-3 py-2 text-sm">
            <span className="min-w-0 break-words">
              {entry.value}{' '}
              <span className="text-neutral-500">
                {tr('({count} items)', { count: entry.items })}
              </span>
            </span>
            <button type="button" className={LINK} onClick={() => onAdd(entry.value)}>
              {tr('Add to the list')}
            </button>
          </li>
        ))}
      </ul>
    </details>
  )
}

export function ListsPage() {
  const [listKind, setListKind] = useState<ListKind>('item_name')
  const { data: entries, isPending, isError, error } = useAdminListValues(listKind)
  const { data: categories } = useAdminCategories()
  const toggle = useUpdateListValue(listKind)
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const [search, setSearch] = useState('')
  const close = () => setDialog(null)
  const { tr } = useTr()
  const current = LISTS.find((list) => list.kind === listKind) ?? LISTS[0]
  const categoryName = (id: number | null) =>
    categories?.find((category) => category.id === id)?.name
  const term = search.trim().toLowerCase()
  const shown = entries?.filter(
    (entry) =>
      !term ||
      [entry.value, entry.code, entry.aliases].some((text) => text?.toLowerCase().includes(term)),
  )

  return (
    <>
      <PageHeader
        title={tr('Lists')}
        description={tr(
          'The choices forms offer: item names, makes, suppliers, funding sources and hospital components.',
        )}
      />
      <div className="mb-4 flex flex-wrap gap-2" role="tablist">
        {LISTS.map((list) => (
          <button
            key={list.kind}
            type="button"
            role="tab"
            aria-selected={list.kind === listKind}
            onClick={() => {
              setListKind(list.kind)
              setSearch('')
            }}
            className={`rounded-full px-3 py-1.5 text-sm font-medium ${
              list.kind === listKind
                ? 'bg-secondary-600 text-white'
                : 'bg-neutral-100 text-neutral-700 hover:bg-neutral-200'
            }`}
          >
            {tr(list.label)}
          </button>
        ))}
      </div>
      <p className="mb-4 text-sm text-neutral-600">{tr(current.hint)}</p>
      <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div className="sm:w-72">
          <TextField
            label={tr('Search')}
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <Button className="w-full sm:w-auto" onClick={() => setDialog({ kind: 'create' })}>
          {tr('Add a value')}
        </Button>
      </div>

      <Unlisted listKind={listKind} onAdd={(value) => setDialog({ kind: 'create', value })} />

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {entries?.length === 0 && <EmptyState>{tr('This list is empty. Add the first value.')}</EmptyState>}

      <ul className="space-y-2">
        {shown?.map((entry) => (
          <li
            key={entry.id}
            className={`rounded-xl border border-neutral-200 p-3 sm:p-4 ${
              entry.is_active ? 'bg-white' : 'bg-neutral-100/70'
            }`}
          >
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="font-medium break-words text-neutral-900">{entry.value}</div>
                <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-neutral-600">
                  {entry.code && <span className="font-mono">{entry.code}</span>}
                  {entry.category_id !== null && <span>{categoryName(entry.category_id)}</span>}
                  {entry.aliases && (
                    <span className="break-words">
                      {tr('Also: {names}', { names: entry.aliases })}
                    </span>
                  )}
                </div>
                {entry.details && (
                  <p className="mt-1 text-sm break-words text-neutral-600">{entry.details}</p>
                )}
              </div>
              <ActiveBadge active={entry.is_active} />
            </div>
            <div className="mt-2 flex gap-4">
              <button type="button" className={LINK} onClick={() => setDialog({ kind: 'edit', entry })}>
                {tr('Edit')}
              </button>
              <button
                type="button"
                className={LINK}
                onClick={() => setDialog({ kind: 'toggle', entry })}
              >
                {entry.is_active ? tr('Deactivate') : tr('Reactivate')}
              </button>
            </div>
          </li>
        ))}
      </ul>

      {dialog?.kind === 'create' && (
        <Modal title={tr('Add a value')} onClose={close}>
          <ValueForm listKind={listKind} initialValue={dialog.value} onClose={close} />
        </Modal>
      )}
      {dialog?.kind === 'edit' && (
        <Modal title={tr('Edit value')} onClose={close}>
          <ValueForm listKind={listKind} entry={dialog.entry} onClose={close} />
        </Modal>
      )}
      {dialog?.kind === 'toggle' && (
        <ConfirmDialog
          title={dialog.entry.is_active ? tr('Deactivate value') : tr('Reactivate value')}
          submitLabel={dialog.entry.is_active ? tr('Deactivate') : tr('Reactivate')}
          danger={dialog.entry.is_active}
          mutation={toggle}
          onClose={close}
          onConfirm={() =>
            toggle.mutate(
              { id: dialog.entry.id, is_active: !dialog.entry.is_active },
              { onSuccess: close },
            )
          }
        >
          <p>
            {fill(
              dialog.entry.is_active
                ? tr('{value} will no longer be offered on forms. Items that have it keep it.')
                : tr('{value} will be offered on forms again.'),
              { value: <strong>{dialog.entry.value}</strong> },
            )}
          </p>
        </ConfirmDialog>
      )}
    </>
  )
}
