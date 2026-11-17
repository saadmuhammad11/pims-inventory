import { type FormEvent, useState } from 'react'
import { Link } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, TextAreaField, TextField } from '@/components/ui'
import {
  ActiveBadge,
  ConfirmDialog,
  EmptyState,
  FormActions,
  LINK,
} from '@/features/reference/adminUi'
import {
  type Category,
  useAdminCategories,
  useCreateCategory,
  useUpdateCategory,
} from '@/features/reference/api'
import { errorMessage } from '@/lib/api/client'

type Dialog = { kind: 'create' } | { kind: 'edit' | 'toggle'; category: Category }

function CategoryForm({ category, onClose }: { category?: Category; onClose: () => void }) {
  const create = useCreateCategory()
  const update = useUpdateCategory()
  const mutation = category ? update : create
  const [name, setName] = useState(category?.name ?? '')
  const [code, setCode] = useState(category?.code ?? '')
  const [description, setDescription] = useState(category?.description ?? '')
  const locked = category?.code_locked ?? false

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const body = { name, description: description.trim() || null }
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
        label="Name *"
        required
        maxLength={120}
        placeholder="e.g. Medical Equipment"
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <TextField
        label="Code *"
        required
        disabled={locked}
        pattern="[A-Za-z0-9]{2,6}"
        maxLength={6}
        autoCapitalize="characters"
        autoCorrect="off"
        spellCheck={false}
        placeholder="e.g. MED"
        hint={
          locked
            ? `Locked: ${category?.item_count} item(s) already have asset ids containing ${category?.code}.`
            : `2-6 letters or digits. Becomes part of every asset id: PIMS-${code.toUpperCase() || 'CODE'}-${new Date().getFullYear()}-000001. It is locked once the first item is registered.`
        }
        value={code}
        onChange={(e) => setCode(e.target.value.toUpperCase())}
      />
      <TextAreaField
        label="Description"
        maxLength={500}
        value={description}
        onChange={(e) => setDescription(e.target.value)}
      />
      <ErrorNote>{mutation.isError && errorMessage(mutation.error)}</ErrorNote>
      <FormActions
        onCancel={onClose}
        submitLabel={category ? 'Save changes' : 'Create category'}
        pending={mutation.isPending}
      />
    </form>
  )
}

function ToggleCategory({ category, onClose }: { category: Category; onClose: () => void }) {
  const update = useUpdateCategory()
  const deactivating = category.is_active
  return (
    <ConfirmDialog
      title={deactivating ? 'Deactivate category' : 'Reactivate category'}
      submitLabel={deactivating ? 'Deactivate' : 'Reactivate'}
      danger={deactivating}
      mutation={update}
      onClose={onClose}
      onConfirm={() =>
        update.mutate({ id: category.id, is_active: !category.is_active }, { onSuccess: onClose })
      }
    >
      {deactivating ? (
        <p>
          <strong>{category.name}</strong> will no longer be offered when adding an item.
          {category.item_count > 0 &&
            ` The ${category.item_count} item(s) already in it keep their category, fields and asset ids.`}{' '}
          You can reactivate it at any time.
        </p>
      ) : (
        <p>
          <strong>{category.name}</strong> will be offered again when adding an item.
        </p>
      )}
    </ConfirmDialog>
  )
}

export function CategoriesPage() {
  const { data: categories, isPending, isError, error } = useAdminCategories()
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const close = () => setDialog(null)

  return (
    <>
      <PageHeader
        title="Categories & fields"
        description="The kinds of item staff can register, and the extra details asked for each."
      />
      <div className="mb-4 flex justify-end">
        <Button className="w-full sm:w-auto" onClick={() => setDialog({ kind: 'create' })}>
          Add category
        </Button>
      </div>

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">Loading…</p>}
      {categories?.length === 0 && <EmptyState>No categories yet. Add the first one.</EmptyState>}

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
                    · {activeFields} {activeFields === 1 ? 'field' : 'fields'} ·{' '}
                    {category.item_count} {category.item_count === 1 ? 'item' : 'items'}
                  </div>
                  {category.description && (
                    <p className="mt-1 text-sm break-words text-neutral-600">{category.description}</p>
                  )}
                </div>
                <ActiveBadge active={category.is_active} />
              </div>
              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2 border-t border-neutral-100 pt-3">
                <Link to={`/admin/categories/${category.id}`} className={LINK}>
                  Fields & form preview
                </Link>
                <button
                  type="button"
                  className={LINK}
                  onClick={() => setDialog({ kind: 'edit', category })}
                >
                  Edit
                </button>
                <button
                  type="button"
                  className={LINK}
                  onClick={() => setDialog({ kind: 'toggle', category })}
                >
                  {category.is_active ? 'Deactivate' : 'Reactivate'}
                </button>
              </div>
            </li>
          )
        })}
      </ul>

      {dialog?.kind === 'create' && (
        <Modal title="Add category" onClose={close}>
          <CategoryForm onClose={close} />
        </Modal>
      )}
      {dialog?.kind === 'edit' && (
        <Modal title="Edit category" onClose={close}>
          <CategoryForm category={dialog.category} onClose={close} />
        </Modal>
      )}
      {dialog?.kind === 'toggle' && <ToggleCategory category={dialog.category} onClose={close} />}
    </>
  )
}
