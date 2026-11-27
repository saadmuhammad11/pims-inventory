import { type ReactNode, useRef, useState } from 'react'
import { Link } from 'react-router'

import { AuthImage } from '@/components/AuthImage'
import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, SelectField, TextAreaField, TextField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { canRate } from '@/features/conditionRatings/api'
import {
  deletePhoto,
  uploadPhotos,
  useCreateItem,
  useDuplicateCheck,
} from '@/features/items/api'
import { CustomFieldInput } from '@/features/items/CustomFieldInput'
import { DuplicateWarning } from '@/features/items/DuplicateWarning'
import {
  aiSummary,
  aiValueFor,
  applySuggestions,
  customFieldValues,
  detailProblems,
  type Draft,
  detailLabel,
  emptyDraft,
  isRequiredDetail,
  REQUIRE_LOCATION,
  type TextFieldName,
  toPayload,
} from '@/features/items/draft'
import {
  CONDITION_RUBRIC,
  conditionBand,
  formatDate,
  OPEN_STATUSES,
  STATUS_LABELS,
} from '@/features/items/format'
import { type Extraction, type ExtractionState, useExtraction } from '@/features/items/extraction'
import { PrintStickers } from '@/features/items/PrintStickers'
import { ListTextField } from '@/features/lists/ListTextField'
import type { ItemSaved, ItemStatus, PhotoKind } from '@/features/items/types'
import {
  type Category,
  locationLabel,
  useCategories,
  useDepartments,
  useLocations,
} from '@/features/reference/api'
import { errorMessage, errorMessages, newRequestKey } from '@/lib/api/client'
import { useDebounced } from '@/lib/hooks/useDebounced'
import { msg, useTr } from '@/lib/i18n/tr'

// The photo step is hidden (the owner, 2026-11-24): items are registered
// without photos, and photos are added afterwards on the item's page ("Add
// photos"). AI auto-fill reads photos, so it does not run while this is off.
// Set to true to bring the step (and auto-fill) back - nothing else changes.
export const SHOW_PHOTO_STEP = false

const ALL_STEPS = [
  { key: 'category', label: msg('Category') },
  { key: 'photos', label: msg('Photos') },
  { key: 'details', label: msg('Details') },
  { key: 'condition', label: msg('Condition') },
  { key: 'review', label: msg('Review') },
] as const
type StepKey = (typeof ALL_STEPS)[number]['key']
// Condition is rated by the category's experts (and administrators) only:
// for anyone else there is no Condition step - the experts are asked instead.
const stepsFor = (rater: boolean) =>
  ALL_STEPS.filter(
    (s) => (SHOW_PHOTO_STEP || s.key !== 'photos') && (rater || s.key !== 'condition'),
  )
type SetDraft = (update: (draft: Draft) => Draft) => void

// --- shared bits ---------------------------------------------------------------

function Card({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <section className="rounded-xl border border-neutral-200 bg-white p-4 sm:p-5">
      {title && <h2 className="mb-3 text-sm font-semibold text-neutral-900">{title}</h2>}
      {children}
    </section>
  )
}

