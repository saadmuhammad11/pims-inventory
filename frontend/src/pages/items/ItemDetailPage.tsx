import { type ReactNode, useRef, useState } from 'react'
import { Link, useParams } from 'react-router'

import { AuthImage } from '@/components/AuthImage'
import { Button, ErrorNote } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { useAddPhotos, useItem } from '@/features/items/api'
import { conditionBand, formatDate, formatMoney } from '@/features/items/format'
import { PrintStickers } from '@/features/items/PrintStickers'
import { StatusBadge } from '@/features/items/StatusBadge'
import type { ChangeRequest, ItemDetail } from '@/features/items/types'
import { RepairDialog, StatusDialog, TransferDialog } from '@/features/lifecycle/dialogs'
import { PendingRequests } from '@/features/lifecycle/PendingRequests'
import {
  AuditTimeline,
  RepairsTimeline,
  StatusTimeline,
  TransfersTimeline,
} from '@/features/lifecycle/Timelines'
import { locationLabel, useCategories } from '@/features/reference/api'
import { ApiError, errorMessage } from '@/lib/api/client'

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-xl border border-neutral-200 bg-white p-4 sm:p-5">
      <h2 className="mb-2 text-sm font-semibold text-neutral-900">{title}</h2>
      {children}
    </section>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  const empty = children === null || children === undefined || children === ''
  return (
    <div className="py-2">
      <dt className="text-xs text-neutral-500">{label}</dt>
      <dd className="mt-0.5 text-sm break-words text-neutral-900">{empty ? '—' : children}</dd>
    </div>
  )
}

const GRID = 'grid grid-cols-2 gap-x-6 divide-neutral-100 sm:grid-cols-3'

/** Take or choose photos for an item that already exists - how imported
 *  items (which arrive without any) get theirs. */
function AddPhotos({ item, prominent }: { item: ItemDetail; prominent?: boolean }) {
  const { can } = useAuth()
  const addPhotos = useAddPhotos(item.id)
  const input = useRef<HTMLInputElement>(null)
  const readOnly = item.status === 'disposed' || item.deleted_at !== null
  if (!can('photos:upload') || readOnly) return null

  return (
    <div className={prominent ? 'text-center' : 'mt-2'}>
      <input
        ref={input}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        multiple
        className="hidden"
        onChange={(event) => {
          const files = [...(event.target.files ?? [])]
          event.target.value = ''
          if (files.length > 0) addPhotos.mutate({ files, kind: 'product' })
        }}
      />
      <Button
        variant={prominent ? 'primary' : 'secondary'}
        disabled={addPhotos.isPending}
        onClick={() => input.current?.click()}
      >
        {addPhotos.isPending ? 'Uploading…' : prominent ? 'Add a photo' : 'Add photos'}
      </Button>
      {addPhotos.isError && (
        <div className="mt-2 text-left">
          <ErrorNote>{errorMessage(addPhotos.error)}</ErrorNote>
        </div>
      )}
    </div>
  )
}

function Gallery({ item }: { item: ItemDetail }) {
  const [selectedId, setSelectedId] = useState<number | null>(null)
  if (item.photos.length === 0) {
    return (
      <div className="flex aspect-[4/3] flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-neutral-300 p-4 text-sm text-neutral-500">
        <p className="text-center">
          {item.is_imported
            ? 'Imported from a register - no photo yet.'
            : 'No photos'}
        </p>
        <AddPhotos item={item} prominent />
      </div>
    )
  }
  const current =
    item.photos.find((photo) => photo.id === selectedId) ??
    item.photos.find((photo) => photo.is_primary) ??
    item.photos[0]

  return (
    <div>
      <AuthImage
        key={current.id}
        path={`/photos/${current.id}/file`}
        alt={current.kind === 'label' ? `Label of ${item.name}` : item.name}
        className="aspect-[4/3] w-full rounded-xl bg-neutral-100 object-contain"
      />
      {item.photos.length > 1 && (
        <ul className="mt-2 flex gap-2 overflow-x-auto pb-1">
          {item.photos.map((photo) => (
            <li key={photo.id} className="shrink-0">
              <button
                type="button"
                onClick={() => setSelectedId(photo.id)}
                aria-label={photo.kind === 'label' ? 'Show label photo' : 'Show item photo'}
                aria-pressed={photo.id === current.id}
                className={`block overflow-hidden rounded-lg ring-2 ${
                  photo.id === current.id ? 'ring-secondary-600' : 'ring-transparent'
                }`}
              >
                <AuthImage
                  path={`/photos/${photo.id}/thumbnail`}
                  alt=""
                  className="size-16 object-cover"
                />
              </button>
            </li>
          ))}
        </ul>
      )}
      <AddPhotos item={item} />
    </div>
  )
}

