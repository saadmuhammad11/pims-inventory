// The Add Item form's state, and its conversion to the POST /items body.
import type { CustomValue, ItemDetail, ItemStatus, Photo } from '@/features/items/types'
import type { Category } from '@/features/reference/api'
import { msg, type Tr, trNow } from '@/lib/i18n/tr'

export const TEXT_FIELDS = [
  'name',
  'description',
  'manufacturer',
  'model',
  'serial_number',
  'custodian_name',
  'manufacture_date',
  'purchase_date',
  'purchase_cost',
  'supplier',
  'po_invoice_number',
  'funding_source',
  'warranty_expiry',
  'notes',
] as const
export type TextFieldName = (typeof TEXT_FIELDS)[number]

export interface Draft extends Record<TextFieldName, string> {
  categoryId: number | null
  photos: Photo[]
  departmentId: string
  locationId: string
  status: ItemStatus
  condition: number | null
  /** Inputs hold strings; booleans are real booleans. Converted on save. */
  custom: Record<string, string | boolean>
  /**
   * What AI put into the form, by field ("manufacturer" or "custom.<key>").
   * A field counts as AI-filled only while its value still equals this one;
   * once the user edits it, it is theirs.
   */
  ai: Record<string, AiValue>
}

export interface AiValue {
  value: string | boolean
  confidence: number
}

export function emptyDraft(departmentId: number | null = null): Draft {
  return {
    ...(Object.fromEntries(TEXT_FIELDS.map((field) => [field, ''])) as Record<
      TextFieldName,
      string
    >),
    categoryId: null,
    photos: [],
    departmentId: departmentId === null ? '' : String(departmentId),
    locationId: '',
    status: 'in_use',
    condition: null,
    custom: {},
    ai: {},
  }
}

export function customFieldValues(draft: Draft, category: Category): Record<string, CustomValue> {
  const values: Record<string, CustomValue> = {}
  for (const field of category.fields) {
    const raw = draft.custom[field.key]
    if (raw === undefined || raw === '') continue
    if (field.field_type === 'number') {
      const number = Number(raw)
      // Left as a string if unparseable, so the server reports the problem.
      values[field.key] = Number.isFinite(number) ? number : raw
    } else {
      values[field.key] = typeof raw === 'string' ? raw.trim() : raw
    }
  }
  return values
}

/**
 * Compulsory for every item, as the API enforces (ITEM_REQUIRED_FIELDS on the
 * server, the hospital's list): the make. The location is compulsory too
 * (`REQUIRE_LOCATION`); name, category and department always are.
 */
export const REQUIRED_DETAILS: [TextFieldName, string][] = [
  ['manufacturer', msg('Make (manufacturer)')],
]
/** `location_id` is in ITEM_REQUIRED_FIELDS on the server. */
export const REQUIRE_LOCATION = true

/** Whether a detail is compulsory (shows the * and the `required` attribute). */
export function isRequiredDetail(field: TextFieldName): boolean {
  return REQUIRED_DETAILS.some(([name]) => name === field)
}

/** A field's label (already translated), with * when it is compulsory. */
export function detailLabel(field: TextFieldName, label: string): string {
  return isRequiredDetail(field) ? `${label} *` : label
}

const english: Tr = trNow

/** Problems that stop the user leaving the details step (`tr` from `useTr()`). */
export function detailProblems(draft: Draft, category: Category, tr: Tr = english): string[] {
  const problems: string[] = []
  if (!draft.name.trim()) problems.push(tr('Item name is required.'))
  if (!draft.departmentId) problems.push(tr('Department is required.'))
  if (REQUIRE_LOCATION && !draft.locationId) problems.push(tr('Location is required.'))
  for (const [field, label] of REQUIRED_DETAILS) {
    if (!draft[field].trim()) problems.push(tr('{label} is required.', { label: tr(label) }))
  }
  if (draft.purchase_cost.trim() && !(Number(draft.purchase_cost) >= 0)) {
    problems.push(tr('Purchase price must be a number.'))
  }
  const values = customFieldValues(draft, category)
  for (const field of category.fields) {
    if (field.is_required && values[field.key] === undefined) {
      // The label of a category field is data: shown as the administrator wrote it.
      problems.push(tr('{label} is required.', { label: field.label }))
    }
  }
  return problems
}

