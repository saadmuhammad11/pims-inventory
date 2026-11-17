import { describe, expect, it } from 'vitest'

import { parseInline, parseMarkdown } from './markdown'

describe('assistant markdown', () => {
  it('reads bold, italic, code and asset ids inline', () => {
    expect(parseInline('**3** in ICU: PIMS-MED-2026-000012, *note* and `x`')).toEqual([
      { kind: 'text', text: '3', bold: true },
      { kind: 'text', text: ' in ICU: ' },
      { kind: 'asset', text: 'PIMS-MED-2026-000012' },
      { kind: 'text', text: ', ' },
      { kind: 'text', text: 'note', italic: true },
      { kind: 'text', text: ' and ' },
      { kind: 'code', text: 'x' },
    ])
  })

  it('reads bold italic and nested marks', () => {
    expect(parseInline('***both***')).toEqual([
      { kind: 'text', text: 'both', bold: true, italic: true },
    ])
    expect(parseInline('**Tap *Save* now**')).toEqual([
      { kind: 'text', text: 'Tap ', bold: true },
      { kind: 'text', text: 'Save', bold: true, italic: true },
      { kind: 'text', text: ' now', bold: true },
    ])
  })

  it('leaves stray asterisks and snake_case alone', () => {
    expect(parseInline('2 * 3 * 4 and next_calibration_due')).toEqual([
      { kind: 'text', text: '2 * 3 * 4 and next_calibration_due' },
    ])
  })

  it('keeps a bold asset id as an asset id', () => {
    expect(parseInline('**PIMS-ITE-2026-000013**: switch')[0]).toEqual({
      kind: 'asset',
      text: 'PIMS-ITE-2026-000013',
    })
  })

  it('reads headings, paragraphs, lists, tables and rules', () => {
    const blocks = parseMarkdown(
      '### Result\nHere you go:\n\n- one\n- two\n\n| Item | Status |\n|---|---|\n| Bed | In use |\n| Chair |\n\n---\n1. first\n2. second',
    )
    expect(blocks.map((block) => block.kind)).toEqual([
      'heading',
      'paragraph',
      'list',
      'table',
      'rule',
      'list',
    ])
    const table = blocks[3]
    // A short row is padded so every row has the header's number of cells.
    expect(table.kind === 'table' && table.rows.map((row) => row.length)).toEqual([2, 2])
    const last = blocks[5]
    expect(last.kind === 'list' && last.ordered).toBe(true)
  })

  it('starts a table straight after a paragraph line', () => {
    const blocks = parseMarkdown('Two items:\n| A | B |\n|---|---|\n| 1 | 2 |')
    expect(blocks.map((block) => block.kind)).toEqual(['paragraph', 'table'])
  })

  it('keeps html as plain text', () => {
    expect(parseMarkdown('<img src=x onerror=alert(1)>')).toEqual([
      { kind: 'paragraph', lines: [[{ kind: 'text', text: '<img src=x onerror=alert(1)>' }]] },
    ])
  })
})
