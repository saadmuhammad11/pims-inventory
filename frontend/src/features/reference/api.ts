import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { Department } from '@/features/auth/types'
import { api } from '@/lib/api/client'
import { type Tr, trNow } from '@/lib/i18n/tr'

// Mirrors the OpenAPI schemas CategoryRead, CategoryFieldRead, LocationRead.

export type FieldType = 'text' | 'number' | 'date' | 'select' | 'boolean'

export interface CategoryField {
  id: number
  key: string
  label: string
  field_type: FieldType
  options: string[] | null
  is_required: boolean
  ai_extractable: boolean
  /** Shown under the input in forms. */
  help_text: string | null
  display_order: number
  is_active: boolean
}

export interface Category {
  id: number
  name: string
  code: string
  description: string | null
  is_active: boolean
  fields: CategoryField[]
  /** Items ever registered in this category (deleted ones included). */
  item_count: number
  /** True once items exist: asset ids contain the code, so it cannot change. */
  code_locked: boolean
  /** Critical medical equipment: tracked in the downtime report. */
  is_critical: boolean
  /** Replacement planning: expected years of service. */
  useful_life_years: number | null
  /** What one new unit costs today (PKR, as a decimal string); null = purchase cost + inflation. */
  replacement_cost: string | null
}

export interface Location {
  id: number
  department_id: number
  block: string
  /** The ward or unit it is part of (Pharmacy, Medical Ward 3, ...). Null = none. */
  unit?: string | null
  floor: string
  room: string | null
  /** What kind of place it is (area checks). Null = not set. */
  area_type: string | null
  is_active: boolean
}

const REFERENCE_STALE_MS = 5 * 60_000

export function useDepartments() {
  return useQuery({
    queryKey: ['departments'],
    queryFn: () => api.get<Department[]>('/departments'),
    staleTime: REFERENCE_STALE_MS,
  })
}

export function useCategories() {
  return useQuery({
    queryKey: ['categories'],
    queryFn: () => api.get<Category[]>('/categories'),
    staleTime: REFERENCE_STALE_MS,
  })
}

/** Locations of one department; disabled until a department is chosen. */
export function useLocations(departmentId: number | null) {
  return useQuery({
    queryKey: ['locations', departmentId],
    queryFn: () => api.get<Location[]>(`/locations?department_id=${departmentId}`),
    enabled: departmentId !== null,
    staleTime: REFERENCE_STALE_MS,
  })
}

/** Floors the inventory lists did not record are stored as this. */
export const FLOOR_NOT_RECORDED = 'Not recorded'

/** "Main Hospital Building, Pharmacy, Floor 1st, Office": block, unit, floor, room. */
export function locationLabel(
  location: Pick<Location, 'block' | 'unit' | 'floor' | 'room'>,
  tr: Tr = trNow,
): string {
  const floor =
    location.floor && location.floor !== FLOOR_NOT_RECORDED
      ? tr('Floor {floor}', { floor: location.floor })
      : null
  return [location.block, location.unit, floor, location.room].filter(Boolean).join(', ')
}

/**
 * Where an item is, for display: its location when one is defined, else
 * "Location not defined" (the owner, 2026-11-27). Takes a location object
 * or the ready-made text of a planning row (`PlanningItem.location`).
 */
export function placeLabel(
  location: Pick<Location, 'block' | 'unit' | 'floor' | 'room'> | string | null | undefined,
  tr: Tr = trNow,
): string {
  if (!location) return tr('Location not defined')
  if (typeof location === 'string') return location.replace(/, Floor Not recorded/g, '')
  return locationLabel(location, tr)
}

// --- administration (needs the reference:manage permission) -------------------------
//
// The admin screens read the same endpoints with include_inactive=true, so
// deactivated categories, fields, departments and locations stay manageable.
// Their query keys start with the same word as the form queries above, so one
// invalidation refreshes both.

const ADMIN_CATEGORIES_KEY = ['categories', 'all'] as const

export function useAdminCategories() {
  return useQuery({
    queryKey: ADMIN_CATEGORIES_KEY,
    queryFn: () => api.get<Category[]>('/categories?include_inactive=true'),
  })
}

export function useAdminDepartments() {
  return useQuery({
    queryKey: ['departments', 'all'],
    queryFn: () => api.get<Department[]>('/departments?include_inactive=true'),
  })
}

