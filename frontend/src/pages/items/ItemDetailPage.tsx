import { type ReactNode, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router'

import { AuthImage } from '@/components/AuthImage'
import { Button, ErrorNote, Modal, TextAreaField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import {
  useAddPhotos,
  useDeleteItem,
  useItem,
  useLockItem,
  useRestoreItem,
} from '@/features/items/api'
import { DuplicateWarning } from '@/features/items/DuplicateWarning'
import { conditionBand, formatDate, formatMoney } from '@/features/items/format'
import { itemActions } from '@/features/items/permissions'
import { PrintStickers } from '@/features/items/PrintStickers'
import { StatusBadge } from '@/features/items/StatusBadge'
import type { ChangeRequest, ItemDetail } from '@/features/items/types'
import type { SavedNotice } from '@/pages/items/EditItemPage'
import { RepairDialog, StatusDialog, TransferDialog } from '@/features/lifecycle/dialogs'
import { ItemPmSection, PmRecordsTimeline } from '@/features/pm/components'
import { useItemPm } from '@/features/pm/api'
import { CONTRACT_TYPE_LABELS, useItemContracts } from '@/features/contracts/api'
import { ContractStatusPill } from '@/pages/admin/ContractsPage'
import { PendingRequests } from '@/features/lifecycle/PendingRequests'
import {
  AuditTimeline,
  RepairsTimeline,
  StatusTimeline,
  TransfersTimeline,
} from '@/features/lifecycle/Timelines'
import { locationLabel, useCategories } from '@/features/reference/api'
import { ApiError, errorMessage } from '@/lib/api/client'
import { msg, type Tr, useTr } from '@/lib/i18n/tr'

/** Who to call: the contracts covering this item (shown only if there are any). */
function ServiceContracts({ item }: { item: ItemDetail }) {
  const { tr, locale } = useTr()
  const { can } = useAuth()
  const contracts = useItemContracts(item.id)
  if (!contracts.data?.length) return null
  return (
    <Section title={tr('Service contracts')}>
      <ul className="divide-y divide-neutral-100">
        {contracts.data.map((contract) => (
          <li key={contract.id} className="py-2 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              {can('contracts:manage') ? (
                <Link
                  to={`/admin/contracts/${contract.id}`}
                  className="font-medium text-primary-700 hover:underline"
                >
                  {contract.vendor}
                </Link>
              ) : (
                <span className="font-medium text-neutral-900">{contract.vendor}</span>
              )}
              <ContractStatusPill status={contract.status} />
            </div>
            <div className="text-xs text-neutral-600">
              {tr(CONTRACT_TYPE_LABELS[contract.contract_type])} ·{' '}
              {tr('ends {date}', { date: formatDate(contract.end_date, locale) })}
              {contract.response_days !== null &&
                ` · ${tr('comes within {days} days', { days: contract.response_days })}`}
              {contract.pm_included && ` · ${tr('planned maintenance included')}`}
            </div>
          </li>
        ))}
      </ul>
    </Section>
  )
}

/** Shown only when the item's category has maintenance tasks. */
function PlannedMaintenance({ item }: { item: ItemDetail }) {
  const { tr } = useTr()
  const schedule = useItemPm(item.id)
  if (!schedule.data?.length) return null
  return (
    <Section title={tr('Planned maintenance')}>
      <ItemPmSection item={item} />
    </Section>
  )
}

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
  const { user } = useAuth()
  const { tr } = useTr()
  const addPhotos = useAddPhotos(item.id)
  const input = useRef<HTMLInputElement>(null)
  // Same rule as the API (can_add_item_photos): read-only and locked items
  // get no button, except locked ones for administrators.
  if (!user || !itemActions(user, item).addPhotos) return null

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
        {addPhotos.isPending ? tr('Uploading…') : prominent ? tr('Add a photo') : tr('Add photos')}
      </Button>
      {addPhotos.isError && (
        <div className="mt-2 text-start">
          <ErrorNote>{errorMessage(addPhotos.error)}</ErrorNote>
        </div>
      )}
    </div>
  )
}

