import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { GripIcon } from '@/components/icons'
import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal } from '@/components/ui'
import { ActiveBadge, ConfirmDialog, EmptyState, LINK } from '@/features/reference/adminUi'
import {
  type Category,
  type CategoryField,
  sortByIds,
  useAdminCategories,
  useFieldUsage,
  useReorderFields,
  useUpdateField,
} from '@/features/reference/api'
import { FIELD_TYPE_LABELS, FieldForm } from '@/features/reference/FieldForm'
import { FormPreview } from '@/features/reference/FormPreview'
import { useDragReorder } from '@/features/reference/useDragReorder'
import { errorMessage } from '@/lib/api/client'

type Dialog = { kind: 'create' } | { kind: 'edit' | 'toggle'; field: CategoryField }

function ToggleField({ field, onClose }: { field: CategoryField; onClose: () => void }) {
  const update = useUpdateField()
  const usage = useFieldUsage(field.id)
  const hiding = field.is_active
  const holding = usage.data?.items_with_value ?? 0
  return (
    <ConfirmDialog
      title={hiding ? 'Deactivate field' : 'Reactivate field'}
      submitLabel={hiding ? 'Deactivate' : 'Reactivate'}
      danger={hiding}
      mutation={update}
      onClose={onClose}
      onConfirm={() =>
        update.mutate({ id: field.id, is_active: !field.is_active }, { onSuccess: onClose })
      }
    >
      {hiding ? (
        <>
          <p>
            <strong>{field.label}</strong> will disappear from the Add Item form.
          </p>
          <p>
            Nothing is deleted
            {holding > 0 &&
              `: the ${holding} ${holding === 1 ? 'item that has' : 'items that have'} a value keep it`}
            . You can reactivate the field at any time.
          </p>
        </>
      ) : (
        <p>
          <strong>{field.label}</strong> will be shown in the Add Item form again
          {holding > 0 && `, with the values ${holding} item(s) already hold`}.
        </p>
      )}
    </ConfirmDialog>
  )
}

function FieldRow({
  field,
  dragging,
  rowRef,
  handleProps,
  open,
}: {
  field: CategoryField
  dragging: boolean
  rowRef: (element: HTMLElement | null) => void
  handleProps: ReturnType<ReturnType<typeof useDragReorder>['handleProps']>
  open: (dialog: Dialog) => void
}) {
  const tags = [
    FIELD_TYPE_LABELS[field.field_type],
    field.is_required && 'Required',
    field.ai_extractable && 'AI',
  ].filter(Boolean)
  return (
    <li
      ref={rowRef}
      className={`flex items-stretch rounded-xl border transition-shadow ${
        dragging
          ? 'relative z-10 border-secondary-600 bg-secondary-50 shadow-lg'
          : field.is_active
            ? 'border-neutral-200 bg-white'
            : 'border-neutral-200 bg-neutral-100/70'
      }`}
    >
      <button
        type="button"
        aria-label={`Move ${field.label}. Drag, or use the up and down arrow keys.`}
        title="Drag to reorder"
        className={`flex w-11 shrink-0 touch-none items-center justify-center rounded-l-xl text-neutral-400 hover:bg-neutral-100 hover:text-neutral-700 focus-visible:outline-2 focus-visible:outline-secondary-600 ${
          dragging ? 'cursor-grabbing' : 'cursor-grab'
        }`}
        {...handleProps}
      >
        <GripIcon />
      </button>
      <div className="min-w-0 flex-1 py-3 pr-4 pl-1">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="font-medium break-words text-neutral-900">{field.label}</div>
            <div className="text-sm text-neutral-500">
              {tags.join(' · ')} · <span className="font-mono text-xs">{field.key}</span>
            </div>
            {field.field_type === 'select' && (
              <div className="mt-0.5 text-xs break-words text-neutral-500">
                {field.options?.join(', ')}
              </div>
            )}
          </div>
          {!field.is_active && <ActiveBadge active={false} off="Hidden" />}
        </div>
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-2">
          <button type="button" className={LINK} onClick={() => open({ kind: 'edit', field })}>
            Edit
          </button>
          <button type="button" className={LINK} onClick={() => open({ kind: 'toggle', field })}>
            {field.is_active ? 'Deactivate' : 'Reactivate'}
          </button>
        </div>
      </div>
    </li>
  )
}

function Fields({ category }: { category: Category }) {
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const close = () => setDialog(null)
  const reorder = useReorderFields(category.id)
  const { order, draggingId, rowRef, handleProps } = useDragReorder(
    category.fields.map((field) => field.id),
    (ids) => reorder.mutate(ids),
  )
  // While a row is being dragged the list and the preview follow it live.
  const fields = sortByIds(category.fields, order)

  return (
    <div className="grid items-start gap-6 xl:grid-cols-2">
      <section aria-label="Fields">
        <div className="mb-3 flex items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-neutral-900">
            Fields{fields.length > 1 && <span className="font-normal text-neutral-500"> · drag to reorder</span>}
          </h2>
          <Button onClick={() => setDialog({ kind: 'create' })}>Add field</Button>
        </div>
        {reorder.isError && (
          <div className="mb-3">
            <ErrorNote>The new order was not saved. {errorMessage(reorder.error)}</ErrorNote>
          </div>
        )}
        {fields.length === 0 ? (
          <EmptyState>
            No extra fields yet. Add what should be recorded for every {category.name} item.
          </EmptyState>
        ) : (
          <ul className={`space-y-2 ${draggingId !== null ? 'select-none' : ''}`}>
            {fields.map((field) => (
              <FieldRow
                key={field.id}
                field={field}
                dragging={draggingId === field.id}
                rowRef={rowRef(field.id)}
                handleProps={handleProps(field.id)}
                open={setDialog}
              />
            ))}
          </ul>
        )}
      </section>

      <div className="xl:sticky xl:top-0">
        <FormPreview categoryName={category.name} fields={fields} />
      </div>

      {dialog?.kind === 'create' && (
        <Modal title="Add field" onClose={close}>
          <FieldForm categoryId={category.id} onClose={close} />
        </Modal>
      )}
      {dialog?.kind === 'edit' && (
        <Modal title="Edit field" onClose={close}>
          <FieldForm categoryId={category.id} field={dialog.field} onClose={close} />
        </Modal>
      )}
      {dialog?.kind === 'toggle' && <ToggleField field={dialog.field} onClose={close} />}
    </div>
  )
}

export function CategoryFieldsPage() {
  const { id } = useParams()
  const { data: categories, isPending, isError, error } = useAdminCategories()
  const category = categories?.find((candidate) => candidate.id === Number(id))

  return (
    <>
      <Link to="/admin/categories" className="mb-3 inline-block text-sm text-primary-600 hover:underline">
        ← All categories
      </Link>
      {isPending && <p className="text-sm text-neutral-500">Loading…</p>}
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {categories && !category && <EmptyState>This category does not exist.</EmptyState>}
      {category && (
        <>
          <PageHeader
            title={category.name}
            description={`Code ${category.code} · ${category.item_count} ${
              category.item_count === 1 ? 'item' : 'items'
            }${category.is_active ? '' : ' · deactivated'}. These fields are asked for in addition to the standard details.`}
          />
          <Fields category={category} />
        </>
      )}
    </>
  )
}
