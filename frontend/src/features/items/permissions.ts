// What the signed-in person may do to one item. This mirrors
// `can_edit_item` / `can_view_item` in backend/app/core/permissions.py and the
// write routes in endpoints/items.py, for presentation only: the API is the
// security boundary (and sends its own verdict as `ItemDetail.can_edit`).
import type { Permission } from '@/features/auth/types'
import type { ItemStatus } from '@/features/items/types'

export interface Viewer {
  id: number
  permissions: Permission[]
  department: { id: number } | null
}

export interface ItemFacts {
  status: ItemStatus
  deleted_at: string | null
  locked_at: string | null
  created_by: { id: number }
  department: { id: number }
}

/** Why this person cannot edit the item; null = they can. */
export type EditBlock =
  | 'deleted' // read-only for everyone
  | 'disposed' // read-only for everyone
  | 'other_department' // e.g. transferred away since they registered it
  | 'no_permission'
  | 'not_theirs' // staff edit only what they registered
  | 'locked' // ... and only until an administrator locks it

const has = (viewer: Viewer, permission: Permission) => viewer.permissions.includes(permission)

/** Administrators see every department; everyone else only their own. */
export function canViewItem(viewer: Viewer, item: ItemFacts): boolean {
  if (has(viewer, 'inventory:view_all')) return true
  return viewer.department !== null && viewer.department.id === item.department.id
}

export function editBlock(viewer: Viewer, item: ItemFacts): EditBlock | null {
  if (item.deleted_at !== null) return 'deleted'
  if (item.status === 'disposed') return 'disposed'
  if (has(viewer, 'items:edit_any')) return null
  if (!canViewItem(viewer, item)) return 'other_department'
  if (!has(viewer, 'items:edit_own')) return 'no_permission'
  if (item.created_by.id !== viewer.id) return 'not_theirs'
  if (item.locked_at !== null) return 'locked'
  return null
}

export const canEditItem = (viewer: Viewer, item: ItemFacts) => editBlock(viewer, item) === null

/** Deleted and disposed records are read-only for everyone, administrators included. */
export const isReadOnly = (item: Pick<ItemFacts, 'status' | 'deleted_at'>) =>
  item.deleted_at !== null || item.status === 'disposed'

export interface ItemActions {
  edit: boolean
  /** Why editing is not offered (to explain a lock to the person it stops). */
  blocked: EditBlock | null
  lock: boolean
  unlock: boolean
  remove: boolean
  /** Add photos to it (`can_add_item_photos`): not while it is locked, except administrators. */
  addPhotos: boolean
}

export function itemActions(viewer: Viewer, item: ItemFacts): ItemActions {
  const writable = !isReadOnly(item) && canViewItem(viewer, item)
  const blocked = editBlock(viewer, item)
  return {
    edit: blocked === null,
    blocked,
    lock: writable && has(viewer, 'items:lock') && item.locked_at === null,
    unlock: writable && has(viewer, 'items:lock') && item.locked_at !== null,
    remove: writable && has(viewer, 'items:delete'),
    addPhotos:
      writable &&
      has(viewer, 'photos:upload') &&
      (item.locked_at === null || has(viewer, 'items:edit_any')),
  }
}
