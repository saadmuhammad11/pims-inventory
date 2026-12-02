import { type FormEvent, useState } from 'react'

import { Button, ErrorNote, Modal, SelectField, TextField } from '@/components/ui'
import {
  useAddCategoryExpert,
  useCategoryExperts,
  useRemoveCategoryExpert,
} from '@/features/conditionRatings/api'
import type { Category } from '@/features/reference/api'
import { useUsers } from '@/features/users/api'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

/** Categories & fields: who rates the condition of one category's items. */
export function ExpertsDialog({ category, onClose }: { category: Category; onClose: () => void }) {
  const { tr } = useTr()
  const experts = useCategoryExperts(category.id)
  const add = useAddCategoryExpert()
  const remove = useRemoveCategoryExpert()
  const [search, setSearch] = useState('')
  const [userId, setUserId] = useState('')
  const users = useUsers(search)
  const taken = new Set(experts.data?.map((expert) => expert.user.id))
  const choices = (users.data?.items ?? []).filter(
    // Only managers can be category experts.
    (user) => user.is_active && user.role === 'manager' && !taken.has(user.id),
  )

  function onAdd(event: FormEvent) {
    event.preventDefault()
    add.mutate(
      { user_id: Number(userId), category_id: category.id },
      { onSuccess: () => setUserId('') },
    )
  }

  return (
    <Modal title={tr('Category experts: {category}', { category: category.name })} onClose={onClose}>
      <div className="space-y-4">
        <p className="text-sm text-neutral-600">
          {tr(
            'Only an expert rates the condition of this category’s items, in every department. They are asked to rate each new item. Experts are HODs (Heads of Department); administrators can rate every category.',
          )}
        </p>

        {experts.isError && <ErrorNote>{errorMessage(experts.error)}</ErrorNote>}
        {experts.data?.length === 0 && (
          <p className="rounded-lg bg-warning-50 px-3 py-2 text-sm text-warning-900">
            {tr('No expert yet: the administrators are asked to rate these items.')}
          </p>
        )}
        {experts.data && experts.data.length > 0 && (
          <ul className="divide-y divide-neutral-100 rounded-lg border border-neutral-200">
            {experts.data.map((expert) => (
              <li key={expert.id} className="flex flex-wrap items-center justify-between gap-2 p-3">
                <div className={expert.is_active ? '' : 'opacity-60'}>
                  <div className="text-sm font-medium text-neutral-900">
                    {expert.user.full_name}
                  </div>
                  <div className="text-xs text-neutral-600">
                    <span dir="ltr">{expert.username}</span>
                    {expert.department && ` · ${expert.department}`}
                    {!expert.is_active && ` · ${tr('account deactivated')}`}
                  </div>
                </div>
                <button
                  type="button"
                  className="text-sm font-medium text-danger-700 hover:underline disabled:opacity-60"
                  disabled={remove.isPending}
                  onClick={() => remove.mutate(expert.id)}
                >
                  {tr('Remove')}
                </button>
              </li>
            ))}
          </ul>
        )}
        {remove.isError && <ErrorNote>{errorMessage(remove.error)}</ErrorNote>}

        <form onSubmit={onAdd} className="space-y-3 border-t border-neutral-100 pt-4">
          <TextField
            label={tr('Find a person')}
            placeholder={tr('Name or username')}
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <SelectField
            label={tr('Add an expert')}
            value={userId}
            onChange={(event) => setUserId(event.target.value)}
          >
            <option value="">{tr('Choose an HOD…')}</option>
            {choices.map((user) => (
              <option key={user.id} value={user.id}>
                {user.full_name} ({user.username})
                {user.department ? ` · ${user.department.name}` : ''}
              </option>
            ))}
          </SelectField>
          {add.isError && <ErrorNote>{errorMessage(add.error)}</ErrorNote>}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={!userId || add.isPending}>
              {tr('Add expert')}
            </Button>
            <Button variant="secondary" onClick={onClose}>
              {tr('Close')}
            </Button>
          </div>
        </form>
      </div>
    </Modal>
  )
}
