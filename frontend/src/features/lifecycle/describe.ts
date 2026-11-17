import { STATUS_LABELS } from '@/features/items/format'
import type { ChangeRequest } from '@/features/items/types'
import { locationLabel } from '@/features/reference/api'

type Place = {
  name: string
} | null

export function placeLabel(
  department: Place,
  location: { block: string; floor: string; room: string | null } | null,
): string {
  if (!department) return '—'
  return location ? `${department.name} (${locationLabel(location)})` : department.name
}

/** One line saying what a request asks for, e.g. "Mark as Disposed". */
export function requestTitle(request: ChangeRequest): string {
  if (request.request_type === 'transfer') {
    return `Transfer to ${placeLabel(request.to_department, request.to_location)}`
  }
  return request.target_status ? `Mark as ${STATUS_LABELS[request.target_status]}` : 'Status change'
}

/** Where the item stood when the request was made. */
export function requestFrom(request: ChangeRequest): string {
  if (request.request_type === 'transfer') {
    return `Currently at ${placeLabel(request.from_department, request.from_location)}`
  }
  return request.from_status ? `Currently ${STATUS_LABELS[request.from_status]}` : ''
}