const TABS = [
  { key: 'repairs', label: 'Repairs', Panel: RepairsTimeline },
  { key: 'transfers', label: 'Transfers', Panel: TransfersTimeline },
  { key: 'status', label: 'Status history', Panel: StatusTimeline },
  { key: 'audit', label: 'Audit history', Panel: AuditTimeline },
] as const

function HistoryTabs({ item }: { item: ItemDetail }) {
  const [active, setActive] = useState<(typeof TABS)[number]['key']>('repairs')
  const { Panel } = TABS.find((candidate) => candidate.key === active)!
  return (
    <section className="rounded-xl border border-neutral-200 bg-white">
      <div className="flex overflow-x-auto border-b border-neutral-200" role="tablist">
        {TABS.map((candidate) => (
          <button
            key={candidate.key}
            type="button"
            role="tab"
            aria-selected={candidate.key === active}
            onClick={() => setActive(candidate.key)}
            className={`-mb-px shrink-0 border-b-2 px-4 py-3 text-sm font-medium whitespace-nowrap ${
              candidate.key === active
                ? 'border-secondary-600 text-secondary-700'
                : 'border-transparent text-neutral-600 hover:text-neutral-900'
            }`}
          >
            {candidate.label}
            {candidate.key === 'repairs' && item.repair_count > 0 && ` (${item.repair_count})`}
          </button>
        ))}
      </div>
      <div role="tabpanel">
        <Panel item={item} />
      </div>
    </section>
  )
}

type Action = 'status' | 'transfer' | 'repair'

/** What the signed-in user can do to this item right now. */
function ItemActions({ item }: { item: ItemDetail }) {
  const { can } = useAuth()
  const [open, setOpen] = useState<Action | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  if (item.status === 'disposed' || item.deleted_at) {
    return (
      <p className="rounded-xl border border-neutral-200 bg-neutral-50 p-3 text-sm text-neutral-600">
        {item.deleted_at
          ? 'This record has been deleted. It is kept for reference and cannot be changed.'
          : 'This item has been disposed. Its record is read-only.'}
      </p>
    )
  }

  const close = () => setOpen(null)
  const onDone = (request: ChangeRequest) =>
    setNotice(
      request.status === 'pending'
        ? 'Sent for approval. Nothing changes until an administrator approves it.'
        : null,
    )

  return (
    <>
      <div className="flex flex-wrap gap-2">
        {can('repairs:log') && (
          <Button variant="secondary" onClick={() => setOpen('repair')}>
            Log repair
          </Button>
        )}
        {can('status:request') && (
          <Button variant="secondary" onClick={() => setOpen('status')}>
            Change status
          </Button>
        )}
        {can('transfers:request') && (
          <Button variant="secondary" onClick={() => setOpen('transfer')}>
            Transfer
          </Button>
        )}
      </div>
      {notice && (
        <p role="status" className="rounded-lg bg-success-50 px-3 py-2 text-sm text-success-800">
          {notice}
        </p>
      )}
      {open === 'repair' && <RepairDialog item={item} onClose={close} />}
      {open === 'status' && <StatusDialog item={item} onClose={close} onDone={onDone} />}
      {open === 'transfer' && <TransferDialog item={item} onClose={close} onDone={onDone} />}
    </>
  )
}

function customValue(value: unknown, type: string | undefined): string {
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (type === 'date') return formatDate(String(value))
  return String(value)
}

