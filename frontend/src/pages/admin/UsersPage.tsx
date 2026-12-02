import { type FormEvent, useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, PartialList, SelectField, TextField } from '@/components/ui'
import type { Role, User } from '@/features/auth/types'
import { useAuth } from '@/features/auth/useAuth'
import {
  useAllCategoryExperts,
  useUserExpertCategories,
} from '@/features/conditionRatings/api'
import { useCategories, useDepartments } from '@/features/reference/api'
import {
  useCreateUser,
  useResetPassword,
  useUpdateUser,
  useUsers,
} from '@/features/users/api'
import { useDebounced } from '@/lib/hooks/useDebounced'
import { errorMessage } from '@/lib/api/client'
import { msg, type Tr, useTr } from '@/lib/i18n/tr'

const ROLE_LABEL: Record<Role, string> = {
  staff: msg('Staff'),
  manager: msg('HOD'),
  admin: msg('Admin'),
}

/** A translated sentence with the person's name in bold where `{name}` stands. */
function withName(tr: Tr, text: string, name: string) {
  const [before, after] = tr(text, { name: '\u0000' }).split('\u0000')
  return (
    <>
      {before}
      <strong>{name}</strong>
      {after}
    </>
  )
}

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
  const { tr } = useTr()
  const { data: departments } = useDepartments()
  return (
    <SelectField label={tr('Department')} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{tr('No department')}</option>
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
  const { tr } = useTr()
  return (
    <SelectField
      label={tr('Role')}
      value={value}
      disabled={disabled}
      hint={disabled ? tr('You cannot change your own role.') : undefined}
      onChange={(e) => onChange(e.target.value as Role)}
    >
      <option value="staff">{tr('Staff')}</option>
      <option value="manager">{tr('HOD - Head of Department (one per department)')}</option>
      <option value="admin">{tr('Admin')}</option>
    </SelectField>
  )
}

/** Category expert: the categories whose items' condition this person rates
 * (every department). Only managers can be experts: shown for that role only. */
function ExpertCategoriesField({
  role,
  value,
  onChange,
}: {
  role: Role
  value: number[]
  onChange: (value: number[]) => void
}) {
  const { tr } = useTr()
  const { data: categories } = useCategories()
  if (role !== 'manager') return null
  const toggle = (id: number) =>
    onChange(value.includes(id) ? value.filter((other) => other !== id) : [...value, id])
  return (
    <fieldset>
      <legend className="mb-1 text-sm font-medium text-neutral-700">
        {tr('Category expert for')}
      </legend>
      <p className="mb-2 text-xs text-neutral-500">
        {tr(
          'Only experts rate condition. Tick the categories this HOD will rate, in every department. Leave empty if they are not an expert.',
        )}
      </p>
      <div className="max-h-48 space-y-1 overflow-y-auto rounded-lg border border-neutral-200 p-2">
        {categories?.map((category) => (
          <label key={category.id} className="flex items-center gap-2 text-sm text-neutral-800">
            <input
              type="checkbox"
              className="size-4 accent-secondary-600"
              checked={value.includes(category.id)}
              onChange={() => toggle(category.id)}
            />
            {category.name}
          </label>
        ))}
      </div>
    </fieldset>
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
  const { tr } = useTr()
  return (
    <div className="flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end">
      <Button variant="secondary" onClick={onCancel}>
        {tr('Cancel')}
      </Button>
      <Button type="submit" variant={danger ? 'danger' : 'primary'} disabled={pending}>
        {pending ? tr('Saving…') : submitLabel}
      </Button>
    </div>
  )
}

function CreateUserForm({ onClose }: { onClose: () => void }) {
  // A department manager adds staff to their own department: nothing to choose.
  const { tr } = useTr()
  const anyUser = useAuth().can('users:manage')
  const createUser = useCreateUser()
  const [fullName, setFullName] = useState('')
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<Role>('staff')
  const [departmentId, setDepartmentId] = useState('')
  const [experts, setExperts] = useState<number[]>([])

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
        ...(anyUser && role === 'manager' && experts.length ? { expert_category_ids: experts } : {}),
      },
      { onSuccess: onClose },
    )
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <TextField label={tr('Full name')} required value={fullName} onChange={(e) => setFullName(e.target.value)} />
      <TextField
        label={tr('Username')}
        required
        minLength={3}
        autoCapitalize="none"
        autoComplete="off"
        hint={tr('Letters, numbers, dot, dash and underscore.')}
        value={username}
        onChange={(e) => setUsername(e.target.value)}
      />
      <TextField
        label={tr('Email (optional)')}
        type="email"
        autoComplete="off"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
      />
      <TextField
        label={tr('Initial password')}
        type="text"
        required
        minLength={8}
        autoComplete="off"
        hint={tr('At least 8 characters. Give it to the user and ask them to change it.')}
        value={password}
        onChange={(e) => setPassword(e.target.value)}
      />
      {anyUser ? (
        <>
          <RoleSelect value={role} onChange={setRole} />
          <DepartmentSelect value={departmentId} onChange={setDepartmentId} />
          <ExpertCategoriesField role={role} value={experts} onChange={setExperts} />
        </>
      ) : (
        <p className="text-sm text-neutral-600">{tr('They will join your department as staff.')}</p>
      )}
      <ErrorNote>{createUser.isError && errorMessage(createUser.error)}</ErrorNote>
      <FormActions onCancel={onClose} submitLabel={tr('Create user')} pending={createUser.isPending} />
    </form>
  )
}

