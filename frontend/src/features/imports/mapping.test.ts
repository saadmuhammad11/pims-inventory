import { expect, test } from 'vitest'

import {
  type ImportLayout,
  type ImportTarget,
  mappingProblems,
  targetsFromMapping,
} from '@/features/imports/api'

const target = (key: string, repeatable = false): ImportTarget => ({
  key,
  label: key,
  group: 'standard',
  kind: 'text',
  required: key === 'name',
  repeatable,
  options: null,
})
const TARGETS = [target('name'), target('model'), target('department'), target('ignore', true)]

test('every column gets a target; unmapped ones are ignored', () => {
  const layout = {
    columns: [0, 1, 2].map((index) => ({ index, header: `H${index}`, samples: [] })),
  } as unknown as ImportLayout
  const mapping = { columns: [{ index: 2, target: 'name' }] } as ImportLayout['suggested']
  expect(targetsFromMapping(layout, mapping)).toEqual({ 0: 'ignore', 1: 'ignore', 2: 'name' })
})

test('mappingProblems explains what is missing', () => {
  expect(mappingProblems(TARGETS, { 0: 'ignore', 1: 'ignore' }, null)).toEqual([
    'Choose the column that holds the item name.',
    'Choose a department column, or a department for all rows.',
  ])
  expect(mappingProblems(TARGETS, { 0: 'name', 1: 'ignore', 2: 'ignore' }, 3)).toEqual([])
  expect(mappingProblems(TARGETS, { 0: 'name', 1: 'department' }, null)).toEqual([])
  expect(mappingProblems(TARGETS, { 0: 'name', 1: 'model', 2: 'model' }, 3)).toEqual([
    'More than one column is set to “model”.',
  ])
})