export function useAdminLocations(departmentId: number) {
  return useQuery({
    queryKey: ['locations', departmentId, 'all'],
    queryFn: () =>
      api.get<Location[]>(`/locations?department_id=${departmentId}&include_inactive=true`),
  })
}

function useReferenceMutation<TInput, TResult>(
  key: 'categories' | 'departments' | 'locations',
  mutationFn: (input: TInput) => Promise<TResult>,
) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [key] }),
  })
}

export interface CategoryInput {
  name: string
  code: string
  description: string | null
  is_critical: boolean
  useful_life_years: number | null
  replacement_cost: string | null
}

export const useCreateCategory = () =>
  useReferenceMutation('categories', (body: CategoryInput) =>
    api.post<Category>('/categories', body),
  )

export const useUpdateCategory = () =>
  useReferenceMutation(
    'categories',
    ({ id, ...body }: Partial<CategoryInput & { is_active: boolean }> & { id: number }) =>
      api.patch<Category>(`/categories/${id}`, body),
  )

export interface FieldInput {
  label: string
  field_type: FieldType
  options: string[] | null
  is_required: boolean
  ai_extractable: boolean
  help_text: string | null
}

export const useCreateField = (categoryId: number) =>
  useReferenceMutation('categories', (body: FieldInput & { key?: string }) =>
    api.post<CategoryField>(`/categories/${categoryId}/fields`, body),
  )

export type FieldUpdate = Partial<FieldInput> & {
  is_active?: boolean
  /** Required by the API when items hold values the change would convert. */
  confirm_conversion?: boolean
}

export const useUpdateField = () =>
  useReferenceMutation('categories', ({ id, ...body }: FieldUpdate & { id: number }) =>
    api.patch<CategoryField>(`/category-fields/${id}`, body),
  )

/** Saves a new field order. The list shows it at once and rolls back on failure. */
export function useReorderFields(categoryId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (fieldIds: number[]) =>
      api.put<CategoryField[]>(`/categories/${categoryId}/fields/order`, { field_ids: fieldIds }),
    onMutate: async (fieldIds) => {
      await queryClient.cancelQueries({ queryKey: ADMIN_CATEGORIES_KEY })
      const previous = queryClient.getQueryData<Category[]>(ADMIN_CATEGORIES_KEY)
      queryClient.setQueryData<Category[]>(ADMIN_CATEGORIES_KEY, (categories) =>
        categories?.map((category) =>
          category.id === categoryId
            ? { ...category, fields: sortByIds(category.fields, fieldIds) }
            : category,
        ),
      )
      return { previous }
    },
    onError: (_error, _fieldIds, context) =>
      queryClient.setQueryData(ADMIN_CATEGORIES_KEY, context?.previous),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['categories'] }),
  })
}

export function sortByIds<T extends { id: number }>(rows: T[], ids: number[]): T[] {
  const position = new Map(ids.map((id, index) => [id, index]))
  return [...rows].sort(
    (a, b) => (position.get(a.id) ?? ids.length) - (position.get(b.id) ?? ids.length),
  )
}

export interface FieldUsage {
  /** Items holding a value for the field - what a type change would touch. */
  items_with_value: number
  /** The most common stored values. */
  values: { value: string | number | boolean; items: number }[]
}

export function useFieldUsage(fieldId: number | null) {
  return useQuery({
    queryKey: ['categories', 'field-usage', fieldId],
    queryFn: () => api.get<FieldUsage>(`/category-fields/${fieldId}/usage`),
    enabled: fieldId !== null,
    staleTime: 0,
  })
}

export const useCreateDepartment = () =>
  useReferenceMutation(
    'departments',
    (body: { name: string; code: string; hospital_component: string | null }) =>
      api.post<Department>('/departments', body),
  )

export const useUpdateDepartment = () =>
  useReferenceMutation(
    'departments',
    ({
      id,
      ...body
    }: Partial<{
      name: string
      code: string
      hospital_component: string | null
      is_active: boolean
    }> & { id: number }) =>
      api.patch<Department>(`/departments/${id}`, body),
  )

export interface LocationInput {
  block: string
  unit: string | null
  floor: string
  room: string | null
}

export const useCreateLocation = () =>
  useReferenceMutation('locations', (body: LocationInput & { department_id: number }) =>
    api.post<Location>('/locations', body),
  )

export const useUpdateLocation = () =>
  useReferenceMutation(
    'locations',
    ({ id, ...body }: Partial<LocationInput & { is_active: boolean }> & { id: number }) =>
      api.patch<Location>(`/locations/${id}`, body),
  )
