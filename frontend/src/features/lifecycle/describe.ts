import { STATUS_LABELS } from '@/features/items/format'
import type { ChangeRequest } from '@/features/items/types'
import { locationLabel } from '@/features/reference/api'
import { type Tr, trNow } from '@/lib/i18n/tr'

// Callers that hand in no `tr` get the language in force.
const EN: Tr = trNow

type Place = {
  name: string
} | null

export function placeLabel(
  department: Place,
  location: { block: string; unit?: string | null; floor: string; room: string | null } | null,
): string {
  if (!department) return '—'
  return location ? `${department.name} (${locationLabel(location)})` : department.name
}

/** One line saying what a request asks for, e.g. "Mark as Disposed". */
export function requestTitle(request: ChangeRequest, tr: Tr = EN): string {
  if (request.request_type === 'transfer') {
    return tr('Transfer to {place}', {
      place: placeLabel(request.to_department, request.to_location),
    })
  }
  return request.target_status
    ? tr('Mark as {status}', { status: tr(STATUS_LABELS[request.target_status]) })
    : tr('Status change')
}

/** Where the item stood when the request was made. */
export function requestFrom(request: ChangeRequest, tr: Tr = EN): string {
  if (request.request_type === 'transfer') {
    return tr('Currently at {place}', {
      place: placeLabel(request.from_department, request.from_location),
    })
  }
  return request.from_status
    ? tr('Currently {status}', { status: tr(STATUS_LABELS[request.from_status]) })
    : ''
}
