import { type FormEvent, useState } from 'react'
import { Link } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, TextAreaField, TextField } from '@/components/ui'
import { ExpertsDialog } from '@/features/conditionRatings/ExpertsDialog'
import { PmTasksDialog } from '@/features/pm/components'
import { Check } from '@/features/reference/FieldForm'
import {
  ActiveBadge,
  ConfirmDialog,
  EmptyState,
  FormActions,
  LINK,
  fill,
} from '@/features/reference/adminUi'
import {
  type Category,
  useAdminCategories,
  useCreateCategory,
  useUpdateCategory,
} from '@/features/reference/api'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

type Dialog =
  | { kind: 'create' }
  | { kind: 'edit' | 'toggle' | 'pm' | 'experts'; category: Category }

function CategoryForm({ category, onClose }: { category?: Category; onClose: () => void }) {
  const create = useCreateCategory()
  const update = useUpdateCategory()
  const mutation = category ? update : create
  const [name, setName] = useState(category?.name ?? '')
  const [code, setCode] = useState(category?.code ?? '')
  const [description, setDescription] = useState(category?.description ?? '')
  const [critical, setCritical] = useState(category?.is_critical ?? false)
  const [life, setLife] = useState(category?.useful_life_years?.toString() ?? '')
  const [cost, setCost] = useState(category?.replacement_cost ?? '')
  const locked = category?.code_locked ?? false
  const { tr } = useTr()

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const body = {
      name,
      description: description.trim() || null,
      is_critical: critical,
      useful_life_years: life ? Number(life) : null,
      replacement_cost: cost.trim() || null,
    }
    if (category) {
      // A locked code is not sent at all, so it can never be changed by accident.
      update.mutate({ id: category.id, ...body, ...(locked ? {} : { code }) }, { onSuccess: onClose })
    } else {
      create.mutate({ ...body, code }, { onSuccess: onClose })
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <TextField
        label={tr('Name *')}
        required
        maxLength={120}
        placeholder={tr('e.g. Medical Equipment')}
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <TextField
        label={tr('Code *')}
        required
        disabled={locked}
        pattern="[A-Za-z0-9]{2,6}"
        maxLength={6}
        autoCapitalize="characters"
        autoCorrect="off"
        spellCheck={false}
        placeholder={tr('e.g. MED')}
        hint={
          locked
            ? tr('Locked: {count} item(s) already have asset ids containing {code}.', {
                count: category?.item_count ?? 0,
                code: category?.code ?? '',
              })
            : tr(
                '2-6 letters or digits. Becomes part of every asset id: {example}. It is locked once the first item is registered.',
                {
                  example: `PIMS-${code.toUpperCase() || 'CODE'}-${new Date().getFullYear()}-000001`,
                },
              )
        }
        value={code}
        onChange={(e) => setCode(e.target.value.toUpperCase())}
      />
      <TextAreaField
        label={tr('Description')}
        maxLength={500}
        value={description}
        onChange={(e) => setDescription(e.target.value)}
      />
      <fieldset className="space-y-3 rounded-lg border border-neutral-200 p-3">
        <legend className="px-1 text-sm font-medium text-neutral-800">
          {tr('Downtime and replacement planning')}
        </legend>
        <Check
          label={tr('Critical equipment')}
          hint={tr('MRI, CT, ventilators, dialysis machines… Its items are tracked in the downtime report.')}
          checked={critical}
          onChange={setCritical}
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField
            label={tr('Useful life (years)')}
            type="number"
            inputMode="numeric"
            min={1}
            max={50}
            step={1}
            value={life}
            onChange={(e) => setLife(e.target.value)}
            hint={tr('After this many years an item is due for replacement.')}
          />
          <TextField
            label={tr('Replacement cost (PKR)')}
            type="number"
            inputMode="decimal"
            min={0}
            step="0.01"
            value={cost}
            onChange={(e) => setCost(e.target.value)}
            hint={tr('What one new unit costs today. Empty: purchase cost plus inflation.')}
          />
        </div>
      </fieldset>
      <ErrorNote>{mutation.isError && errorMessage(mutation.error)}</ErrorNote>
      <FormActions
        onCancel={onClose}
        submitLabel={category ? tr('Save changes') : tr('Create category')}
        pending={mutation.isPending}
      />
    </form>
  )
}

