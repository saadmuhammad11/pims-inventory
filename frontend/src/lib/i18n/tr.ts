import { useMemo } from 'react'

import { type Language, currentLanguage, useLanguage } from '@/lib/i18n/language'
import { UR } from '@/lib/i18n/ur'

/**
 * Translation for every page outside the staff area-check screens (those use
 * `staffText.ts`). The English text is the key:
 *
 *   const { tr } = useTr()
 *   <button>{tr('Save')}</button>
 *   tr('{count} items selected', { count })
 *
 * The Urdu for each text lives in `lib/i18n/ur/<area>.ts`. A text with no
 * Urdu entry is shown in English; `i18n.test.ts` fails for any literal passed
 * to `tr(...)` or `msg(...)` that has none, so nothing is forgotten.
 *
 * One English word, two meanings: add a context after a bar. English shows the
 * part before the bar; Urdu looks up the whole key, so each meaning has its
 * own entry:
 *
 *   tr('Open|repair status')   // "Open" / "کھلی ہے"
 *   tr('Open')                 // "Open" / "کھولیں"
 *
 * Only what the web app itself writes is translated. What comes from the
 * server (records, names, error details, notification text, ANA's answers)
 * is shown as it is.
 */
export type Values = Record<string, string | number>

/** The English of a key: everything before its `|context`, if it has one. */
export function english(text: string): string {
  const bar = text.lastIndexOf('|')
  return bar === -1 ? text : text.slice(0, bar)
}

export function translate(language: Language, text: string, values?: Values): string {
  const template = language === 'ur' ? (UR[text] ?? english(text)) : english(text)
  if (!values) return template
  return template.replace(/\{(\w+)\}/g, (whole, name: string) =>
    name in values ? String(values[name]) : whole,
  )
}

/**
 * Marks a text for translation where no hook can run (a label table at the
 * top of a module). It returns the English unchanged; translate it where it
 * is shown: `tr(STATUS_LABEL[status])`.
 */
export const msg = (text: string) => text

export type Tr = (text: string, values?: Values) => string

/** `tr` in the language in force right now - the default for helpers called
 * from places that have not been handed a `tr`. */
export const trNow: Tr = (text, values) => translate(currentLanguage(), text, values)

/** The date / number locale that goes with the language in force right now. */
export const localeNow = () => (currentLanguage() === 'ur' ? 'ur-PK' : 'en-GB')

export function useTr() {
  const language = useLanguage()
  return useMemo(
    () => ({
      tr: ((text, values) => translate(language, text, values)) as Tr,
      language,
      dir: language === 'ur' ? ('rtl' as const) : ('ltr' as const),
      /** For dates and numbers. */
      locale: language === 'ur' ? 'ur-PK' : 'en-GB',
    }),
    [language],
  )
}
