import { type FormEvent, useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, SelectField, TextField } from '@/components/ui'
import type { Role, User } from '@/features/auth/types'
import { useAuth } from '@/features/auth/useAuth'
import { useDepartments } from '@/features/reference/api'
import {
  useCreateUser,
  useResetPassword,
  useUpdateUser,
  useUsers,
} from '@/features/users/api'
import { errorMessage } from '@/lib/api/client'

type Dialog =
  | { kind: 'create' }
  | { kind: 'edit'; user: User }
  | { kind: 'reset'; user: User }
  | { kind: 'toggle'; user: User }

function DepartmentSelect({
  value,
  onChange,
}: {
  value: string
  onChange: (value: string) => void
}) {
  const { data: departments } = useDepartments()
  return (
    <SelectField label="Department" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">No department</option>
      {departments?.map((department) => (
        <option key={department.id} value={department.id}>
          {department.name}
        </option>
      ))}
    </SelectField>
  )
}

function RoleSelect({
  value,
  onChange,
  disabled,
}: {
  value: Role
  onChange: (value: Role) => void
  disabled?: boolean
}) {
  return (
    <SelectField
      label="Role"
      value={value}
      disabled={disabled}
      hint={disabled ? 'You cannot change your own role.' : undefined}
      onChange={(e) => onChange(e.target.value as Role)}
    >
      <option value="staff">Staff</option>
      <option value="manager">Manager (one per department)</option>
      <option value="admin">Admin</option>
    </SelectField>
  )
}

function FormActions({
  onCancel,
  submitLabel,
  pending,
  danger,
}: {
  onCancel: () => void
  submitLabel: string
  pending: boolean
  danger?: boolean
}) {
  return (
    <div className="flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end">
      <Button variant="secondary" onClick={onCancel}>
        Cancel
      </Button>
      <Button type="submit" variant={danger ? 'danger' : 'primary'} disabled={pending}>
        {pending ? 'Saving…' : submitLabel}
      </Button>
    </div>
  )
}

function CreateUserForm({ onClose }: { onClose: () => void }) {
  // A department manager adds staff to their own department: nothing to choose.
  const anyUser = useAuth().can('users:manage')
  const createUser = useCreateUser()
  const [fullName, setFullName] = useState('')
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<Role>('staff')
  const [departmentId, setDepartmentId] = useState('')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    createUser.mutate(
      {
        full_name: fullName,
        username,
        email: email.trim() || null,
        password,
        role,
        department_id: departmentId ? Number(departmentId) : null,
      },
      { onSuccess: onClose },
    )
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <TextField label="Full name" required value={fullName} onChange={(e) => setFullName(e.target.value)} />
      <TextField
        label="Username"
        required
        minLength={3}
        autoCapitalize="none"
        autoComplete="off"
        hint="Letters, numbers, dot, dash and underscore."
        value={username}
        onChange={(e) => setUsername(e.target.value)}
      />
      <TextField
        label="Email (optional)"
        type="email"
        autoComplete="off"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
      />
      <TextField
        label="Initial password"
        type="text"
        required
        minLength={8}
        autoComplete="off"
        hint="At least 8 characters. Give it to the user and ask them to change it."
        value={password}
        onChange={(e) => setPassword(e.target.value)}
      />
      {anyUser ? (
        <>
          <RoleSelect value={role} onChange={setRole} />
          <DepartmentSelect value={departmentId} onChange={setDepartmentId} />
        </>
      ) : (
        <p className="text-sm text-neutral-600">They will join your department as staff.</p>
      )}
      <ErrorNote>{createUser.isError && errorMessage(createUser.error)}</ErrorNote>
      <FormActions onCancel={onClose} submitLabel="Create user" pending={createUser.isPending} />
    </form>
  )
}