function EditUserForm({ user, onClose }: { user: User; onClose: () => void }) {
  const { tr } = useTr()
  const { user: me, can } = useAuth()
  const anyUser = can('users:manage')
  const updateUser = useUpdateUser()
  const [fullName, setFullName] = useState(user.full_name)
  const [email, setEmail] = useState(user.email ?? '')
  const [role, setRole] = useState<Role>(user.role)
  const [departmentId, setDepartmentId] = useState(String(user.department?.id ?? ''))
  const current = useUserExpertCategories(user.id, anyUser).data
  const [experts, setExperts] = useState<number[] | null>(null) // null = not changed
  const shownExperts = experts ?? current?.map((expert) => expert.category.id) ?? []

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    updateUser.mutate(
      {
        id: user.id,
        full_name: fullName,
        email: email.trim() || null,
        role,
        department_id: departmentId ? Number(departmentId) : null,
        // Changing a manager to another role ends their categories on the server.
        ...(experts !== null && role === 'manager' ? { expert_category_ids: experts } : {}),
      },
      { onSuccess: onClose },
    )
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <TextField label={tr('Username')} value={user.username} disabled readOnly />
      <TextField label={tr('Full name')} required value={fullName} onChange={(e) => setFullName(e.target.value)} />
      <TextField
        label={tr('Email (optional)')}
        type="email"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
      />
      {anyUser && (
        <>
          <RoleSelect value={role} onChange={setRole} disabled={me?.id === user.id} />
          <DepartmentSelect value={departmentId} onChange={setDepartmentId} />
          <ExpertCategoriesField role={role} value={shownExperts} onChange={setExperts} />
        </>
      )}
      <ErrorNote>{updateUser.isError && errorMessage(updateUser.error)}</ErrorNote>
      <FormActions onCancel={onClose} submitLabel={tr('Save changes')} pending={updateUser.isPending} />
    </form>
  )
}

function ResetPasswordForm({ user, onClose }: { user: User; onClose: () => void }) {
  const { tr } = useTr()
  const resetPassword = useResetPassword()
  const [password, setPassword] = useState('')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    resetPassword.mutate({ id: user.id, newPassword: password }, { onSuccess: onClose })
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <p className="text-sm text-neutral-600">
        {withName(
          tr,
          'Set a new password for {name}. They will be signed out on all devices.',
          user.full_name,
        )}
      </p>
      <TextField
        label={tr('New password')}
        type="text"
        required
        minLength={8}
        autoComplete="off"
        hint={tr('At least 8 characters.')}
        value={password}
        onChange={(e) => setPassword(e.target.value)}
      />
      <ErrorNote>{resetPassword.isError && errorMessage(resetPassword.error)}</ErrorNote>
      <FormActions onCancel={onClose} submitLabel={tr('Reset password')} pending={resetPassword.isPending} />
    </form>
  )
}