export function toPayload(draft: Draft, category: Category, aiExtractionId: number | null) {
  const text = (field: TextFieldName) => draft[field].trim() || null
  return {
    category_id: category.id,
    name: draft.name.trim(),
    description: text('description'),
    manufacturer: text('manufacturer'),
    model: text('model'),
    serial_number: text('serial_number'),
    condition_rating: draft.condition,
    manufacture_date: text('manufacture_date'),
    purchase_date: text('purchase_date'),
    purchase_cost: text('purchase_cost'),
    supplier: text('supplier'),
    po_invoice_number: text('po_invoice_number'),
    funding_source: text('funding_source'),
    warranty_expiry: text('warranty_expiry'),
    department_id: Number(draft.departmentId),
    location_id: draft.locationId ? Number(draft.locationId) : null,
    custodian_name: text('custodian_name'),
    status: draft.status,
    custom_fields: customFieldValues(draft, category),
    // The server compares the saved values with what this run suggested and
    // records which ones the user changed.
    ai_extraction_id: aiExtractionId,
    notes: text('notes'),
    photo_ids: draft.photos.map((photo) => photo.id),
  }
}

// --- editing an item that exists (PATCH /items/{id}) ---------------------------------

/** The edit form's starting state: the item as it is saved. */
export function draftFromItem(item: ItemDetail): Draft {
  const draft = emptyDraft(item.department.id)
  for (const field of TEXT_FIELDS) draft[field] = item[field] ?? ''
  draft.categoryId = item.category.id
  draft.locationId = item.location ? String(item.location.id) : ''
  draft.status = item.status
  draft.condition = item.condition_rating
  draft.custom = Object.fromEntries(
    Object.entries(item.custom_fields).map(([key, value]) => [
      key,
      typeof value === 'boolean' ? value : String(value),
    ]),
  )
  return draft
}

/**
 * Problems that stop an edit being saved. The API's rule for the compulsory
 * details: one can be corrected, but an item that has it cannot lose it (an
 * imported item that never had it may stay without).
 */
export function editProblems(
  draft: Draft,
  category: Category,
  item: ItemDetail,
  tr: Tr = english,
): string[] {
  const problems: string[] = []
  if (!draft.name.trim()) problems.push(tr('Item name is required.'))
  for (const [field, label] of REQUIRED_DETAILS) {
    if (item[field] !== null && !draft[field].trim()) {
      problems.push(tr('{label} is required.', { label: tr(label) }))
    }
  }
  if (draft.purchase_cost.trim() && !(Number(draft.purchase_cost) >= 0)) {
    problems.push(tr('Purchase price must be a number.'))
  }
  if (customChanged(draft, category, item)) {
    const values = customFieldValues(draft, category)
    for (const field of category.fields) {
      if (field.is_required && values[field.key] === undefined) {
        problems.push(tr('{label} is required.', { label: field.label }))
      }
    }
  }
  return problems
}

/** What the item will hold for its category fields after this edit. Values of
 * fields an administrator has since retired are sent back as they are, or the
 * server would drop them. */
function nextCustomFields(
  draft: Draft,
  category: Category,
  item: ItemDetail,
): Record<string, CustomValue> {
  const known = new Set(category.fields.map((field) => field.key))
  const retired =
    category.id === item.category.id
      ? Object.entries(item.custom_fields).filter(([key]) => !known.has(key))
      : []
  return { ...Object.fromEntries(retired), ...customFieldValues(draft, category) }
}

const sorted = (values: Record<string, CustomValue>) =>
  JSON.stringify(Object.entries(values).sort(([a], [b]) => a.localeCompare(b)))