function EditUserForm({ user, onClose }: { user: User; onClose: () => void }) {
  const { user: me, can } = useAuth()
  const anyUser = can('users:manage')
  const updateUser = useUpdateUser()
  const [fullName, setFullName] = useState(user.full_name)
  const [email, setEmail] = useState(user.email ?? '')
  const [role, setRole] = useState<Role>(user.role)
  const [departmentId, setDepartmentId] = useState(String(user.department?.id ?? ''))

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    updateUser.mutate(
      {
        id: user.id,
        full_name: fullName,
        email: email.trim() || null,
        role,
        department_id: departmentId ? Number(departmentId) : null,
      },
      { onSuccess: onClose },
    )
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <TextField label="Username" value={user.username} disabled readOnly />
      <TextField label="Full name" required value={fullName} onChange={(e) => setFullName(e.target.value)} />
      <TextField
        label="Email (optional)"
        type="email"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
      />
      {anyUser && (
        <>
          <RoleSelect value={role} onChange={setRole} disabled={me?.id === user.id} />
          <DepartmentSelect value={departmentId} onChange={setDepartmentId} />
        </>
      )}
      <ErrorNote>{updateUser.isError && errorMessage(updateUser.error)}</ErrorNote>
      <FormActions onCancel={onClose} submitLabel="Save changes" pending={updateUser.isPending} />
    </form>
  )
}

function ResetPasswordForm({ user, onClose }: { user: User; onClose: () => void }) {
  const resetPassword = useResetPassword()
  const [password, setPassword] = useState('')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    resetPassword.mutate({ id: user.id, newPassword: password }, { onSuccess: onClose })
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <p className="text-sm text-neutral-600">
        Set a new password for <strong>{user.full_name}</strong>. They will be signed out on all
        devices.
      </p>
      <TextField
        label="New password"
        type="text"
        required
        minLength={8}
        autoComplete="off"
        hint="At least 8 characters."
        value={password}
        onChange={(e) => setPassword(e.target.value)}
      />
      <ErrorNote>{resetPassword.isError && errorMessage(resetPassword.error)}</ErrorNote>
      <FormActions onCancel={onClose} submitLabel="Reset password" pending={resetPassword.isPending} />
    </form>
  )
}

function ToggleActiveForm({ user, onClose }: { user: User; onClose: () => void }) {
  const updateUser = useUpdateUser()
  const deactivating = user.is_active

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    updateUser.mutate({ id: user.id, is_active: !user.is_active }, { onSuccess: onClose })
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <p className="text-sm text-neutral-600">
        {deactivating ? (
          <>
            <strong>{user.full_name}</strong> will be signed out immediately and will not be able to
            sign in. Their records and history are kept. You can reactivate them at any time.
          </>
        ) : (
          <>
            <strong>{user.full_name}</strong> will be able to sign in again with their existing
            password.
          </>
        )}
      </p>
      <ErrorNote>{updateUser.isError && errorMessage(updateUser.error)}</ErrorNote>
      <FormActions
        onCancel={onClose}
        submitLabel={deactivating ? 'Deactivate user' : 'Reactivate user'}
        pending={updateUser.isPending}
        danger={deactivating}
      />
    </form>
  )
}

