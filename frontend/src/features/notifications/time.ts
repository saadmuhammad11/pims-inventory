import { type Tr, trNow } from '@/lib/i18n/tr'

// Callers that hand in no `tr` get the language in force.
const EN: Tr = trNow

/** "just now", "5 min ago", "3 h ago", "yesterday", else the date. */
export function timeAgo(iso: string, now = new Date(), tr: Tr = EN, locale?: string): string {
  const then = new Date(iso)
  const minutes = Math.floor((now.getTime() - then.getTime()) / 60_000)
  if (minutes < 1) return tr('just now')
  if (minutes < 60) return tr('{count} min ago', { count: minutes })
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return tr('{count} h ago', { count: hours })
  if (hours < 48) return tr('yesterday')
  return then.toLocaleDateString(locale, { day: 'numeric', month: 'short', year: 'numeric' })
}
