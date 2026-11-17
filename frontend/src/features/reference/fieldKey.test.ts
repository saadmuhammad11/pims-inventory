import { expect, test } from 'vitest'

import { keyFromLabel, moveTo, parseOptions } from '@/features/reference/fieldKey'

// Same cases as backend/tests/test_reference_admin.py::test_key_is_generated_from_the_label.
test.each([
  ['Screen size (inches)', 'screen_size_inches'],
  ['  RAM  ', 'ram'],
  ['AMC/CMC vendor', 'amc_cmc_vendor'],
  ['2nd battery', 'f_2nd_battery'],
  ['???', 'field'],
  ['Très long '.repeat(10), 'tr_s_long_'.repeat(10).slice(0, 50).replace(/_+$/, '')],
])('keyFromLabel(%j) = %j', (label, key) => {
  expect(keyFromLabel(label)).toBe(key)
})

test('parseOptions trims, drops blanks and duplicates', () => {
  expect(parseOptions(' Windows \nLinux\n\nWindows\n')).toEqual(['Windows', 'Linux'])
})

test('moveTo reorders and clamps', () => {
  expect(moveTo([1, 2, 3], 3, 0)).toEqual([3, 1, 2])
  expect(moveTo([1, 2, 3], 1, 1)).toEqual([2, 1, 3])
  expect(moveTo([1, 2, 3], 1, 9)).toEqual([2, 3, 1])
  expect(moveTo([1, 2, 3], 2, -1)).toEqual([2, 1, 3])
})
