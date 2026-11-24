import { useSyncExternalStore } from 'react'

/**
 * The language of the whole web app. The switch is in the top bar for every
 * role. Until someone chooses, staff and managers get Urdu and administrators
 * English (`primeLanguage`, called by the app shell once it knows who it is).
 * The choice is a convenience of this browser, so it lives in localStorage
 * and nowhere else.
 */
export type Language = 'ur' | 'en'

const KEY = 'pims.language'
const listeners = new Set<() => void>()
// Kept here too, so the choice still works where storage is blocked.
let chosen: Language | null | undefined
// What applies until someone chooses: set by the app shell for the signed-in
// person, read by everything it renders. The last one is remembered on the
// device, so the sign-in page of a ward phone opens in that person's language.
const PRIMED_KEY = 'pims.language.default'
let primed: Language | undefined

function saved(key: string): Language | null {
  try {
    const value = globalThis.localStorage?.getItem(key)
    return value === 'en' || value === 'ur' ? value : null
  } catch {
    return null
  }
}

function primedLanguage(): Language {
  primed ??= saved(PRIMED_KEY) ?? 'en'
  return primed
}

/** The page itself says which language it is in (screen readers, fonts). */
export function markDocumentLanguage() {
  if (typeof document !== 'undefined') document.documentElement.lang = currentLanguage()
}

/**
 * Called while the shell renders, before its pages do, so they start in the
 * right language without a flash: everything below reads the new value in the
 * same pass. Anything already on screen is told a moment later (never during
 * a render).
 */
export function primeLanguage(language: Language) {
  if (primedLanguage() === language) return
  primed = language
  try {
    globalThis.localStorage?.setItem(PRIMED_KEY, language)
  } catch {
    // Blocked storage: it lasts until the page closes.
  }
  queueMicrotask(() => {
    markDocumentLanguage()
    listeners.forEach((listener) => listener())
  })
}

function read(): Language | null {
  if (chosen !== undefined) return chosen
  chosen = saved(KEY)
  return chosen
}

export function setLanguage(language: Language) {
  chosen = language
  try {
    globalThis.localStorage?.setItem(KEY, language)
  } catch {
    // Private window or blocked storage: the choice lasts until the page closes.
  }
  markDocumentLanguage()
  listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => void listeners.delete(listener)
}

/** The language chosen on this device; when nobody has chosen, `fallback` or
 * else what the shell primed for this person. */
export function useLanguage(fallback?: Language): Language {
  const choice = useSyncExternalStore(subscribe, read, () => null)
  // Subscribed to the default too, so a screen outside the shell follows it.
  const usual = useSyncExternalStore(subscribe, primedLanguage, () => 'en' as Language)
  return choice ?? fallback ?? usual
}

/**
 * The language in force right now, for code that is not a component (label
 * helpers, error fallbacks). It does not re-render anything by itself: the
 * screens re-render through `useLanguage` when the choice changes.
 */
export function currentLanguage(): Language {
  return read() ?? primedLanguage()
}

/** For tests: forget the choice made earlier in the same process. */
export function resetLanguage() {
  chosen = undefined
  primed = undefined
  try {
    globalThis.localStorage?.removeItem(PRIMED_KEY)
  } catch {
    // nothing to forget
  }
}
