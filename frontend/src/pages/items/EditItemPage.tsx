import { type ReactNode, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { useAuth } from '@/features/auth/useAuth'
import { canRate } from '@/features/conditionRatings/api'
import { Button, ErrorNote, SelectField, TextAreaField, TextField } from '@/components/ui'
import { useDuplicateCheck, useItem, useUpdateItem } from '@/features/items/api'
import { CustomFieldInput } from '@/features/items/CustomFieldInput'
import { DuplicateWarning } from '@/features/items/DuplicateWarning'
import {
  type Draft,
  draftFromItem,
  editProblems,
  isRequiredDetail,
  type TextFieldName,
  toUpdatePayload,
} from '@/features/items/draft'
import { ListTextField } from '@/features/lists/ListTextField'
import { conditionBand } from '@/features/items/format'
import type { ItemDetail, ItemSummary } from '@/features/items/types'
import { type Category, useCategories } from '@/features/reference/api'
import { ApiError, errorMessage, errorMessages } from '@/lib/api/client'
import { useDebounced } from '@/lib/hooks/useDebounced'
import { useTr } from '@/lib/i18n/tr'

function Card({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <section className="rounded-xl border border-neutral-200 bg-white p-4 sm:p-5">
      {title && <h2 className="mb-4 text-sm font-semibold text-neutral-900">{title}</h2>}
      {children}
    </section>
  )
}

/** Handed to the detail page (router state) so it can say "saved" once. */
export interface SavedNotice {
  saved: true
  duplicates: ItemSummary[]
}

function EditForm({ item, categories }: { item: ItemDetail; categories: Category[] }) {
  const { user, can } = useAuth()
  const { tr } = useTr()
  const navigate = useNavigate()
  const update = useUpdateItem(item.id)
  const [draft, setDraft] = useState<Draft>(() => draftFromItem(item))
  const [problems, setProblems] = useState<string[]>([])

  // The item's own category is offered even if it has been switched off since.
  const category =
    categories.find((candidate) => candidate.id === draft.categoryId) ??
    ({
      ...item.category,
      description: null,
      is_active: false,
      fields: [],
      item_count: 0,
      code_locked: true,
      is_critical: false,
      useful_life_years: null,
      replacement_cost: null,
    } satisfies Category)
  const duplicates = useDuplicateCheck(
    useDebounced(draft.manufacturer, 400),
    useDebounced(draft.serial_number, 400),
  )
  const others = duplicates.data?.filter((other) => other.id !== item.id)
  // Condition is rated by experts of the category (and administrators) only.
  const rater = canRate(user, can, category.id)

  const text = (field: TextFieldName) => ({
    value: draft[field],
    onChange: (e: { target: { value: string } }) =>
      setDraft((current) => ({ ...current, [field]: e.target.value })),
  })
  // Compulsory once the item has it: it can be corrected, never emptied.
  // Compulsory details (ITEM_REQUIRED_FIELDS) the item already has cannot be cleared.
  const required = (field: TextFieldName, label: string) =>
    isRequiredDetail(field) && item[field] !== null
      ? { label: `${label} *`, required: true }
      : { label }

  const changes = toUpdatePayload(draft, category, item)
  const untouched = Object.keys(changes).length === 0
  const back = `/inventory/${item.id}`

  function save() {
    const found = editProblems(draft, category, item, tr)
    setProblems(found)
    if (found.length > 0 || untouched) return
    update.mutate(changes, {
      onSuccess: (saved) =>
        void navigate(back, {
          replace: true,
          state: { saved: true, duplicates: saved.duplicate_warnings } satisfies SavedNotice,
        }),
      onError: (error) => setProblems(errorMessages(error)),
    })
  }

  return (
    <form
      className="space-y-4"
      noValidate
      onSubmit={(event) => {
        event.preventDefault()
        save()
      }}
    >
      <Card title={tr('Identification')}>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <ListTextField
              kind="item_name"
              categoryId={category.id}
              label={`${tr('Item name')} *`}
              required
              {...text('name')}
            />
          </div>
          <ListTextField
            kind="manufacturer"
            {...required('manufacturer', tr('Make (manufacturer)'))}
            {...text('manufacturer')}
          />
          <TextField {...required('model', tr('Model'))} {...text('model')} />
          <TextField
            type="date"
            {...required('manufacture_date', tr('Date of manufacture'))}
            {...text('manufacture_date')}
          />
          <TextField
            label={tr('Serial number')}
            autoCapitalize="characters"
            autoCorrect="off"
            spellCheck={false}
            {...text('serial_number')}
          />
          <div className="sm:col-span-2">
            <DuplicateWarning
              duplicates={others}
              note={tr('Check this is not the same item registered twice. You can still save.')}
            />
          </div>
          <div className="sm:col-span-2">
            <TextAreaField label={tr('Description')} {...text('description')} />
          </div>
        </div>
      </Card>

      <Card title={tr('Category and its details')}>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <SelectField
              label={tr('Category')}
              value={draft.categoryId ?? ''}
              hint={tr('The asset ID stays the same even if the category changes.')}
              onChange={(e) =>
                setDraft((current) => ({ ...current, categoryId: Number(e.target.value) }))
              }
            >
              {!categories.some((candidate) => candidate.id === item.category.id) && (
                <option value={item.category.id}>{item.category.name}</option>
              )}
              {categories.map((candidate) => (
                <option key={candidate.id} value={candidate.id}>
                  {candidate.name}
                </option>
              ))}
            </SelectField>
          </div>
          {category.fields.map((field) => (
            <CustomFieldInput
              key={field.key}
              field={field}
              value={draft.custom[field.key]}
              onChange={(value) =>
                setDraft((current) => ({
                  ...current,
                  custom: { ...current.custom, [field.key]: value },
                }))
              }
            />
          ))}
        </div>
      </Card>

      <Card title={tr('Condition and custodian')}>
        <div className="grid gap-4 sm:grid-cols-2">
          {rater ? (
            <SelectField
              label={tr('Condition rating')}
              value={draft.condition ?? ''}
              hint={
                draft.condition === null
                  ? undefined
                  : tr(conditionBand(draft.condition).description)
              }
              onChange={(e) =>
                setDraft((current) => ({
                  ...current,
                  condition: e.target.value === '' ? null : Number(e.target.value),
                }))
              }
            >
              {/* A rating can be changed, not removed. */}
              {item.condition_rating === null && <option value="">{tr('Not rated')}</option>}
              {Array.from({ length: 10 }, (_, index) => 10 - index).map((rating) => (
                <option key={rating} value={rating}>
                  {rating}/10
                </option>
              ))}
            </SelectField>
          ) : (
            <div>
              <p className="mb-1 text-sm font-medium text-neutral-700">{tr('Condition rating')}</p>
              <p className="text-sm text-neutral-900">
                {item.condition_rating === null
                  ? tr('Not rated')
                  : `${item.condition_rating}/10 — ${tr(conditionBand(item.condition_rating).description)}`}
              </p>
              <p className="mt-1 text-xs text-neutral-500">
                {tr('Only an expert of this category rates condition.')}
              </p>
            </div>
          )}
          <TextField
            label={tr('Custodian')}
            hint={
              item.custodian_user
                ? tr('Now: {name}. Typing a name here replaces them.', {
                    name: item.custodian_user.full_name,
                  })
                : tr('The person responsible for this item.')
            }
            {...text('custodian_name')}
          />
        </div>
        <p className="mt-4 rounded-lg bg-neutral-50 px-3 py-2 text-sm text-neutral-600">
          {tr(
            'Status, department and location are not changed here. Use Change status or Transfer on the item page.',
          )}
        </p>
      </Card>

      <Card title={tr('Purchase and warranty')}>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField
            type="date"
            {...required('purchase_date', tr('Purchase date'))}
            {...text('purchase_date')}
          />
          <TextField
            type="number"
            min="0"
            step="0.01"
            inputMode="decimal"
            {...required('purchase_cost', tr('Purchase price (PKR)'))}
            {...text('purchase_cost')}
          />
          <ListTextField kind="supplier" label={tr('Supplier / vendor')} {...text('supplier')} />
          <TextField label={tr('PO or invoice number')} {...text('po_invoice_number')} />
          <ListTextField
            kind="funding_source"
            label={tr('Funding source / budget head')}
            {...text('funding_source')}
          />
          <TextField label={tr('Warranty expiry')} type="date" {...text('warranty_expiry')} />
        </div>
      </Card>

      <Card>
        <TextAreaField label={tr('Notes')} {...text('notes')} />
      </Card>

      {problems.length > 0 && (
        <div role="alert" className="rounded-lg bg-danger-50 px-3 py-2 text-sm text-danger-700">
          <ul className="list-disc space-y-0.5 ps-5">
            {problems.map((problem) => (
              <li key={problem}>{problem}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" disabled={update.isPending || untouched}>
          {update.isPending ? tr('Saving…') : tr('Save changes')}
        </Button>
        <Link
          to={back}
          className="inline-flex items-center justify-center rounded-lg border border-neutral-300 bg-white px-4 py-2.5 text-sm font-medium text-neutral-700 hover:bg-neutral-50"
        >
          {tr('Cancel')}
        </Link>
        {untouched && (
          <span className="text-sm text-neutral-500">{tr('Nothing changed yet.')}</span>
        )}
      </div>
    </form>
  )
}

/** Correcting the details of an item that is already registered. */
export function EditItemPage() {
  const id = Number(useParams().id)
  const { tr } = useTr()
  const item = useItem(id)
  const categories = useCategories()

  if (item.isPending || categories.isPending) {
    return <p className="text-sm text-neutral-500">{tr('Loading…')}</p>
  }
  if (item.isError || categories.isError) {
    const error = item.error ?? categories.error
    const notFound = error instanceof ApiError && (error.status === 404 || error.status === 422)
    return (
      <div className="space-y-3">
        <ErrorNote>{notFound ? tr('This item does not exist.') : errorMessage(error)}</ErrorNote>
        <Link to="/inventory" className="text-sm font-medium text-primary-600 hover:underline">
          {tr('Back to inventory')}
        </Link>
      </div>
    )
  }

  const back = (
    <Link to={`/inventory/${id}`} className="text-sm font-medium text-primary-600 hover:underline">
      <span className="inline-block rtl:-scale-x-100">←</span> {item.data.name}
    </Link>
  )
  // The server's own verdict: its rule, not a copy of it.
  if (!item.data.can_edit) {
    return (
      <div className="space-y-3">
        {back}
        <ErrorNote>
          {item.data.is_locked
            ? tr('This record is locked by an administrator and cannot be edited.')
            : tr('You cannot edit this item.')}
        </ErrorNote>
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      {back}
      <PageHeader
        title={tr('Edit item')}
        description={tr('{id} — correct the details and save.', { id: item.data.asset_id })}
      />
      {/* Remount if another item is opened in the same tab. */}
      <EditForm key={item.data.id} item={item.data} categories={categories.data} />
    </div>
  )
}
