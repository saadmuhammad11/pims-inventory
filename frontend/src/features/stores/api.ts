import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { queryString } from '@/features/reports/api'
import { api } from '@/lib/api/client'
import { msg } from '@/lib/i18n/tr'

// Mirrors the OpenAPI schemas StoreMaterialRead, StoreMaterialCreate,
// StoreMaterialUpdate, StoreSummary and Page_StoreMaterialRead_.

export type PriceControl = 'moving_average' | 'standard'

export const PRICE_CONTROL_LABEL: Record<PriceControl, string> = {
  moving_average: msg('Moving average'),
  standard: msg('Standard'),
}

/** One material in a store's catalogue. Not an asset: no asset id, no quantity. */
export interface StoreMaterial {
  id: number
  department_id: number
  department_name: string
  name: string
  code: string | null
  material_type: string | null
  material_group: string | null
  unit: string | null
  price_control: PriceControl | null
  notes: string | null
  is_active: boolean
  /** Administrators any store; a manager their own department's. */
  can_edit: boolean
}

export interface StoreMaterialInput {
  name: string
  code: string | null
  material_type: string | null
  material_group: string | null
  unit: string | null
  price_control: PriceControl | null
  notes: string | null
}

export interface StoreMaterialCreate extends StoreMaterialInput {
  department_id: number
}

export type StoreMaterialUpdate = Partial<StoreMaterialInput & { is_active: boolean }> & {
  id: number
}

export interface StoreSummary {
  department_id: number
  department_name: string
  materials: number
  groups: Record<string, number>
}

export interface StoreMaterialPage {
  items: StoreMaterial[]
  total: number
  limit: number
  offset: number
}

export interface StoreMaterialFilters {
  department_id?: number | null
  q?: string
  material_group?: string | null
  material_type?: string | null
  // Only materials with no group (the summary's "Not grouped").
  ungrouped?: boolean
  include_inactive?: boolean
  limit?: number
  offset?: number
}

export function useStoreMaterials(filters: StoreMaterialFilters) {
  const params = {
    department_id: filters.department_id ? String(filters.department_id) : undefined,
    q: filters.q?.trim() || undefined,
    material_group: filters.material_group || undefined,
    material_type: filters.material_type || undefined,
    ungrouped: filters.ungrouped ? 'true' : undefined,
    include_inactive: filters.include_inactive ? 'true' : undefined,
    limit: String(filters.limit ?? 50),
    offset: filters.offset ? String(filters.offset) : undefined,
  }
  return useQuery({
    queryKey: ['stores', 'materials', params],
    queryFn: () => api.get<StoreMaterialPage>(`/store-materials${queryString(params)}`),
    placeholderData: keepPreviousData,
  })
}

export function useStoreSummary() {
  return useQuery({
    queryKey: ['stores', 'summary'],
    queryFn: () => api.get<StoreSummary[]>('/store-materials/summary'),
  })
}

function useStoreMutation<TInput>(mutationFn: (input: TInput) => Promise<StoreMaterial>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['stores'] }),
  })
}

export const useCreateStoreMaterial = () =>
  useStoreMutation((body: StoreMaterialCreate) => api.post<StoreMaterial>('/store-materials', body))

export const useUpdateStoreMaterial = () =>
  useStoreMutation(({ id, ...body }: StoreMaterialUpdate) =>
    api.patch<StoreMaterial>(`/store-materials/${id}`, body),
  )