export function ItemDetailPage() {
  const id = Number(useParams().id)
  const { data: item, isPending, isError, error } = useItem(id)
  const { data: categories } = useCategories()

  if (isPending) return <p className="text-sm text-neutral-500">Loading…</p>
  if (isError) {
    const notFound = error instanceof ApiError && (error.status === 404 || error.status === 422)
    return (
      <div className="space-y-3">
        <ErrorNote>{notFound ? 'This item does not exist.' : errorMessage(error)}</ErrorNote>
        <Link to="/inventory" className="text-sm font-medium text-primary-600 hover:underline">
          Back to inventory
        </Link>
      </div>
    )
  }

  const fields = categories?.find((category) => category.id === item.category.id)?.fields ?? []
  const labelled = new Set(fields.map((field) => field.key))
  // Values for fields an admin has since retired are still shown, under their key.
  const retired = Object.keys(item.custom_fields).filter((key) => !labelled.has(key))

  return (
    <div className="space-y-4">
      <div>
        <Link to="/inventory" className="text-sm font-medium text-primary-600 hover:underline">
          ← Inventory
        </Link>
        <div className="mt-2 flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-2xl font-semibold tracking-tight break-words text-neutral-900">
              {item.name}
            </h1>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <span className="font-mono text-sm text-neutral-600">{item.asset_id}</span>
              <StatusBadge status={item.status} />
              {item.is_replacement_candidate && (
                <span
                  className="rounded-full bg-attention-100 px-2 py-0.5 text-xs font-medium text-attention-800"
                  title={`${item.recent_repair_count} repairs recently`}
                >
                  Replacement candidate
                </span>
              )}
              {item.is_locked && (
                <span className="rounded-full bg-neutral-100 px-2 py-0.5 text-xs font-medium text-neutral-600">
                  Locked
                </span>
              )}
              {item.deleted_at && (
                <span className="rounded-full bg-danger-50 px-2 py-0.5 text-xs font-medium text-danger-700">
                  Deleted
                </span>
              )}
            </div>
          </div>
        </div>
      </div>

      <PendingRequests requests={item.pending_requests} />
      <ItemActions item={item} />

      <div className="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Gallery item={item} />

        <div className="space-y-4">
          <Section title="QR code">
            <div className="flex items-center gap-4">
              <AuthImage
                path={`/items/${item.id}/qr`}
                alt={`QR code for ${item.asset_id}`}
                className="size-28 shrink-0"
              />
              <div className="min-w-0 space-y-2">
                <p className="text-xs text-neutral-500">
                  Scanning this code gives the asset ID.
                </p>
                <PrintStickers itemIds={[item.id]} />
              </div>
            </div>
          </Section>

          <Section title="Condition">
            {item.condition_rating === null ? (
              <p className="text-sm text-neutral-500">Not rated</p>
            ) : (
              <p className="text-sm text-neutral-900">
                <span className="text-2xl font-semibold">{item.condition_rating}</span>
                <span className="text-neutral-500">/10</span> —{' '}
                {conditionBand(item.condition_rating).description}
              </p>
            )}
          </Section>

          <Section title="Repairs">
            <dl className="grid grid-cols-2 gap-x-6">
              <Field label="Repairs logged">
                {item.repair_count}
                {item.open_repair_count > 0 && ` (${item.open_repair_count} open)`}
              </Field>
              <Field label="Total repair cost">{formatMoney(item.total_repair_cost)}</Field>
            </dl>
            {item.is_replacement_candidate && (
              <p className="mt-1 rounded-lg bg-attention-50 px-3 py-2 text-sm text-attention-900">
                {item.recent_repair_count} repairs recently — consider replacing this item.
              </p>
            )}
          </Section>
        </div>
      </div>

      <Section title="Item">
        <dl className={GRID}>
          <Field label="Category">{item.category.name}</Field>
          <Field label="Manufacturer">{item.manufacturer}</Field>
          <Field label="Model">{item.model}</Field>
          <Field label="Serial number">
            {item.serial_number && <span className="font-mono">{item.serial_number}</span>}
          </Field>
          <Field label="Registered by">{item.created_by.full_name}</Field>
          <Field label="Registered on">{formatDate(item.created_at)}</Field>
        </dl>
        {item.description && (
          <dl>
            <Field label="Description">{item.description}</Field>
          </dl>
        )}
      </Section>

      {(fields.length > 0 || retired.length > 0) && (
        <Section title={`${item.category.name} details`}>
          <dl className={GRID}>
            {fields.map((field) => (
              <Field key={field.key} label={field.label}>
                {item.custom_fields[field.key] !== undefined &&
                  customValue(item.custom_fields[field.key], field.field_type)}
              </Field>
            ))}
            {retired.map((key) => (
              <Field key={key} label={key.replaceAll('_', ' ')}>
                {customValue(item.custom_fields[key], undefined)}
              </Field>
            ))}
          </dl>
        </Section>
      )}

      <Section title="Location">
        <dl className={GRID}>
          <Field label="Department">{item.department.name}</Field>
          <Field label="Location">{item.location && locationLabel(item.location)}</Field>
          <Field label="Custodian">{item.custodian_user?.full_name ?? item.custodian_name}</Field>
        </dl>
      </Section>

      <Section title="Purchase and warranty">
        <dl className={GRID}>
          <Field label="Date of manufacture">
            {item.manufacture_date && formatDate(item.manufacture_date)}
          </Field>
          <Field label="Purchase date">{item.purchase_date && formatDate(item.purchase_date)}</Field>
          <Field label="Purchase cost">{item.purchase_cost && formatMoney(item.purchase_cost)}</Field>
          <Field label="Supplier / vendor">{item.supplier}</Field>
          <Field label="PO / invoice number">{item.po_invoice_number}</Field>
          <Field label="Funding source">{item.funding_source}</Field>
          <Field label="Warranty expiry">
            {item.warranty_expiry && formatDate(item.warranty_expiry)}
          </Field>
        </dl>
      </Section>

      {item.notes && (
        <Section title="Notes">
          <p className="text-sm whitespace-pre-wrap text-neutral-900">{item.notes}</p>
        </Section>
      )}

      <HistoryTabs item={item} />
    </div>
  )
}
