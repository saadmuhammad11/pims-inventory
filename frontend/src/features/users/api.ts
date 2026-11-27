import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { Role, User } from '@/features/auth/types'
import { api } from '@/lib/api/client'

interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface UserCreate {
  full_name: string
  username: string
  email: string | null
  password: string
  role: Role
  department_id: number | null
  /** Category expert (administrators only): the categories this person rates. */
  expert_category_ids?: number[]
}

export type UserUpdate = Partial<{
  full_name: string
  email: string | null
  role: Role
  department_id: number | null
  is_active: boolean
  location_id: number | null
  area_check_exempt: boolean
  area_check_exempt_until: string | null
  /** Replaces the person's expert categories ([] = no longer an expert). */
  expert_category_ids: number[]
  area_check_shift_ids: number[] | null
}>

const USERS_KEY = ['users'] as const

export function useUsers(search: string) {
  return useQuery({
    queryKey: [...USERS_KEY, { search }],
    queryFn: () => {
      const params = new URLSearchParams({ limit: '200' })
      if (search) params.set('q', search)
      return api.get<Page<User>>(`/users?${params}`)
    },
    placeholderData: (previous) => previous, // keep the list visible while typing
  })
}

function useUserMutation<TInput>(mutationFn: (input: TInput) => Promise<unknown>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: USERS_KEY }),
        // The user forms also choose category experts.
        queryClient.invalidateQueries({ queryKey: ['category-experts'] }),
      ]),
  })
}

export const useCreateUser = () =>
  useUserMutation((body: UserCreate) => api.post<User>('/users', body))

export const useUpdateUser = () =>
  useUserMutation(({ id, ...body }: UserUpdate & { id: number }) =>
    api.patch<User>(`/users/${id}`, body),
  )

export const useResetPassword = () =>
  useUserMutation(({ id, newPassword }: { id: number; newPassword: string }) =>
    api.post<void>(`/users/${id}/reset-password`, { new_password: newPassword }),
  )