function customChanged(draft: Draft, category: Category, item: ItemDetail): boolean {
  return (
    category.id !== item.category.id ||
    sorted(nextCustomFields(draft, category, item)) !== sorted(item.custom_fields)
  )
}

/** Fields `PATCH /items/{id}` may change, besides the category and its fields.
 * Status, department and location are not among them: they change through the
 * status and transfer dialogs, which record a reason. */
const EDITABLE_TEXT: TextFieldName[] = TEXT_FIELDS.filter((field) => field !== 'custodian_name')

/**
 * The PATCH body: only what differs from the saved item, so the audit trail
 * shows what the person actually changed. Empty = nothing to save.
 */
export function toUpdatePayload(
  draft: Draft,
  category: Category,
  item: ItemDetail,
): Record<string, unknown> {
  const changes: Record<string, unknown> = {}
  for (const field of EDITABLE_TEXT) {
    const next = draft[field].trim() || null
    const same =
      field === 'purchase_cost' && next !== null && item.purchase_cost !== null
        ? Number(next) === Number(item.purchase_cost)
        : next === item[field]
    if (!same) changes[field] = next
  }
  if (draft.condition !== item.condition_rating) changes.condition_rating = draft.condition

  const custodian = draft.custodian_name.trim() || null
  if (custodian !== item.custodian_name) {
    changes.custodian_name = custodian
    // The API takes a custodian user or a name, not both.
    if (custodian !== null && item.custodian_user) changes.custodian_user_id = null
  }

  if (category.id !== item.category.id) changes.category_id = category.id
  if (customChanged(draft, category, item)) {
    changes.custom_fields = nextCustomFields(draft, category, item)
  }
  return changes
}

// --- AI auto-fill --------------------------------------------------------------

const AI_CORE_FIELDS: TextFieldName[] = ['name', 'manufacturer', 'model', 'serial_number']
const CUSTOM_PREFIX = 'custom.'

type Suggestions = Record<string, { value: string | number | boolean; confidence: number }>

function currentValue(draft: Draft, key: string): string | boolean | undefined {
  return key.startsWith(CUSTOM_PREFIX)
    ? draft.custom[key.slice(CUSTOM_PREFIX.length)]
    : draft[key as TextFieldName]
}

/** The AI's entry for a field, if the field still holds the AI's value. */
export function aiValueFor(draft: Draft, key: string): AiValue | null {
  const entry = draft.ai[key]
  return entry && currentValue(draft, key) === entry.value ? entry : null
}

/**
 * Merges AI suggestions into the form. A field is filled only if it is empty
 * or still holds an earlier AI value (so re-running can improve on itself);
 * anything the user typed is never overwritten.
 */
export function applySuggestions(draft: Draft, category: Category, suggestions: Suggestions): Draft {
  const next: Draft = { ...draft, custom: { ...draft.custom }, ai: { ...draft.ai } }

  for (const [key, { value, confidence }] of Object.entries(suggestions)) {
    const formValue = typeof value === 'boolean' ? value : String(value)
    const current = currentValue(next, key)
    const untouched = current === undefined || current === '' || aiValueFor(next, key) !== null
    if (!untouched) continue

    if (key.startsWith(CUSTOM_PREFIX)) {
      const fieldKey = key.slice(CUSTOM_PREFIX.length)
      const field = category.fields.find((candidate) => candidate.key === fieldKey)
      if (!field?.ai_extractable) continue
      next.custom[fieldKey] = formValue
    } else {
      const field = AI_CORE_FIELDS.find((candidate) => candidate === key)
      if (!field || typeof formValue !== 'string') continue
      next[field] = formValue
    }
    next.ai[key] = { value: formValue, confidence }
  }
  return next
}

/** How many fields currently hold an AI value, and how many of those are low-confidence. */
export function aiSummary(draft: Draft, threshold: number): { filled: number; low: number } {
  const live = Object.keys(draft.ai)
    .map((key) => aiValueFor(draft, key))
    .filter((entry) => entry !== null)
  return { filled: live.length, low: live.filter((e) => e.confidence < threshold).length }
}