/** Marks a field whose value came from AI; amber when it needs a careful check. */
function AiBadge({ confidence, threshold }: { confidence: number | undefined; threshold: number }) {
  const { tr } = useTr()
  if (confidence === undefined) return null
  const low = confidence < threshold
  const percent = Math.round(confidence * 100)
  return (
    <span
      className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
        low ? 'bg-warning-200 text-warning-900' : 'bg-ai-100 text-ai-700'
      }`}
      title={
        low
          ? tr('Filled in by AI, but it is not sure ({percent}%). Check this against the item.', {
              percent,
            })
          : tr('Filled in by AI ({percent}% confident). You can change it.', { percent })
      }
    >
      {low ? tr('AI · check') : 'AI'}
    </span>
  )
}

const STAGE_TEXT = { ocr: msg('Reading the label…'), vision: msg('Looking at the photos…') }

function AiBanner({
  state,
  summary,
  onRun,
}: {
  state: ExtractionState
  /** Fields currently holding an AI value; omit where there is no form (category step). */
  summary?: { filled: number; low: number }
  /** Starts (or re-runs) extraction; undefined when there are no photos to read. */
  onRun?: () => void
}) {
  const { tr } = useTr()
  if (state.phase === 'idle') {
    if (!onRun) return null
    return (
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-ai-200 bg-ai-50 p-3 text-sm text-ai-900">
        <span>{tr('AI can fill in details from your photos.')}</span>
        <Button variant="secondary" onClick={onRun}>
          {tr('Read details from photos')}
        </Button>
      </div>
    )
  }
  if (state.phase === 'running') {
    return (
      <div
        role="status"
        className="flex items-center gap-3 rounded-xl border border-ai-200 bg-ai-50 p-3 text-sm text-ai-900"
      >
        <span
          className="size-4 shrink-0 animate-spin rounded-full border-2 border-ai-300 border-t-ai-700"
          aria-hidden="true"
        />
        <span>
          <strong className="font-semibold">
            {state.stage ? tr(STAGE_TEXT[state.stage]) : tr('AI is reading the photos…')}
          </strong>{' '}
          {summary && tr('You can start typing — AI only fills fields you have left empty.')}
        </span>
      </div>
    )
  }
  if (state.phase === 'stopped') {
    // "Not set up" is not a problem the user can act on: keep it quiet.
    const quiet = state.reason === 'unavailable'
    return (
      <div
        role="status"
        className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3 text-sm ${
          quiet
            ? 'border-neutral-200 bg-neutral-50 text-neutral-600'
            : 'border-warning-300 bg-warning-50 text-warning-900'
        }`}
      >
        {/* Ours are translated; a message from the server is shown as it came. */}
        <span>{tr(state.message)}</span>
        {!quiet && onRun && (
          <Button variant="secondary" onClick={onRun}>
            {tr('Try again')}
          </Button>
        )}
      </div>
    )
  }
  return (
    <div
      role="status"
      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-ai-200 bg-ai-50 p-3 text-sm text-ai-900"
    >
      <span>
        {!summary ? (
          tr('AI has looked at the photos.')
        ) : summary.filled === 0 ? (
          tr('AI could not read any details from these photos. Please fill them in.')
        ) : (
          <>
            <strong className="font-semibold">
              {summary.filled === 1
                ? tr('AI filled in 1 field.')
                : tr('AI filled in {count} fields.', { count: summary.filled })}
            </strong>{' '}
            {summary.low === 1
              ? `${tr('1 highlighted in amber needs a careful check.')} `
              : summary.low > 1
                ? `${tr('{count} highlighted in amber need a careful check.', { count: summary.low })} `
                : ''}
            {tr('Check them against the item — you can change any of them.')}
          </>
        )}
      </span>
      {onRun && (
        <Button variant="secondary" onClick={onRun}>
          {tr('Re-run')}
        </Button>
      )}
    </div>
  )
}

// --- step 1: category ------------------------------------------------------------

function CategoryStep({
  categories,
  selected,
  suggested,
  onSelect,
  onPhotosFirst,
}: {
  categories: Category[]
  selected: number | null
  suggested: Extraction['suggested_category']
  onSelect: (id: number) => void
  /** Offered until a category is chosen: take photos and let AI suggest one. */
  onPhotosFirst?: () => void
}) {
  const { tr } = useTr()
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {onPhotosFirst && (
        <button
          type="button"
          onClick={onPhotosFirst}
          className="rounded-xl border border-dashed border-ai-300 bg-ai-50 p-4 text-start sm:col-span-2"
        >
          <div className="font-medium text-ai-900">{tr('Not sure? Take photos first')}</div>
          <div className="mt-1 text-sm text-ai-800">
            {tr('AI will suggest a category from them.')}
          </div>
        </button>
      )}
      {categories.map((category) => (
        <button
          key={category.id}
          type="button"
          onClick={() => onSelect(category.id)}
          aria-pressed={selected === category.id}
          className={`rounded-xl border p-4 text-start transition-colors ${
            selected === category.id
              ? 'border-secondary-600 bg-secondary-50 ring-1 ring-secondary-600'
              : 'border-neutral-200 bg-white hover:border-neutral-300'
          }`}
        >
          <div className="flex items-center justify-between gap-2 font-medium text-neutral-900">
            {category.name}
            {suggested?.category_id === category.id && (
              <span className="shrink-0 rounded bg-ai-100 px-1.5 py-0.5 text-[10px] font-semibold text-ai-700">
                {tr('AI suggestion')} · {Math.round(suggested.confidence * 100)}%
              </span>
            )}
          </div>
          {category.description && (
            <div className="mt-1 text-sm text-neutral-600">{category.description}</div>
          )}
        </button>
      ))}
    </div>
  )
}