function Gallery({ item }: { item: ItemDetail }) {
  const { tr } = useTr()
  const [selectedId, setSelectedId] = useState<number | null>(null)
  if (item.photos.length === 0) {
    return (
      <div className="flex aspect-[4/3] flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-neutral-300 p-4 text-sm text-neutral-500">
        <p className="text-center">
          {item.is_imported ? tr('Imported from a register - no photo yet.') : tr('No photos')}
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
        alt={current.kind === 'label' ? tr('Label of {name}', { name: item.name }) : item.name}
        className="aspect-[4/3] w-full rounded-xl bg-neutral-100 object-contain"
      />
      {item.photos.length > 1 && (
        <ul className="mt-2 flex gap-2 overflow-x-auto pb-1">
          {item.photos.map((photo) => (
            <li key={photo.id} className="shrink-0">
              <button
                type="button"
                onClick={() => setSelectedId(photo.id)}
                aria-label={photo.kind === 'label' ? tr('Show label photo') : tr('Show item photo')}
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
  { key: 'repairs', label: msg('Repairs'), Panel: RepairsTimeline },
  { key: 'pm', label: msg('Maintenance done'), Panel: PmRecordsTimeline },
  { key: 'transfers', label: msg('Transfers'), Panel: TransfersTimeline },
  { key: 'status', label: msg('Status history'), Panel: StatusTimeline },
  { key: 'audit', label: msg('Audit history'), Panel: AuditTimeline },
] as const

function HistoryTabs({ item }: { item: ItemDetail }) {
  const { tr } = useTr()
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
            {tr(candidate.label)}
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

type Action = 'status' | 'transfer' | 'repair' | 'delete'

const LINK_BUTTON =
  'inline-flex items-center justify-center rounded-lg border border-neutral-300 bg-white px-4 py-2.5 text-sm font-medium text-neutral-700 hover:bg-neutral-50'

/** Soft delete, after saying plainly what it does and does not do. */
function RestoreDialog({ item, onClose }: { item: ItemDetail; onClose: () => void }) {
  const { tr } = useTr()
  const restore = useRestoreItem(item.id)
  const [reason, setReason] = useState('')
  return (
    <Modal title={tr('Restore this item?')} onClose={onClose}>
      <form
        className="space-y-3 text-sm text-neutral-700"
        onSubmit={(event) => {
          event.preventDefault()
          restore.mutate(reason, { onSuccess: onClose })
        }}
      >
        <p>
          {tr(
            'It comes back exactly as it was: in the inventory, the reports and the alerts. Requests cancelled when it was deleted stay cancelled.',
          )}
        </p>
        <TextAreaField
          label={tr('Reason *')}
          required
          minLength={3}
          maxLength={1000}
          placeholder={tr('e.g. Deleted by mistake')}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        <ErrorNote>{restore.isError && errorMessage(restore.error)}</ErrorNote>
        <div className="flex flex-wrap justify-end gap-2 pt-1">
          <Button variant="secondary" type="button" onClick={onClose}>
            {tr('Cancel')}
          </Button>
          <Button type="submit" disabled={restore.isPending}>
            {restore.isPending ? tr('Restoring…') : tr('Restore item')}
          </Button>
        </div>
      </form>
    </Modal>
  )
}

function DeleteDialog({ item, onClose }: { item: ItemDetail; onClose: () => void }) {
  const { tr } = useTr()
  const navigate = useNavigate()
  const remove = useDeleteItem(item.id)
  return (
    <Modal title={tr('Delete this item?')} onClose={onClose}>
      <div className="space-y-3 text-sm text-neutral-700">
        <p>
          <span className="font-medium text-neutral-900">{item.name}</span>{' '}
          <span dir="ltr" className="font-mono text-neutral-600">
            {item.asset_id}
          </span>
        </p>
        <p>
          {tr(
            'It will disappear from the inventory, the reports and the alerts. Nothing is destroyed: the record, its photos and its history are kept, and administrators can still open it.',
          )}
        </p>
        <p>{tr('An administrator can restore it later, giving a reason.')}</p>
        <ErrorNote>{remove.isError && errorMessage(remove.error)}</ErrorNote>
        <div className="flex flex-wrap justify-end gap-2 pt-1">
          <Button variant="secondary" onClick={onClose}>
            {tr('Cancel')}
          </Button>
          <Button
            variant="danger"
            disabled={remove.isPending}
            onClick={() =>
              remove.mutate(undefined, {
                onSuccess: () => void navigate('/inventory', { replace: true }),
              })
            }
          >
            {remove.isPending ? tr('Deleting…') : tr('Delete item')}
          </Button>
        </div>
      </div>
    </Modal>
  )
}

/** What the signed-in user can do to this item right now. */
function ItemActions({ item }: { item: ItemDetail }) {
  const { can, user } = useAuth()
  const { tr } = useTr()
  const lock = useLockItem(item.id)
  const [open, setOpen] = useState<Action | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [restoring, setRestoring] = useState(false)
  // Lock and delete follow the same rules as the API; for Edit the API's own
  // verdict (`can_edit`) decides, and the mirror only explains a refusal.
  const allowed = user ? itemActions(user, item) : null

  if (item.status === 'disposed' || item.deleted_at) {
    return (
      <div className="rounded-xl border border-neutral-200 bg-neutral-50 p-3 text-sm text-neutral-600">
        <p>
          {item.deleted_at
            ? tr('This record has been deleted. It is kept for reference and cannot be changed.')
            : tr('This item has been disposed. Its record is read-only.')}
        </p>
        {item.deleted_at && can('items:delete') && (
          <>
            <Button variant="secondary" className="mt-3" onClick={() => setRestoring(true)}>
              {tr('Restore item')}
            </Button>
            {restoring && <RestoreDialog item={item} onClose={() => setRestoring(false)} />}
          </>
        )}
      </div>
    )
  }

  const close = () => setOpen(null)
  const onDone = (request: ChangeRequest) =>
    setNotice(
      request.status === 'pending'
        ? tr('Sent for approval. Nothing changes until an administrator approves it.')
        : null,
    )

  return (
    <>
      <div className="flex flex-wrap gap-2">
        {item.can_edit && (
          <Link to={`/inventory/${item.id}/edit`} className={LINK_BUTTON}>
            {tr('Edit')}
          </Link>
        )}
        {can('repairs:log') && (
          <Button variant="secondary" onClick={() => setOpen('repair')}>
            {tr('Log repair')}
          </Button>
        )}
        {can('status:request') && (
          <Button variant="secondary" onClick={() => setOpen('status')}>
            {tr('Change status')}
          </Button>
        )}
        {can('transfers:request') && (
          <Button variant="secondary" onClick={() => setOpen('transfer')}>
            {tr('Transfer')}
          </Button>
        )}
        {allowed?.lock && (
          <Button variant="secondary" disabled={lock.isPending} onClick={() => lock.mutate(true)}>
            {tr('Lock')}
          </Button>
        )}
        {allowed?.unlock && (
          <Button variant="secondary" disabled={lock.isPending} onClick={() => lock.mutate(false)}>
            {tr('Unlock')}
          </Button>
        )}
        {allowed?.remove && (
          <Button
            variant="secondary"
            className="border-danger-200 text-danger-700 hover:bg-danger-50"
            onClick={() => setOpen('delete')}
          >
            {tr('Delete')}
          </Button>
        )}
      </div>
      {!item.can_edit && allowed?.blocked === 'locked' && (
        <p className="rounded-lg bg-neutral-100 px-3 py-2 text-sm text-neutral-700">
          {tr('Locked by an administrator: you can no longer edit this record.')}
        </p>
      )}
      {item.is_locked && can('items:lock') && (
        <p className="text-sm text-neutral-600">
          {tr('Locked: the person who registered it cannot edit it. Administrators still can.')}
        </p>
      )}
      <ErrorNote>{lock.isError && errorMessage(lock.error)}</ErrorNote>
      {notice && (
        <p role="status" className="rounded-lg bg-success-50 px-3 py-2 text-sm text-success-800">
          {notice}
        </p>
      )}
      {open === 'repair' && <RepairDialog item={item} onClose={close} />}
      {open === 'status' && <StatusDialog item={item} onClose={close} onDone={onDone} />}
      {open === 'transfer' && <TransferDialog item={item} onClose={close} onDone={onDone} />}
      {open === 'delete' && <DeleteDialog item={item} onClose={close} />}
    </>
  )
}

function customValue(value: unknown, type: string | undefined, tr: Tr, locale: string): string {
  if (typeof value === 'boolean') return value ? tr('Yes') : tr('No')
  if (type === 'date') return formatDate(String(value), locale)
  return String(value)
}

export function ItemDetailPage() {
  const id = Number(useParams().id)
  const { data: item, isPending, isError, error } = useItem(id)
  const { data: categories } = useCategories()
  const { tr, locale } = useTr()
  // Set by the edit screen when it comes back here after a save.
  const saved = useLocation().state as SavedNotice | null

  if (isPending) return <p className="text-sm text-neutral-500">{tr('Loading…')}</p>
  if (isError) {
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

  const fields = categories?.find((category) => category.id === item.category.id)?.fields ?? []
  const labelled = new Set(fields.map((field) => field.key))
  // Values for fields an admin has since retired are still shown, under their key.
  const retired = Object.keys(item.custom_fields).filter((key) => !labelled.has(key))

  return (
    <div className="space-y-4">
      <div>
        <Link to="/inventory" className="text-sm font-medium text-primary-600 hover:underline">
          <span className="inline-block rtl:-scale-x-100">←</span> {tr('Inventory')}
        </Link>
        <div className="mt-2 flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-2xl font-semibold tracking-tight break-words text-neutral-900">
              {item.name}
            </h1>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <span dir="ltr" className="font-mono text-sm text-neutral-600">
                {item.asset_id}
              </span>
              <StatusBadge status={item.status} />
              {item.is_replacement_candidate && (
                <span
                  className="rounded-full bg-attention-100 px-2 py-0.5 text-xs font-medium text-attention-800"
                  title={tr('{count} repairs recently', { count: item.recent_repair_count })}
                >
                  {tr('Replacement candidate')}
                </span>
              )}
              {item.is_locked && (
                <span className="rounded-full bg-neutral-100 px-2 py-0.5 text-xs font-medium text-neutral-600">
                  {tr('Locked')}
                </span>
              )}
              {item.deleted_at && (
                <span className="rounded-full bg-danger-50 px-2 py-0.5 text-xs font-medium text-danger-700">
                  {tr('Deleted')}
                </span>
              )}
            </div>
          </div>
        </div>
      </div>

      {saved?.saved && (
        <div className="space-y-2">
          <p role="status" className="rounded-lg bg-success-50 px-3 py-2 text-sm text-success-800">
            {tr('Changes saved.')}
          </p>
          <DuplicateWarning
            duplicates={saved.duplicates}
            note={tr('The changes are saved. Check this is not the same item registered twice.')}
          />
        </div>
      )}
      <PendingRequests requests={item.pending_requests} />
      <ItemActions item={item} />

      <div className="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Gallery item={item} />

        <div className="space-y-4">
          <Section title={tr('QR code')}>
            <div className="flex items-center gap-4">
              <AuthImage
                path={`/items/${item.id}/qr`}
                alt={tr('QR code for {id}', { id: item.asset_id })}
                className="size-28 shrink-0"
              />
              <div className="min-w-0 space-y-2">
                <p className="text-xs text-neutral-500">
                  {tr('Scanning this code gives the asset ID.')}
                </p>
                <PrintStickers itemIds={[item.id]} />
              </div>
            </div>
          </Section>

          <Section title={tr('Condition')}>
            {item.condition_rating === null ? (
              <p className="text-sm text-neutral-500">{tr('Not rated')}</p>
            ) : (
              <p className="text-sm text-neutral-900">
                <span dir="ltr">
                  <span className="text-2xl font-semibold">{item.condition_rating}</span>
                  <span className="text-neutral-500">/10</span>
                </span>{' '}
                — {tr(conditionBand(item.condition_rating).description)}
              </p>
            )}
          </Section>

          <Section title={tr('Repairs')}>
            <dl className="grid grid-cols-2 gap-x-6">
              <Field label={tr('Repairs logged')}>
                {item.repair_count}
                {item.open_repair_count > 0 &&
                  ` (${tr('{count} open', { count: item.open_repair_count })})`}
              </Field>
              <Field label={tr('Total repair cost')}>{formatMoney(item.total_repair_cost)}</Field>
            </dl>
            {item.is_replacement_candidate && (
              <p className="mt-1 rounded-lg bg-attention-50 px-3 py-2 text-sm text-attention-900">
                {tr('{count} repairs recently — consider replacing this item.', {
                  count: item.recent_repair_count,
                })}
              </p>
            )}
          </Section>

          <PlannedMaintenance item={item} />

          <ServiceContracts item={item} />
        </div>
      </div>

      <Section title={tr('Item')}>
        <dl className={GRID}>
          <Field label={tr('Category')}>{item.category.name}</Field>
          <Field label={tr('Manufacturer')}>{item.manufacturer}</Field>
          <Field label={tr('Model')}>{item.model}</Field>
          <Field label={tr('Serial number')}>
            {item.serial_number && <span dir="ltr" className="font-mono">
                {item.serial_number}
              </span>}
          </Field>
          <Field label={tr('Registered by')}>{item.created_by.full_name}</Field>
          <Field label={tr('Registered on')}>{formatDate(item.created_at, locale)}</Field>
        </dl>
        {item.description && (
          <dl>
            <Field label={tr('Description')}>{item.description}</Field>
          </dl>
        )}
      </Section>

      {(fields.length > 0 || retired.length > 0) && (
        <Section title={tr('{category} details', { category: item.category.name })}>
          <dl className={GRID}>
            {fields.map((field) => (
              <Field key={field.key} label={field.label}>
                {item.custom_fields[field.key] !== undefined &&
                  customValue(item.custom_fields[field.key], field.field_type, tr, locale)}
              </Field>
            ))}
            {retired.map((key) => (
              <Field key={key} label={key.replaceAll('_', ' ')}>
                {customValue(item.custom_fields[key], undefined, tr, locale)}
              </Field>
            ))}
          </dl>
        </Section>
      )}

      <Section title={tr('Location')}>
        <dl className={GRID}>
          <Field label={tr('Department')}>{item.department.name}</Field>
          <Field label={tr('Location')}>{item.location && locationLabel(item.location)}</Field>
          <Field label={tr('Custodian')}>{item.custodian_user?.full_name ?? item.custodian_name}</Field>
        </dl>
      </Section>

      <Section title={tr('Purchase and warranty')}>
        <dl className={GRID}>
          <Field label={tr('Date of manufacture')}>
            {item.manufacture_date && formatDate(item.manufacture_date, locale)}
          </Field>
          <Field label={tr('Purchase date')}>
            {item.purchase_date && formatDate(item.purchase_date, locale)}
          </Field>
          <Field label={tr('Purchase cost')}>
            {item.purchase_cost && formatMoney(item.purchase_cost)}
          </Field>
          <Field label={tr('Supplier / vendor')}>{item.supplier}</Field>
          <Field label={tr('PO / invoice number')}>{item.po_invoice_number}</Field>
          <Field label={tr('Funding source')}>{item.funding_source}</Field>
          <Field label={tr('Warranty expiry')}>
            {item.warranty_expiry && formatDate(item.warranty_expiry, locale)}
          </Field>
        </dl>
      </Section>

      {item.notes && (
        <Section title={tr('Notes')}>
          <p className="text-sm whitespace-pre-wrap text-neutral-900">{item.notes}</p>
        </Section>
      )}

      <HistoryTabs item={item} />
    </div>
  )
}
