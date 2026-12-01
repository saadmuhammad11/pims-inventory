// Mirrors the OpenAPI schemas (UserRead, CurrentUserRead, DepartmentRead).

/** A manager runs one department: its items, its staff and their requests. */
export type Role = 'admin' | 'manager' | 'staff'

/** Permission strings as returned by GET /auth/me. Gate UI on these, not on the role. */
export type Permission =
  | 'inventory:view'
  /** Every department; without it the user sees their own department only. */
  | 'inventory:view_all'
  | 'items:create'
  | 'items:edit_own'
  | 'items:edit_any'
  | 'items:lock'
  | 'items:delete'
  | 'items:import'
  | 'photos:upload'
  | 'repairs:log'
  | 'transfers:request'
  | 'transfers:approve'
  | 'status:request'
  | 'status:approve'
  | 'users:manage'
  /** The staff accounts of one's own department (managers). */
  | 'users:manage_department'
  | 'dashboard:view'
  | 'reference:manage'
  | 'reports:view'
  | 'exports:create'
  | 'alerts:manage'
  | 'audit:view'
  | 'assistant:use'
  /** Send a test notification to another user. */
  | 'notifications:test'
  /** Photograph one's surroundings at each shift. */
  | 'area_checks:submit'
  /** Review what the model flagged and run the issues. */
  | 'area_checks:review'
  /** Checklist, shifts and settings. */
  | 'area_checks:manage'
  /** Run a stock-take of a location (administrators, managers). */
  | 'verifications:manage'
  | 'contracts:manage'
  | 'tickets:manage'
  /** Rate items' condition - only once made a category expert. */
  | 'conditions:rate'
  /** Rate the condition of every category's items (administrators). */
  | 'conditions:rate_all'
  /** The store catalogue: own department's store (every store with inventory:view_all). */
  | 'stores:view'
  /** Change a store catalogue: managers their own department's, administrators any. */
  | 'stores:manage'

export interface Department {
  id: number
  name: string
  code: string
  /** The hospital it belongs to (a value of the hospital_component list). */
  hospital_component: string | null
  is_active: boolean
}

export interface User {
  id: number
  full_name: string
  username: string
  email: string | null
  role: Role
  department: Department | null
  is_active: boolean
  /** Who deactivated it. A manager may reactivate only accounts they deactivated. */
  deactivated_by_id?: number | null
  created_at: string
  /** Area checks: where the person normally works. */
  location_id: number | null
  area_check_exempt: boolean
  /** Excused until this day has passed (leave), as YYYY-MM-DD. */
  area_check_exempt_until: string | null
  /** The shifts the person works; null = every shift. */
  area_check_shift_ids: number[] | null
  /**
   * Production only: signed in with a default or weak password, so nothing
   * but choosing a new one is allowed (the API refuses everything else).
   */
  must_change_password?: boolean
}

export interface CurrentUser extends User {
  permissions: Permission[]
  /** Category expert: the categories whose items' condition this person rates. */
  expert_category_ids?: number[]
}
