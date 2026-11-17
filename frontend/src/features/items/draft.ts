// The Add Item form's state, and its conversion to the POST /items body.
import type { CustomValue, ItemStatus, Photo } from '@/features/items/types'
import type { Category } from '@/features/reference/api'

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
 * server): what it is, when it was made, and what it cost and when.
 */
export const REQUIRED_DETAILS: [TextFieldName, string][] = [
  ['manufacturer', 'Make (manufacturer)'],
  ['model', 'Model'],
  ['manufacture_date', 'Date of manufacture'],
  ['purchase_date', 'Purchase date'],
  ['purchase_cost', 'Purchase price'],
]

/** Problems that stop the user leaving the details step. */
export function detailProblems(draft: Draft, category: Category): string[] {
  const problems: string[] = []
  if (!draft.name.trim()) problems.push('Item name is required.')
  if (!draft.departmentId) problems.push('Department is required.')
  for (const [field, label] of REQUIRED_DETAILS) {
    if (!draft[field].trim()) problems.push(`${label} is required.`)
  }
  if (draft.purchase_cost.trim() && !(Number(draft.purchase_cost) >= 0)) {
    problems.push('Purchase price must be a number.')
  }
  const values = customFieldValues(draft, category)
  for (const field of category.fields) {
    if (field.is_required && values[field.key] === undefined) {
      problems.push(`${field.label} is required.`)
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
