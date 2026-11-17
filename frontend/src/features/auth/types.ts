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

export interface Department {
  id: number
  name: string
  code: string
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
  created_at: string
}

export interface CurrentUser extends User {
  permissions: Permission[]
}