function StatusBadge({ active }: { active: boolean }) {
  return (
    <span
      className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${
        active ? 'bg-success-50 text-success-700' : 'bg-neutral-100 text-neutral-600'
      }`}
    >
      {active ? 'Active' : 'Deactivated'}
    </span>
  )
}

const LINK = 'text-sm font-medium text-primary-600 hover:underline disabled:text-neutral-400 disabled:no-underline'

function RowActions({ user, open }: { user: User; open: (dialog: Dialog) => void }) {
  const { user: me, can } = useAuth()
  const isSelf = me?.id === user.id
  // A department manager's own account is looked after by an administrator.
  if (isSelf && !can('users:manage')) {
    return <span className="text-xs text-neutral-500">You (manager)</span>
  }
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-2">
      <button type="button" className={LINK} onClick={() => open({ kind: 'edit', user })}>
        Edit
      </button>
      <button type="button" className={LINK} onClick={() => open({ kind: 'reset', user })}>
        Reset password
      </button>
      <button
        type="button"
        className={LINK}
        disabled={isSelf}
        title={isSelf ? 'You cannot deactivate yourself' : undefined}
        onClick={() => open({ kind: 'toggle', user })}
      >
        {user.is_active ? 'Deactivate' : 'Reactivate'}
      </button>
    </div>
  )
}

const DIALOG_TITLES: Record<Dialog['kind'], string> = {
  create: 'Add user',
  edit: 'Edit user',
  reset: 'Reset password',
  toggle: 'Change access',
}

export function UsersPage() {
  const { can, user: me } = useAuth()
  const anyUser = can('users:manage')
  const [search, setSearch] = useState('')
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const { data, isPending, isError, error } = useUsers(search.trim())
  const close = () => setDialog(null)
  const users = data?.items ?? []

  return (
    <>
      <PageHeader
        title={anyUser ? 'Users' : 'My team'}
        description={
          anyUser
            ? 'Who can sign in, and what they can do.'
            : `The staff of ${me?.department?.name ?? 'your department'}. You can add staff, reset passwords and deactivate accounts.`
        }
      />

      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <input
          type="search"
          placeholder="Search name or username"
          aria-label="Search users"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full rounded-lg border border-neutral-300 bg-white px-3 py-2.5 text-base focus:border-secondary-600 focus:outline-2 focus:outline-secondary-600/30 sm:max-w-xs sm:text-sm"
        />
        <Button onClick={() => setDialog({ kind: 'create' })}>Add user</Button>
      </div>

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">Loading…</p>}
      {data && users.length === 0 && (
        <p className="rounded-xl border border-dashed border-neutral-300 p-8 text-center text-sm text-neutral-600">
          No users match “{search}”.
        </p>
      )}

      {/* Phones: one card per user */}
      <ul className="space-y-3 md:hidden">
        {users.map((user) => (
          <li key={user.id} className="rounded-xl border border-neutral-200 bg-white p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="truncate font-medium text-neutral-900">{user.full_name}</div>
                <div className="truncate text-sm text-neutral-500">{user.username}</div>
              </div>
              <StatusBadge active={user.is_active} />
            </div>
            <div className="mt-2 text-sm text-neutral-600 capitalize">
              {user.role} · {user.department?.name ?? 'No department'}
            </div>
            <div className="mt-3 border-t border-neutral-100 pt-3">
              <RowActions user={user} open={setDialog} />
            </div>
          </li>
        ))}
      </ul>

      {/* Tablets and up: table */}
      {users.length > 0 && (
        <div className="hidden overflow-x-auto rounded-xl border border-neutral-200 bg-white md:block">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-neutral-200 bg-neutral-50 text-xs text-neutral-500 uppercase">
              <tr>
                <th className="px-4 py-3 font-medium">Name</th>
                <th className="px-4 py-3 font-medium">Role</th>
                <th className="px-4 py-3 font-medium">Department</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {users.map((user) => (
                <tr key={user.id} className={user.is_active ? '' : 'bg-neutral-50/60'}>
                  <td className="px-4 py-3">
                    <div className="font-medium text-neutral-900">{user.full_name}</div>
                    <div className="text-neutral-500">{user.username}</div>
                  </td>
                  <td className="px-4 py-3 text-neutral-700 capitalize">{user.role}</td>
                  <td className="px-4 py-3 text-neutral-700">{user.department?.name ?? '—'}</td>
                  <td className="px-4 py-3">
                    <StatusBadge active={user.is_active} />
                  </td>
                  <td className="px-4 py-3">
                    <RowActions user={user} open={setDialog} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {dialog && (
        <Modal title={DIALOG_TITLES[dialog.kind]} onClose={close}>
          {dialog.kind === 'create' && <CreateUserForm onClose={close} />}
          {dialog.kind === 'edit' && <EditUserForm user={dialog.user} onClose={close} />}
          {dialog.kind === 'reset' && <ResetPasswordForm user={dialog.user} onClose={close} />}
          {dialog.kind === 'toggle' && <ToggleActiveForm user={dialog.user} onClose={close} />}
        </Modal>
      )}
    </>
  )
}
