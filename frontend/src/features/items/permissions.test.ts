import { describe, expect, it } from 'vitest'

import type { Permission } from '@/features/auth/types'
import {
  canEditItem,
  canViewItem,
  editBlock,
  type ItemFacts,
  itemActions,
  type Viewer,
} from '@/features/items/permissions'

// The role map of backend/app/core/permissions.py, as far as items go.
const STAFF: Permission[] = ['inventory:view', 'items:create', 'items:edit_own', 'photos:upload']
const MANAGER: Permission[] = [...STAFF, 'status:approve', 'transfers:approve']
const ADMIN: Permission[] = [
  ...MANAGER,
  'inventory:view_all',
  'items:edit_any',
  'items:lock',
  'items:delete',
]

const viewer = (id: number, permissions: Permission[], department: number | null): Viewer => ({
  id,
  permissions,
  department: department === null ? null : { id: department },
})
const staff = viewer(7, STAFF, 3)
const manager = viewer(8, MANAGER, 3)
const admin = viewer(1, ADMIN, null)

const item = (over: Partial<ItemFacts> = {}): ItemFacts => ({
  status: 'in_use',
  deleted_at: null,
  locked_at: null,
  created_by: { id: 7 },
  department: { id: 3 },
  ...over,
})

describe('who may edit an item (mirrors can_edit_item)', () => {
  it('staff edit what they registered, until it is locked', () => {
    expect(canEditItem(staff, item())).toBe(true)
    expect(editBlock(staff, item({ locked_at: '2026-11-20T00:00:00Z' }))).toBe('locked')
    expect(editBlock(staff, item({ created_by: { id: 99 } }))).toBe('not_theirs')
  })

  it('a manager has no wider edit right than staff', () => {
    expect(editBlock(manager, item())).toBe('not_theirs')
    expect(canEditItem(manager, item({ created_by: { id: 8 } }))).toBe(true)
  })

  it('an item moved to another department is out of reach, even for who registered it', () => {
    const moved = item({ department: { id: 5 } })
    expect(canViewItem(staff, moved)).toBe(false)
    expect(editBlock(staff, moved)).toBe('other_department')
    expect(canViewItem(viewer(9, STAFF, null), item())).toBe(false)
  })

  it('administrators edit anything, locked or not, in any department', () => {
    expect(canEditItem(admin, item({ locked_at: '2026-11-20T00:00:00Z' }))).toBe(true)
    expect(canEditItem(admin, item({ department: { id: 5 }, created_by: { id: 99 } }))).toBe(true)
  })

  it('disposed and deleted items are read-only for everyone', () => {
    for (const who of [staff, manager, admin]) {
      expect(editBlock(who, item({ status: 'disposed' }))).toBe('disposed')
      expect(editBlock(who, item({ deleted_at: '2026-11-20T00:00:00Z' }))).toBe('deleted')
    }
  })

  it('someone without the edit permission cannot edit their own item', () => {
    expect(editBlock(viewer(7, ['inventory:view'], 3), item())).toBe('no_permission')
  })
})

describe('the actions offered on the item page', () => {
  it('staff get Edit only; a lock is explained, not offered', () => {
    expect(itemActions(staff, item())).toEqual({
      edit: true,
      blocked: null,
      lock: false,
      unlock: false,
      remove: false,
      addPhotos: true,
    })
    expect(itemActions(staff, item({ locked_at: '2026-11-20T00:00:00Z' }))).toMatchObject({
      edit: false,
      blocked: 'locked',
      unlock: false,
      addPhotos: false,
    })
  })

  it('a locked item takes photos from administrators only', () => {
    const locked = item({ locked_at: '2026-11-20T00:00:00Z', created_by: { id: 99 } })
    expect(itemActions(staff, locked).addPhotos).toBe(false)
    expect(itemActions(manager, locked).addPhotos).toBe(false)
    expect(itemActions(admin, locked).addPhotos).toBe(true)
    // Unlocked, anyone of the department may photograph it (imported items).
    expect(itemActions(staff, item({ created_by: { id: 99 } })).addPhotos).toBe(true)
  })

  it('administrators lock or unlock (never both) and may delete', () => {
    expect(itemActions(admin, item())).toMatchObject({ lock: true, unlock: false, remove: true })
    expect(itemActions(admin, item({ locked_at: '2026-11-20T00:00:00Z' }))).toMatchObject({
      edit: true,
      lock: false,
      unlock: true,
    })
  })

  it('nothing can be done to a disposed or deleted item', () => {
    for (const gone of [
      item({ status: 'disposed' }),
      item({ deleted_at: '2026-11-20T00:00:00Z' }),
    ]) {
      expect(itemActions(admin, gone)).toMatchObject({
        edit: false,
        lock: false,
        unlock: false,
        remove: false,
      })
    }
  })
})