// --- step 2: photos ----------------------------------------------------------------

const PHOTO_SLOTS: { kind: PhotoKind; title: string; hint: string }[] = [
  {
    kind: 'product',
    title: msg('Full item photo'),
    hint: msg('The whole item, clearly visible. Add more angles if useful.'),
  },
  {
    kind: 'label',
    title: msg('Label / serial plate photo'),
    hint: msg('A close-up of the sticker or plate showing the make, model and serial number.'),
  },
]

function PhotoSlot({
  slot,
  draft,
  setDraft,
}: {
  slot: (typeof PHOTO_SLOTS)[number]
  draft: Draft
  setDraft: SetDraft
}) {
  const { tr } = useTr()
  const cameraInput = useRef<HTMLInputElement>(null)
  const galleryInput = useRef<HTMLInputElement>(null)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const photos = draft.photos.filter((photo) => photo.kind === slot.kind)

  async function onFiles(input: HTMLInputElement) {
    const files = Array.from(input.files ?? [])
    input.value = '' // allow picking the same file again
    if (files.length === 0) return
    setError(null)
    setUploading(true)
    try {
      const uploaded = await uploadPhotos(files, slot.kind)
      setDraft((current) => ({ ...current, photos: [...current.photos, ...uploaded] }))
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setUploading(false)
    }
  }

  function remove(id: number) {
    setDraft((current) => ({
      ...current,
      photos: current.photos.filter((photo) => photo.id !== id),
    }))
    void deletePhoto(id).catch(() => undefined) // already gone from the form either way
  }

  return (
    <Card title={tr(slot.title)}>
      <p className="-mt-2 mb-3 text-sm text-neutral-600">{tr(slot.hint)}</p>

      {photos.length > 0 && (
        <ul className="mb-3 flex flex-wrap gap-3">
          {photos.map((photo) => (
            <li key={photo.id} className="relative">
              <AuthImage
                path={`/photos/${photo.id}/thumbnail`}
                alt={tr(slot.title)}
                className="size-24 rounded-lg object-cover"
              />
              <button
                type="button"
                onClick={() => remove(photo.id)}
                aria-label={tr('Remove photo')}
                className="absolute -end-2 -top-2 flex size-7 items-center justify-center rounded-full bg-neutral-900 text-sm text-white shadow"
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      )}

      {/* capture="environment" opens the rear camera directly on phones. */}
      <input
        ref={cameraInput}
        type="file"
        accept="image/*"
        capture="environment"
        className="hidden"
        onChange={(e) => void onFiles(e.target)}
      />
      <input
        ref={galleryInput}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        multiple
        className="hidden"
        onChange={(e) => void onFiles(e.target)}
      />
      <div className="flex flex-col gap-2 sm:flex-row">
        <Button disabled={uploading} onClick={() => cameraInput.current?.click()}>
          {uploading
            ? tr('Uploading…')
            : photos.length
              ? tr('Take another photo')
              : tr('Take photo')}
        </Button>
        <Button
          variant="secondary"
          disabled={uploading}
          onClick={() => galleryInput.current?.click()}
        >
          {tr('Choose from files')}
        </Button>
      </div>
      <div className="mt-3">
        <ErrorNote>{error}</ErrorNote>
      </div>
    </Card>
  )
}

// --- step 3: details ---------------------------------------------------------------

function DetailsStep({
  draft,
  setDraft,
  category,
  threshold,
}: {
  draft: Draft
  setDraft: SetDraft
  category: Category
  /** AI values below this confidence are highlighted. */
  threshold: number
}) {
  const { tr } = useTr()
  const { data: departments } = useDepartments()
  const { data: locations } = useLocations(draft.departmentId ? Number(draft.departmentId) : null)
  const duplicates = useDuplicateCheck(
    useDebounced(draft.manufacturer, 400),
    useDebounced(draft.serial_number, 400),
  )

  // Badge + highlight for a field that still holds the value AI gave it.
  const aiMark = (key: string) => {
    const entry = aiValueFor(draft, key)
    return {
      labelExtra: <AiBadge confidence={entry?.confidence} threshold={threshold} />,
      highlight: entry !== null && entry.confidence < threshold,
    }
  }
  const text = (field: TextFieldName) => ({
    value: draft[field],
    ...aiMark(field),
    onChange: (e: { target: { value: string } }) =>
      setDraft((current) => ({ ...current, [field]: e.target.value })),
  })

  return (
    <div className="space-y-4">
      <Card title={tr('Identification')}>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <ListTextField
              kind="item_name"
              categoryId={category.id}
              label={`${tr('Item name')} *`}
              placeholder={tr('e.g. Patient monitor, Office chair')}
              hint={tr('Choose from the list, or type another name.')}
              required
              {...text('name')}
            />
          </div>
          <ListTextField
            kind="manufacturer"
            label={detailLabel('manufacturer', tr('Make (manufacturer)'))}
            required={isRequiredDetail('manufacturer')}
            {...text('manufacturer')}
          />
          <TextField
            label={detailLabel('model', tr('Model'))}
            required={isRequiredDetail('model')}
            {...text('model')}
          />
          <div className="sm:col-span-2">
            <TextField
              label={detailLabel('manufacture_date', tr('Date of manufacture'))}
              type="date"
              required={isRequiredDetail('manufacture_date')}
              hint={tr('From the label or serial plate. If it shows only a month, choose the 1st.')}
              {...text('manufacture_date')}
            />
          </div>
          <div className="sm:col-span-2">
            <TextField
              label={tr('Serial number')}
              autoCapitalize="characters"
              autoCorrect="off"
              spellCheck={false}
              hint={tr('Leave empty if the item has none (e.g. furniture).')}
              {...text('serial_number')}
            />
          </div>
          <div className="sm:col-span-2">
            <DuplicateWarning duplicates={duplicates.data} />
          </div>
          <div className="sm:col-span-2">
            <TextAreaField label={tr('Description')} {...text('description')} />
          </div>
        </div>
      </Card>

      {category.fields.length > 0 && (
        <Card title={tr('{category} details', { category: category.name })}>
          <div className="grid gap-4 sm:grid-cols-2">
            {category.fields.map((field) => (
              <CustomFieldInput
                key={field.key}
                field={field}
                value={draft.custom[field.key]}
                {...aiMark(`custom.${field.key}`)}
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
      )}

      <Card title={tr('Where it is')}>
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField
            label={`${tr('Department')} *`}
            value={draft.departmentId}
            onChange={(e) =>
              setDraft((current) => ({
                ...current,
                departmentId: e.target.value,
                locationId: '',
              }))
            }
          >
            <option value="">{tr('Select…')}</option>
            {departments?.map((department) => (
              <option key={department.id} value={department.id}>
                {department.name}
              </option>
            ))}
          </SelectField>
          <SelectField
            label={REQUIRE_LOCATION ? `${tr('Location')} *` : tr('Location')}
            value={draft.locationId}
            disabled={!draft.departmentId}
            onChange={(e) => setDraft((current) => ({ ...current, locationId: e.target.value }))}
          >
            <option value="">{tr('Not specified')}</option>
            {locations?.map((location) => (
              <option key={location.id} value={location.id}>
                {locationLabel(location)}
              </option>
            ))}
          </SelectField>
          <TextField
            label={tr('Custodian')}
            hint={tr('The person responsible for this item.')}
            {...text('custodian_name')}
          />
          <SelectField
            label={tr('Status')}
            value={draft.status}
            onChange={(e) =>
              setDraft((current) => ({ ...current, status: e.target.value as ItemStatus }))
            }
          >
            {OPEN_STATUSES.map((status) => (
              <option key={status} value={status}>
                {tr(STATUS_LABELS[status])}
              </option>
            ))}
          </SelectField>
        </div>
      </Card>

      <details open className="rounded-xl border border-neutral-200 bg-white p-4 sm:p-5">
        <summary className="cursor-pointer text-sm font-semibold text-neutral-900">
          {tr('Purchase and warranty')}
        </summary>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <TextField
            label={detailLabel('purchase_date', tr('Purchase date'))}
            type="date"
            required={isRequiredDetail('purchase_date')}
            {...text('purchase_date')}
          />
          <TextField
            label={detailLabel('purchase_cost', tr('Purchase price (PKR)'))}
            type="number"
            min="0"
            step="0.01"
            inputMode="decimal"
            required={isRequiredDetail('purchase_cost')}
            {...text('purchase_cost')}
          />
          <ListTextField
            kind="supplier"
            label={detailLabel('supplier', tr('Supplier / vendor'))}
            {...text('supplier')}
          />
          <TextField label={tr('PO or invoice number')} {...text('po_invoice_number')} />
          <ListTextField
            kind="funding_source"
            label={detailLabel('funding_source', tr('Funding source / budget head'))}
            {...text('funding_source')}
          />
          <TextField label={tr('Warranty expiry')} type="date" {...text('warranty_expiry')} />
        </div>
      </details>

      <Card>
        <TextAreaField label={tr('Notes')} {...text('notes')} />
      </Card>
    </div>
  )
}

// --- step 4: condition ---------------------------------------------------------------

function ConditionStep({ draft, setDraft }: { draft: Draft; setDraft: SetDraft }) {
  const { tr } = useTr()
  const selectedBand = draft.condition === null ? null : conditionBand(draft.condition)
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Card title={tr('Condition rating')}>
        <div
          className="grid grid-cols-5 gap-2"
          role="radiogroup"
          aria-label={tr('Condition rating')}
        >
          {Array.from({ length: 10 }, (_, index) => 10 - index).map((rating) => {
            const selected = draft.condition === rating
            return (
              <button
                key={rating}
                type="button"
                role="radio"
                aria-checked={selected}
                onClick={() => setDraft((current) => ({ ...current, condition: rating }))}
                className={`h-12 rounded-lg border text-base font-semibold transition-colors ${
                  selected
                    ? `${conditionBand(rating).style} border-transparent text-white`
                    : 'border-neutral-300 bg-white text-neutral-700 hover:bg-neutral-50'
                }`}
              >
                {rating}
              </button>
            )
          })}
        </div>
        <p className="mt-3 text-sm text-neutral-600" aria-live="polite">
          {draft.condition === null
            ? tr('Choose a rating from 1 to 10.')
            : `${draft.condition}/10 — ${tr(selectedBand!.description)}`}
        </p>
      </Card>

      <Card title={tr('How to rate')}>
        <ul className="space-y-2">
          {CONDITION_RUBRIC.map((band) => (
            <li
              key={band.label}
              className={`flex items-center gap-3 rounded-lg p-2 text-sm ${
                band === selectedBand ? 'bg-neutral-100 font-medium' : ''
              }`}
            >
              <span
                className={`w-12 shrink-0 rounded-md py-1 text-center text-xs font-semibold text-white ${band.style}`}
              >
                {band.label}
              </span>
              <span className="text-neutral-700">{tr(band.description)}</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}

// --- step 5: review -------------------------------------------------------------------

function Row({ label, value }: { label: string; value: ReactNode }) {
  if (value === null || value === undefined || value === '') return null
  return (
    <div className="flex justify-between gap-4 py-1.5 text-sm">
      <dt className="shrink-0 text-neutral-500">{label}</dt>
      <dd className="text-end font-medium break-words text-neutral-900">{value}</dd>
    </div>
  )
}

function ReviewStep({
  draft,
  category,
  rater,
}: {
  draft: Draft
  category: Category
  rater: boolean
}) {
  const { tr, locale } = useTr()
  const { data: departments } = useDepartments()
  const { data: locations } = useLocations(draft.departmentId ? Number(draft.departmentId) : null)
  const duplicates = useDuplicateCheck(draft.manufacturer, draft.serial_number)
  const department = departments?.find((d) => String(d.id) === draft.departmentId)
  const location = locations?.find((l) => String(l.id) === draft.locationId)
  const custom = customFieldValues(draft, category)

  return (
    <div className="space-y-4">
      <DuplicateWarning duplicates={duplicates.data} />
      {SHOW_PHOTO_STEP && draft.photos.length === 0 && (
        <p className="rounded-lg bg-warning-50 px-3 py-2 text-sm text-warning-900">
          {tr('No photos added. You can save without them, but photos make audits much easier.')}
        </p>
      )}

      {draft.photos.length > 0 && (
        <Card title={tr('Photos')}>
          <ul className="flex flex-wrap gap-3">
            {draft.photos.map((photo) => (
              <li key={photo.id}>
                <AuthImage
                  path={`/photos/${photo.id}/thumbnail`}
                  alt={photo.kind === 'label' ? tr('Label photo') : tr('Item photo')}
                  className="size-20 rounded-lg object-cover"
                />
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card title={tr('Item')}>
        <dl className="divide-y divide-neutral-100">
          <Row label={tr('Category')} value={category.name} />
          <Row label={tr('Name')} value={draft.name} />
          <Row label={tr('Manufacturer')} value={draft.manufacturer} />
          <Row label={tr('Model')} value={draft.model} />
          <Row
            label={tr('Date of manufacture')}
            value={draft.manufacture_date && formatDate(draft.manufacture_date, locale)}
          />
          <Row label={tr('Serial number')} value={draft.serial_number} />
          <Row label={tr('Description')} value={draft.description} />
          <Row
            label={tr('Condition')}
            value={
              rater
                ? draft.condition &&
                  `${draft.condition}/10 — ${tr(conditionBand(draft.condition).description)}`
                : tr('Rated by an expert of this category after saving')
            }
          />
          {category.fields.map((field) => (
            <Row
              key={field.key}
              label={field.label}
              value={
                custom[field.key] === undefined
                  ? null
                  : typeof custom[field.key] === 'boolean'
                    ? custom[field.key]
                      ? tr('Yes')
                      : tr('No')
                    : field.field_type === 'date'
                      ? formatDate(String(custom[field.key]), locale)
                      : String(custom[field.key])
              }
            />
          ))}
        </dl>
      </Card>

      <Card title={tr('Location and purchase')}>
        <dl className="divide-y divide-neutral-100">
          <Row label={tr('Department')} value={department?.name} />
          <Row label={tr('Location')} value={location && locationLabel(location)} />
          <Row label={tr('Custodian')} value={draft.custodian_name} />
          <Row label={tr('Status')} value={tr(STATUS_LABELS[draft.status])} />
          <Row label={tr('Purchase date')} 
            value={draft.purchase_date && formatDate(draft.purchase_date, locale)}
          />
          <Row label={tr('Purchase price')} value={draft.purchase_cost && `PKR ${draft.purchase_cost}`} />
          <Row label={tr('Supplier')} value={draft.supplier} />
          <Row label={tr('PO / invoice')} value={draft.po_invoice_number} />
          <Row label={tr('Funding source')} value={draft.funding_source} />
          <Row label={tr('Warranty expiry')} 
            value={draft.warranty_expiry && formatDate(draft.warranty_expiry, locale)}
          />
          <Row label={tr('Notes')} value={draft.notes} />
        </dl>
      </Card>
    </div>
  )
}

// --- done -----------------------------------------------------------------------------

function SavedView({ item, onAddAnother }: { item: ItemSaved; onAddAnother: () => void }) {
  const { tr } = useTr()
  return (
    <div className="mx-auto max-w-md space-y-4 text-center">
      <div className="rounded-2xl border border-neutral-200 bg-white p-6">
        <p className="text-sm font-medium text-success-700">{tr('Item saved')}</p>
        <p
          dir="ltr"
          className="mt-2 font-mono text-2xl font-bold tracking-tight break-all text-neutral-900"
        >
          {item.asset_id}
        </p>
        <p className="mt-1 text-sm text-neutral-600">
          {item.name} · {item.department.name}
        </p>
        <AuthImage
          path={`/items/${item.id}/qr`}
          alt={tr('QR code for {id}', { id: item.asset_id })}
          className="mx-auto mt-4 size-48"
        />
        <p className="mt-2 text-xs text-neutral-500">
          {tr('Print the sticker and fix it to the item where it can be scanned.')}
        </p>
      </div>

      {item.duplicate_warnings.length > 0 && (
        <div className="text-start">
          <DuplicateWarning duplicates={item.duplicate_warnings} />
        </div>
      )}

      <div className="flex flex-col gap-2">
        <PrintStickers itemIds={[item.id]} variant="primary" />
        <Button variant="secondary" onClick={onAddAnother}>
          {tr('Add another item')}
        </Button>
        <Link
          to={`/inventory/${item.id}`}
          className="py-2 text-sm font-medium text-primary-600 hover:underline"
        >
          {tr('View item')}
        </Link>
      </div>
    </div>
  )
}

// --- the wizard -------------------------------------------------------------------------

export function AddItemPage() {
  const { user } = useAuth()
  const { tr } = useTr()
  const { data: categories, isPending, isError, error } = useCategories()
  const createItem = useCreateItem()
  const [step, setStep] = useState(0)
  const [draft, setDraftState] = useState<Draft>(() => emptyDraft(user?.department?.id ?? null))
  const [problems, setProblems] = useState<string[]>([])
  const [saved, setSaved] = useState<ItemSaved | null>(null)
  const attempt = useRef<{ signature: string; requestKey: string } | null>(null)

  // --- AI auto-fill -----------------------------------------------------------
  // The extraction whose suggestions are in the form; sent with the item so the
  // server can record what AI suggested and what the user changed.
  const [aiExtractionId, setAiExtractionId] = useState<number | null>(null)
  const [suggestedCategory, setSuggestedCategory] =
    useState<Extraction['suggested_category']>(null)
  const [threshold, setThreshold] = useState(0.7)
  // "<category>:<photo ids>" of the last run, so unchanged photos are not re-read.
  const lastRun = useRef('')
  const categoriesRef = useRef(categories)
  categoriesRef.current = categories

  const extraction = useExtraction((result) => {
    setThreshold(result.low_confidence_threshold)
    if (result.category_id === null) {
      // A run without a category only exists to suggest one.
      setSuggestedCategory(result.suggested_category)
      return
    }
    const resultCategory = categoriesRef.current?.find((c) => c.id === result.category_id)
    if (!resultCategory) return
    setAiExtractionId(result.id)
    // Results arrive while the user may already be typing: merge, never replace.
    setDraftState((current) =>
      current.categoryId === result.category_id
        ? applySuggestions(current, resultCategory, result.fields)
        : current,
    )
  })

  function runAi(categoryId: number | null, { force = false } = {}) {
    const photoIds = draft.photos.map((photo) => photo.id)
    if (photoIds.length === 0) return
    const key = `${categoryId}:${photoIds.join(',')}`
    if (!force && lastRun.current === key) return
    lastRun.current = key
    void extraction.start(categoryId, photoIds)
  }

  const setDraft: SetDraft = (update) => setDraftState(update)
  const category = categories?.find((candidate) => candidate.id === draft.categoryId) ?? null
  const { can } = useAuth()
  const rater = category !== null && canRate(user, can, category.id)
  const STEPS = stepsFor(rater)
  const stepIndex = (key: StepKey) => STEPS.findIndex((s) => s.key === key)

  function goTo(next: number) {
    setProblems([])
    setStep(next)
    window.scrollTo({ top: 0 })
    document.querySelector('main')?.scrollTo({ top: 0 })
  }

  function reset() {
    setSaved(null)
    attempt.current = null
    createItem.reset()
    extraction.reset()
    lastRun.current = ''
    setAiExtractionId(null)
    setSuggestedCategory(null)
    setDraftState(emptyDraft(user?.department?.id ?? null))
    goTo(0)
  }

  function chooseCategory(id: number) {
    if (draft.categoryId !== id) {
      // Custom fields (and AI values for them) belong to the category.
      setAiExtractionId(null)
      setDraftState((current) => ({
        ...current,
        categoryId: id,
        custom: {},
        ai: Object.fromEntries(
          Object.entries(current.ai).filter(([key]) => !key.startsWith('custom.')),
        ),
      }))
    }
    if (draft.photos.length > 0 || !SHOW_PHOTO_STEP) {
      // Photos were taken first (or there is no photo step): read any photos
      // for this category and go to the form.
      runAi(id)
      goTo(stepIndex('details'))
    } else {
      goTo(stepIndex('photos'))
    }
  }

  const current: StepKey = STEPS[step].key

  function next() {
    if (current === 'photos') {
      if (!category) {
        // Photos-first: ask AI which category this is, then back to choose it.
        if (draft.photos.length === 0) {
          setProblems([
            tr('Add a photo so AI can suggest a category, or go back and choose one.'),
          ])
          return
        }
        runAi(null)
        goTo(stepIndex('category'))
        return
      }
      // Extraction runs in the background; the form opens straight away and
      // fills in as results arrive.
      runAi(category.id)
    }
    if (!category) {
      setProblems([tr('Choose a category to continue.')])
      return
    }
    if (current === 'details') {
      const found = detailProblems(draft, category, tr)
      if (found.length) {
        setProblems(found)
        return
      }
    }
    if (current === 'condition' && draft.condition === null) {
      setProblems([tr('Choose a condition rating to continue.')])
      return
    }
    goTo(step + 1)
  }

  function save() {
    if (!category) return
    setProblems([])
    const body = {
      ...toPayload(draft, category, aiExtractionId),
      // Only someone who may rate this category sends a rating.
      condition_rating: rater ? draft.condition : null,
    }
    // Saving the same form again (double tap, or a retry after the connection
    // dropped) reuses the key, so the item is registered once. Any change to
    // the form is a new request and gets a new key.
    const signature = JSON.stringify(body)
    if (attempt.current?.signature !== signature) {
      attempt.current = { signature, requestKey: newRequestKey() }
    }
    createItem.mutate({ body, requestKey: attempt.current.requestKey }, {
      onSuccess: (item) => {
        setSaved(item)
        window.scrollTo({ top: 0 })
        document.querySelector('main')?.scrollTo({ top: 0 })
      },
      onError: (e) => setProblems(errorMessages(e)),
    })
  }

  if (saved) {
    return (
      <>
        <PageHeader title={tr('Add item')} />
        <SavedView item={saved} onAddAnother={reset} />
      </>
    )
  }

  const isLast = step === STEPS.length - 1

  return (
    <div className="pb-24 sm:pb-0">
      <PageHeader title={tr('Add item')} />

      <div className="mb-5">
        <div className="mb-2 flex items-baseline justify-between text-sm">
          <span className="font-semibold text-neutral-900">{tr(STEPS[step].label)}</span>
          <span className="text-neutral-500">
            {tr('Step {step} of {steps}', { step: step + 1, steps: STEPS.length })}
            {category && step > 0 && ` · ${category.name}`}
          </span>
        </div>
        <div
          className="flex gap-1.5"
          role="progressbar"
          aria-valuemin={1}
          aria-valuemax={STEPS.length}
          aria-valuenow={step + 1}
        >
          {STEPS.map(({ key }, index) => (
            <div
              key={key}
              className={`h-1.5 flex-1 rounded-full ${index <= step ? 'bg-secondary-600' : 'bg-neutral-200'}`}
            />
          ))}
        </div>
      </div>

      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}

      {categories && current === 'category' && (
        <div className="space-y-4">
          {!category && draft.photos.length > 0 && (
            <AiBanner state={extraction.state} onRun={() => runAi(null, { force: true })} />
          )}
          <CategoryStep
            categories={categories}
            selected={draft.categoryId}
            suggested={category ? null : suggestedCategory}
            onSelect={chooseCategory}
            onPhotosFirst={
              !SHOW_PHOTO_STEP || category || draft.photos.length > 0
                ? undefined
                : () => goTo(stepIndex('photos'))
            }
          />
        </div>
      )}
      {categories && current === 'photos' && (
        <div className="space-y-4">
          {PHOTO_SLOTS.map((slot) => (
            <PhotoSlot key={slot.kind} slot={slot} draft={draft} setDraft={setDraft} />
          ))}
        </div>
      )}
      {category && current === 'details' && (
        <div className="space-y-4">
          <AiBanner
            state={extraction.state}
            summary={aiSummary(draft, threshold)}
            onRun={
              draft.photos.length > 0 ? () => runAi(category.id, { force: true }) : undefined
            }
          />
          <DetailsStep draft={draft} setDraft={setDraft} category={category} threshold={threshold} />
        </div>
      )}
      {category && current === 'condition' && <ConditionStep draft={draft} setDraft={setDraft} />}
      {category && current === 'review' && (
        <ReviewStep draft={draft} category={category} rater={rater} />
      )}

      {problems.length > 0 && (
        <div role="alert" className="mt-4 rounded-lg bg-danger-50 px-3 py-2 text-sm text-danger-700">
          <ul className="list-inside list-disc">
            {problems.map((problem) => (
              <li key={problem}>{problem}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Pinned to the bottom of the screen on phones so it is always in reach. */}
      <div className="fixed inset-x-0 bottom-0 z-10 flex gap-3 border-t border-neutral-200 bg-white p-3 sm:static sm:mt-6 sm:justify-between sm:border-0 sm:bg-transparent sm:p-0">
        <Button
          variant="secondary"
          className="flex-1 sm:flex-none"
          disabled={step === 0 || createItem.isPending}
          onClick={() => goTo(step - 1)}
        >
          {tr('Back')}
        </Button>
        {isLast ? (
          <Button className="flex-1 sm:flex-none" disabled={createItem.isPending} onClick={save}>
            {createItem.isPending ? tr('Saving…') : tr('Save item')}
          </Button>
        ) : (
          <Button
            className="flex-1 sm:flex-none"
            disabled={step === 0 && !category}
            onClick={next}
          >
            {current === 'photos' && !category
              ? tr('Suggest category')
              : current === 'photos' && draft.photos.length === 0
                ? tr('Skip photos')
                : tr('Next')}
          </Button>
        )}
      </div>
    </div>
  )
}
