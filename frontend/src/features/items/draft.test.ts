import { expect, test } from 'vitest'

import {
  aiSummary,
  aiValueFor,
  applySuggestions,
  detailProblems,
  emptyDraft,
  toPayload,
} from '@/features/items/draft'
import type { Category, CategoryField } from '@/features/reference/api'

function field(key: string, overrides: Partial<CategoryField> = {}): CategoryField {
  return {
    id: 1,
    key,
    label: key,
    field_type: 'text',
    options: null,
    is_required: false,
    ai_extractable: false,
    help_text: null,
    display_order: 0,
    is_active: true,
    ...overrides,
  }
}

const category: Category = {
  id: 7,
  name: 'IT & Electronics',
  code: 'ITE',
  description: null,
  is_active: true,
  item_count: 0,
  code_locked: false,
  is_critical: false,
  useful_life_years: null,
  replacement_cost: null,
  fields: [
    field('processor'),
    field('ram', { field_type: 'number' }),
    field('screen_size', { field_type: 'number', ai_extractable: true }),
    field('networked', { field_type: 'boolean' }),
    field('asset_tag', { is_required: true }),
  ],
}

test('toPayload trims text, drops blanks and converts types', () => {
  const draft = {
    ...emptyDraft(3),
    name: '  Dell OptiPlex ',
    manufacturer: 'Dell',
    serial_number: '   ',
    purchase_cost: '45000.50',
    locationId: '12',
    condition: 8,
    photos: [{ id: 5, item_id: null, kind: 'product' as const, is_primary: false }],
    custom: { processor: '', ram: '16', networked: false, asset_tag: ' T-1 ' },
  }

  expect(toPayload(draft, category, 42)).toMatchObject({
    ai_extraction_id: 42,
    category_id: 7,
    name: 'Dell OptiPlex',
    manufacturer: 'Dell',
    serial_number: null,
    model: null,
    purchase_cost: '45000.50',
    department_id: 3,
    location_id: 12,
    condition_rating: 8,
    status: 'in_use',
    photo_ids: [5],
    custom_fields: { ram: 16, networked: false, asset_tag: 'T-1' },
  })
})

test('detailProblems lists missing required fields, including custom ones', () => {
  expect(detailProblems(emptyDraft(), category)).toEqual([
    'Item name is required.',
    'Department is required.',
    'Make (manufacturer) is required.',
    'Model is required.',
    'Date of manufacture is required.',
    'Purchase date is required.',
    'Purchase price is required.',
    'asset_tag is required.',
  ])
  const complete = {
    ...emptyDraft(1),
    name: 'x',
    manufacturer: 'Dell',
    model: 'OptiPlex',
    manufacture_date: '2023-04-01',
    purchase_date: '2023-09-12',
    purchase_cost: '185000',
    custom: { asset_tag: 'T-1' },
  }
  expect(detailProblems(complete, category)).toEqual([])
  expect(detailProblems({ ...complete, purchase_cost: 'lots' }, category)).toEqual([
    'Purchase price must be a number.',
  ])
})

test('AI suggestions fill empty fields only and never overwrite the user', () => {
  const draft = { ...emptyDraft(1), manufacturer: 'Typed by user' }

  const result = applySuggestions(draft, category, {
    manufacturer: { value: 'Dell', confidence: 0.9 }, // user already typed: ignored
    serial_number: { value: 'SN-1', confidence: 0.8 },
    'custom.screen_size': { value: 24, confidence: 0.6 },
    'custom.processor': { value: 'i5', confidence: 0.6 }, // not ai_extractable: ignored
    purchase_cost: { value: '1', confidence: 1 }, // not an AI field: ignored
  })

  expect(result.manufacturer).toBe('Typed by user')
  expect(result.serial_number).toBe('SN-1')
  expect(result.custom).toEqual({ screen_size: '24' })
  expect(result.ai).toEqual({
    serial_number: { value: 'SN-1', confidence: 0.8 },
    'custom.screen_size': { value: '24', confidence: 0.6 },
  })
  expect(aiSummary(result, 0.7)).toEqual({ filled: 2, low: 1 })
})

test('a field stops counting as AI-filled once the user edits it', () => {
  const filled = applySuggestions(emptyDraft(1), category, {
    model: { value: 'OptiPlex 7O10', confidence: 0.5 },
  })
  expect(aiValueFor(filled, 'model')).toEqual({ value: 'OptiPlex 7O10', confidence: 0.5 })

  const edited = { ...filled, model: 'OptiPlex 7010' }
  expect(aiValueFor(edited, 'model')).toBeNull()
  expect(aiSummary(edited, 0.7)).toEqual({ filled: 0, low: 0 })
})

test('re-running replaces earlier AI values but keeps user edits', () => {
  const first = applySuggestions(emptyDraft(1), category, {
    model: { value: 'X1', confidence: 0.5 },
    serial_number: { value: 'SN-1', confidence: 0.5 },
  })
  const edited = { ...first, serial_number: 'SN-7' }

  const second = applySuggestions(edited, category, {
    model: { value: 'X1 Pro', confidence: 0.9 },
    serial_number: { value: 'SN-1', confidence: 0.9 },
  })

  expect(second.model).toBe('X1 Pro')
  expect(second.serial_number).toBe('SN-7')
  expect(aiValueFor(second, 'model')?.confidence).toBe(0.9)
})

test('no suggestions change nothing', () => {
  const draft = emptyDraft(1)
  expect(applySuggestions(draft, category, {})).toEqual(draft)
})
