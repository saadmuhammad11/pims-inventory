/**
 * The key the server will generate for a label ("Screen size (inches)" ->
 * "screen_size_inches"). Mirrors `key_from_label` in the backend's
 * services/reference.py; shown while typing so the admin sees it before saving.
 */
export function keyFromLabel(label: string): string {
  const key = label
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 50)
    .replace(/_+$/, '')
  if (!key) return 'field'
  return /^[a-z]/.test(key) ? key : `f_${key}`.slice(0, 50)
}

export const FIELD_KEY_PATTERN = '[a-z][a-z0-9_]{0,49}'

/** One option per line -> clean, de-duplicated list (as the server stores it). */
export function parseOptions(text: string): string[] {
  return [...new Set(text.split('\n').map((line) => line.trim()).filter(Boolean))]
}

/** Moves `id` to `index` within `ids`. */
export function moveTo(ids: number[], id: number, index: number): number[] {
  const rest = ids.filter((other) => other !== id)
  rest.splice(Math.max(0, Math.min(index, rest.length)), 0, id)
  return rest
}
