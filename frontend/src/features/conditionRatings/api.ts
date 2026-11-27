import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { CurrentUser, Permission } from '@/features/auth/types'
import type { PlanningItem } from '@/features/reports/api'
import { queryString } from '@/features/reports/api'
import { api } from '@/lib/api/client'

// Mirrors the OpenAPI schemas CategoryExpertRead, ConditionRatingRead,
// RateableItem, ConditionAssessment, ConditionRatingSummary.
//
// Condition is rated by category experts (and administrators) only. A new
// item is a rating request for the experts of its category; they may also
// rate any item of their categories, in every department.

interface Person {
  id: number
  full_name: string
}

interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface CategoryExpert {
  id: number
  user: Person
  username: string
  department: string | null
  is_active: boolean
  category: { id: number; name: string; code: string }
  assigned_at: string
}

/** On the item itself (ItemDetail.condition_assessment). */
export interface ConditionAssessment {
  pending: boolean
  rated_by: Person | null
  rated_at: string | null
  note: string | null
  can_rate: boolean
}

export interface ConditionRating {
  id: number
  status: 'pending' | 'rated'
  item: PlanningItem
  category_id: number
  requested_by: Person | null
  requested_at: string
  previous_rating: number | null
  rating: number | null
  note: string | null
  rated_by: Person | null
  rated_at: string | null
  can_rate: boolean
  can_open_item: boolean
}

export interface RateableItem {
  item: PlanningItem
  condition_rating: number | null
  rated_by: Person | null
  rated_at: string | null
  pending: boolean
  can_open_item: boolean
}

type Can = (permission: Permission) => boolean

/** Rates condition at all: an administrator, or a category expert. */
export function isRater(user: CurrentUser | null, can: Can): boolean {
  return can('conditions:rate_all') || (user?.expert_category_ids?.length ?? 0) > 0
}

/** May rate items of this category (mirrors services/condition_ratings.can_rate). */
export function canRate(user: CurrentUser | null, can: Can, categoryId: number): boolean {
  return can('conditions:rate_all') || (user?.expert_category_ids ?? []).includes(categoryId)
}

// --- experts (administrators) --------------------------------------------------------

const EXPERTS_KEY = ['category-experts'] as const

export const useCategoryExperts = (categoryId: number) =>
  useQuery({
    queryKey: [...EXPERTS_KEY, categoryId],
    queryFn: () => api.get<CategoryExpert[]>(`/category-experts?category_id=${categoryId}`),
  })

/** Every current assignment (administrators): the user list's Expert column. */
export const useAllCategoryExperts = (enabled: boolean) =>
  useQuery({
    queryKey: [...EXPERTS_KEY, 'all'],
    queryFn: () => api.get<CategoryExpert[]>('/category-experts'),
    enabled,
  })

/** One person's expert categories (administrators): the Edit user form. */
export const useUserExpertCategories = (userId: number, enabled: boolean) =>
  useQuery({
    queryKey: [...EXPERTS_KEY, 'user', userId],
    queryFn: () => api.get<CategoryExpert[]>(`/category-experts?user_id=${userId}`),
    enabled,
  })

function useExpertMutation<TInput>(mutationFn: (input: TInput) => Promise<unknown>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: EXPERTS_KEY }),
  })
}

export const useAddCategoryExpert = () =>
  useExpertMutation((body: { user_id: number; category_id: number }) =>
    api.post<CategoryExpert>('/category-experts', body),
  )

export const useRemoveCategoryExpert = () =>
  useExpertMutation((id: number) => api.delete<void>(`/category-experts/${id}`))

// --- ratings ------------------------------------------------------------------------

const RATINGS_KEY = ['condition-ratings'] as const

export const useRatingRequests = (status: 'pending' | 'rated', enabled = true) =>
  useQuery({
    queryKey: [...RATINGS_KEY, 'requests', status],
    queryFn: () =>
      api.get<Page<ConditionRating>>(`/condition-ratings${queryString({ status, limit: '100' })}`),
    placeholderData: keepPreviousData,
    enabled,
  })

export const useRateableItems = (
  params: { q?: string; category_id?: string; unrated?: string },
  enabled = true,
) =>
  useQuery({
    queryKey: [...RATINGS_KEY, 'items', params],
    queryFn: () =>
      api.get<Page<RateableItem>>(
        `/condition-ratings/items${queryString({ limit: '100', ...params })}`,
      ),
    placeholderData: keepPreviousData,
    enabled,
  })

export const useRatingSummary = (enabled: boolean) =>
  useQuery({
    queryKey: [...RATINGS_KEY, 'summary'],
    queryFn: () => api.get<{ pending: number }>('/condition-ratings/summary'),
    enabled,
    staleTime: 60_000,
  })

export function useRateItem(itemId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { condition_rating: number; note: string | null }) =>
      api.post<ConditionRating>(`/items/${itemId}/condition-rating`, body),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: RATINGS_KEY }),
        queryClient.invalidateQueries({ queryKey: ['items'] }),
      ]),
  })
}
