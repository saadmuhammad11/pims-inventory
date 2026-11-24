import { readdirSync, readFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { describe, expect, it } from 'vitest'

import { english, translate } from '@/lib/i18n/tr'
import { UR } from '@/lib/i18n/ur'
import { admin } from '@/lib/i18n/ur/admin'
import { areaChecks } from '@/lib/i18n/ur/areaChecks'
import { common } from '@/lib/i18n/ur/common'
import { dashboard } from '@/lib/i18n/ur/dashboard'
import { items } from '@/lib/i18n/ur/items'
import { workflow } from '@/lib/i18n/ur/workflow'

const SRC = join(__dirname, '..', '..')

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name)
    if (entry.isDirectory()) return sources(path)
    return /\.tsx?$/.test(entry.name) && !/\.test\.tsx?$/.test(entry.name) ? [path] : []
  })
}

// tr('...') / msg('...') with a plain literal (no ${} inside a template).
const CALL = /\b(?:tr|msg)\(\s*(?:'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\$]|\\.)*)`)/g

const unescape = (text: string) => text.replace(/\\(['"`\\])/g, '$1')

describe('Urdu translations', () => {
  it('exist for every text the app passes to tr() or msg()', () => {
    const missing: string[] = []
    for (const file of sources(SRC)) {
      if (file.includes(join('lib', 'i18n'))) continue
      const code = readFileSync(file, 'utf8')
      for (const match of code.matchAll(CALL)) {
        const text = unescape(match[1] ?? match[2] ?? match[3] ?? '')
        if (text && !(text in UR)) missing.push(`${relative(SRC, file)}: ${text}`)
      }
    }
    expect(missing).toEqual([])
  })

  it('keep the same placeholders as the English', () => {
    const names = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort()
    for (const [key, urdu] of Object.entries(UR)) {
      expect(names(urdu), key).toEqual(names(english(key)))
      expect(urdu.trim(), key).not.toBe('')
    }
  })

  it('say the same thing wherever two areas translate the same text', () => {
    // The dictionaries are merged into one, so a later area silently replaces
    // an earlier one's wording. Two meanings need two keys: 'Open|repair status'.
    const areas = { common, items, workflow, dashboard, admin, areaChecks }
    const seen = new Map<string, { area: string; urdu: string }>()
    const clashes: string[] = []
    for (const [area, entries] of Object.entries(areas)) {
      for (const [key, urdu] of Object.entries(entries)) {
        const first = seen.get(key)
        if (!first) seen.set(key, { area, urdu })
        else if (first.urdu !== urdu) clashes.push(`${key}: ${first.area} "${first.urdu}" / ${area} "${urdu}"`)
      }
    }
    expect(clashes).toEqual([])
  })

  it('show the text before the bar in English and look up the whole key in Urdu', () => {
    expect(english('Open|repair status')).toBe('Open')
    expect(translate('en', 'Open|repair status')).toBe('Open')
    expect(translate('ur', 'Nobody translated this|some context')).toBe('Nobody translated this')
  })

  it('fill in values, and fall back to English', () => {
    expect(translate('en', '{count} items', { count: 3 })).toBe('3 items')
    expect(translate('ur', 'Save')).toBe(UR.Save)
    expect(translate('ur', 'A text nobody translated')).toBe('A text nobody translated')
  })
})