function ToggleCategory({ category, onClose }: { category: Category; onClose: () => void }) {
  const update = useUpdateCategory()
  const deactivating = category.is_active
  const { tr } = useTr()
  const name = { name: <strong>{category.name}</strong> }
  return (
    <ConfirmDialog
      title={deactivating ? tr('Deactivate category') : tr('Reactivate category')}
      submitLabel={deactivating ? tr('Deactivate') : tr('Reactivate')}
      danger={deactivating}
      mutation={update}
      onClose={onClose}
      onConfirm={() =>
        update.mutate({ id: category.id, is_active: !category.is_active }, { onSuccess: onClose })
      }
    >
      {deactivating ? (
        <p>
          {fill(tr('{name} will no longer be offered when adding an item.'), name)}
          {category.item_count > 0 &&
            ` ${tr('The {count} item(s) already in it keep their category, fields and asset ids.', { count: category.item_count })}`}{' '}
          {tr('You can reactivate it at any time.')}
        </p>
      ) : (
        <p>
          {fill(tr('{name} will be offered again when adding an item.'), name)}
        </p>
      )}
    </ConfirmDialog>
  )
}

export function CategoriesPage() {
  const { data: categories, isPending, isError, error } = useAdminCategories()
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const close = () => setDialog(null)
  const { tr } = useTr()

  return (
    <>
      <PageHeader
        title={tr('Categories & fields')}
        description={tr('The kinds of item staff can register, and the extra details asked for each.')}
      />
      <div className="mb-4 flex justify-end">
        <Button className="w-full sm:w-auto" onClick={() => setDialog({ kind: 'create' })}>
          {tr('Add category')}
        </Button>
      </div>

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {categories?.length === 0 && <EmptyState>{tr('No categories yet. Add the first one.')}</EmptyState>}

      <ul className="space-y-3">
        {categories?.map((category) => {
          const activeFields = category.fields.filter((field) => field.is_active).length
          return (
            <li
              key={category.id}
              className={`rounded-xl border border-neutral-200 p-4 ${
                category.is_active ? 'bg-white' : 'bg-neutral-100/70'
              }`}
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <Link
                    to={`/admin/categories/${category.id}`}
                    className="font-medium break-words text-neutral-900 hover:underline"
                  >
                    {category.name}
                  </Link>
                  <div className="mt-0.5 text-sm text-neutral-500">
                    <span className="rounded bg-neutral-100 px-1.5 py-0.5 font-mono text-xs text-neutral-700">
                      {category.code}
                    </span>{' '}
                    ·{' '}
                    {activeFields === 1
                      ? tr('1 field')
                      : tr('{count} fields', { count: activeFields })}{' '}
                    ·{' '}
                    {category.item_count === 1
                      ? tr('1 item')
                      : tr('{count} items', { count: category.item_count })}
                  </div>
                  {(category.is_critical || category.useful_life_years) && (
                    <div className="mt-1 flex flex-wrap gap-2 text-xs">
                      {category.is_critical && (
                        <span className="rounded bg-attention-50 px-1.5 py-0.5 font-medium text-attention-800">
                          {tr('Critical equipment')}
                        </span>
                      )}
                      {category.useful_life_years && (
                        <span className="rounded bg-neutral-100 px-1.5 py-0.5 text-neutral-700">
                          {tr('Useful life {years} years', { years: category.useful_life_years })}
                        </span>
                      )}
                    </div>
                  )}
                  {category.description && (
                    <p className="mt-1 text-sm break-words text-neutral-600">{category.description}</p>
                  )}
                </div>
                <ActiveBadge active={category.is_active} />
              </div>
              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2 border-t border-neutral-100 pt-3">
                <Link to={`/admin/categories/${category.id}`} className={LINK}>
                  {tr('Fields & form preview')}
                </Link>
                <button
                  type="button"
                  className={LINK}
                  onClick={() => setDialog({ kind: 'edit', category })}
                >
                  {tr('Edit')}
                </button>
                <button
                  type="button"
                  className={LINK}
                  onClick={() => setDialog({ kind: 'pm', category })}
                >
                  {tr('Maintenance schedule')}
                </button>
                <button
                  type="button"
                  className={LINK}
                  onClick={() => setDialog({ kind: 'experts', category })}
                >
                  {tr('Experts')}
                </button>
                <button
                  type="button"
                  className={LINK}
                  onClick={() => setDialog({ kind: 'toggle', category })}
                >
                  {category.is_active ? tr('Deactivate') : tr('Reactivate')}
                </button>
              </div>
            </li>
          )
        })}
      </ul>

      {dialog?.kind === 'create' && (
        <Modal title={tr('Add category')} onClose={close}>
          <CategoryForm onClose={close} />
        </Modal>
      )}
      {dialog?.kind === 'edit' && (
        <Modal title={tr('Edit category')} onClose={close}>
          <CategoryForm category={dialog.category} onClose={close} />
        </Modal>
      )}
      {dialog?.kind === 'toggle' && <ToggleCategory category={dialog.category} onClose={close} />}
      {dialog?.kind === 'pm' && <PmTasksDialog category={dialog.category} onClose={close} />}
      {dialog?.kind === 'experts' && (
        <ExpertsDialog category={dialog.category} onClose={close} />
      )}
    </>
  )
}