function ToggleActiveForm({ user, onClose }: { user: User; onClose: () => void }) {
  const { tr } = useTr()
  const updateUser = useUpdateUser()
  const deactivating = user.is_active

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    updateUser.mutate({ id: user.id, is_active: !user.is_active }, { onSuccess: onClose })
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <p className="text-sm text-neutral-600">
        {deactivating
          ? withName(
              tr,
              '{name} will be signed out immediately and will not be able to sign in. Their records and history are kept. You can reactivate them at any time.',
              user.full_name,
            )
          : withName(
              tr,
              '{name} will be able to sign in again with their existing password.',
              user.full_name,
            )}
      </p>
      <ErrorNote>{updateUser.isError && errorMessage(updateUser.error)}</ErrorNote>
      <FormActions
        onCancel={onClose}
        submitLabel={deactivating ? tr('Deactivate user') : tr('Reactivate user')}
        pending={updateUser.isPending}
        danger={deactivating}
      />
    </form>
  )
}

function StatusBadge({ active }: { active: boolean }) {
  const { tr } = useTr()
  return (
    <span
      className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${
        active ? 'bg-success-50 text-success-700' : 'bg-neutral-100 text-neutral-600'
      }`}
    >
      {active ? tr('Active') : tr('Deactivated')}
    </span>
  )
}

const LINK = 'text-sm font-medium text-primary-600 hover:underline disabled:text-neutral-400 disabled:no-underline'

function RowActions({ user, open }: { user: User; open: (dialog: Dialog) => void }) {
  const { tr } = useTr()
  const { user: me, can } = useAuth()
  const isSelf = me?.id === user.id
  // Same rule as the API: a manager reactivates only accounts they deactivated.
  const adminOnlyReactivation =
    !user.is_active && !can('users:manage') && user.deactivated_by_id !== me?.id
  // A department manager's own account is looked after by an administrator.
  if (isSelf && !can('users:manage')) {
    return <span className="text-xs text-neutral-500">{tr('You (HOD)')}</span>
  }
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-2">
      <button type="button" className={LINK} onClick={() => open({ kind: 'edit', user })}>
        {tr('Edit')}
      </button>
      <button type="button" className={LINK} onClick={() => open({ kind: 'reset', user })}>
        {tr('Reset password')}
      </button>
      <button
        type="button"
        className={LINK}
        disabled={isSelf || adminOnlyReactivation}
        title={
          isSelf
            ? tr('You cannot deactivate yourself')
            : adminOnlyReactivation
              ? tr('Only an administrator can reactivate this account')
              : undefined
        }
        onClick={() => open({ kind: 'toggle', user })}
      >
        {user.is_active ? tr('Deactivate') : tr('Reactivate')}
      </button>
    </div>
  )
}

const DIALOG_TITLES: Record<Dialog['kind'], string> = {
  create: msg('Add user'),
  edit: msg('Edit user'),
  reset: msg('Reset password'),
  toggle: msg('Change access'),
}

export function UsersPage() {
  const { tr } = useTr()
  const { can, user: me } = useAuth()
  const anyUser = can('users:manage')
  const [search, setSearch] = useState('')
  const [dialog, setDialog] = useState<Dialog | null>(null)
  // One request per pause in typing, not per key.
  const { data, isPending, isError, error } = useUsers(useDebounced(search.trim(), 300))
  const close = () => setDialog(null)
  const users = data?.items ?? []
  // Who rates the condition of which categories (administrators only).
  const canExperts = can('reference:manage')
  const allExperts = useAllCategoryExperts(canExperts).data
  const expertsOf = new Map<number, string>()
  for (const expert of allExperts ?? []) {
    const before = expertsOf.get(expert.user.id)
    expertsOf.set(expert.user.id, before ? `${before}, ${expert.category.name}` : expert.category.name)
  }

  return (
    <>
      <PageHeader
        title={anyUser ? tr('Users') : tr('My team')}
        description={
          anyUser
            ? tr('Who can sign in, and what they can do.')
            : tr(
                'The staff of {department}. You can add staff, reset passwords and deactivate accounts.',
                { department: me?.department?.name ?? tr('your department') },
              )
        }
      />

      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <input
          type="search"
          placeholder={tr('Search name or username')}
          aria-label={tr('Search users')}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full rounded-lg border border-neutral-300 bg-white px-3 py-2.5 text-base focus:border-secondary-600 focus:outline-2 focus:outline-secondary-600/30 sm:max-w-xs sm:text-sm"
        />
        <Button onClick={() => setDialog({ kind: 'create' })}>{tr('Add user')}</Button>
      </div>

      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      <PartialList page={data} />
      {data && users.length === 0 && (
        <p className="rounded-xl border border-dashed border-neutral-300 p-8 text-center text-sm text-neutral-600">
          {tr('No users match “{search}”.', { search })}
        </p>
      )}

      {/* Phones: one card per user */}
      <ul className="space-y-3 md:hidden">
        {users.map((user) => (
          <li key={user.id} className="rounded-xl border border-neutral-200 bg-white p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="truncate font-medium text-neutral-900">{user.full_name}</div>
                <div className="truncate text-sm text-neutral-500">
                  <span dir="ltr">{user.username}</span>
                </div>
              </div>
              <StatusBadge active={user.is_active} />
            </div>
            <div className="mt-2 text-sm text-neutral-600">
              {tr(ROLE_LABEL[user.role])} · {user.department?.name ?? tr('No department')}
            </div>
            {expertsOf.get(user.id) && (
              <div className="mt-1 text-xs text-neutral-600">
                {tr('Expert for: {categories}', { categories: expertsOf.get(user.id)! })}
              </div>
            )}
            <div className="mt-3 border-t border-neutral-100 pt-3">
              <RowActions user={user} open={setDialog} />
            </div>
          </li>
        ))}
      </ul>

      {/* Tablets and up: table */}
      {users.length > 0 && (
        <div className="hidden overflow-x-auto rounded-xl border border-neutral-200 bg-white md:block">
          <table className="w-full text-start text-sm">
            <thead className="border-b border-neutral-200 bg-neutral-50 text-xs text-neutral-500 uppercase">
              <tr>
                <th className="px-4 py-3 font-medium">{tr('Name')}</th>
                <th className="px-4 py-3 font-medium">{tr('Role')}</th>
                <th className="px-4 py-3 font-medium">{tr('Department')}</th>
                {canExperts && (
                  <th className="px-4 py-3 font-medium">{tr('Category expert for')}</th>
                )}
                <th className="px-4 py-3 font-medium">{tr('Status')}</th>
                <th className="px-4 py-3 font-medium">{tr('Actions')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {users.map((user) => (
                <tr key={user.id} className={user.is_active ? '' : 'bg-neutral-50/60'}>
                  <td className="px-4 py-3">
                    <div className="font-medium text-neutral-900">{user.full_name}</div>
                    <div className="text-neutral-500">
                      <span dir="ltr">{user.username}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3 text-neutral-700">{tr(ROLE_LABEL[user.role])}</td>
                  <td className="px-4 py-3 text-neutral-700">{user.department?.name ?? '—'}</td>
                  {canExperts && (
                    <td className="px-4 py-3 text-neutral-700">{expertsOf.get(user.id) ?? '—'}</td>
                  )}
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
        <Modal title={tr(DIALOG_TITLES[dialog.kind])} onClose={close}>
          {dialog.kind === 'create' && <CreateUserForm onClose={close} />}
          {dialog.kind === 'edit' && <EditUserForm user={dialog.user} onClose={close} />}
          {dialog.kind === 'reset' && <ResetPasswordForm user={dialog.user} onClose={close} />}
          {dialog.kind === 'toggle' && <ToggleActiveForm user={dialog.user} onClose={close} />}
        </Modal>
      )}
    </>
  )
}
