// Mirrors the OpenAPI schemas (UserRead, CurrentUserRead, DepartmentRead).

export type Role = 'admin' | 'staff'

/** Permission strings as returned by GET /auth/me. Gate UI on these, not on the role. */
export type Permission =
  | 'inventory:view'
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
  | 'reference:manage'
  | 'reports:view'
  | 'exports:create'
  | 'alerts:manage'
  | 'audit:view'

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
