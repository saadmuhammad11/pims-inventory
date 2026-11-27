import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from '@/lib/api/client'
import { msg } from '@/lib/i18n/tr'

// Mirrors the OpenAPI schemas ListValueRead, ListValueCreate, ListValueUpdate, UnlistedValue.

export type ListKind =
  | 'item_name'
  | 'manufacturer'
  | 'supplier'
  | 'funding_source'
  | 'hospital_component'

export interface ListValue {
  id: number
  kind: ListKind
  value: string
  /** The hospital's own code for it (e.g. MFR-01), if any. */
  code: string | null
  /** Item names only: the category it belongs to (null = any). */
  category_id: number | null
  /** Other names for the same thing, comma-separated. */
  aliases: string | null
  details: string | null
  is_active: boolean
}

export interface ListValueInput {
  value: string
  code: string | null
  category_id: number | null
  aliases: string | null
  details: string | null
}

export interface UnlistedValue {
  value: string
  items: number
}

/** The lists, in the order the admin screen shows them. English; translated where shown. */
export const LISTS: { kind: ListKind; label: string; hint: string }[] = [
  {
    kind: 'item_name',
    label: msg('Item names'),
    hint: msg('Standard names, so the same kind of item is always called the same.'),
  },
  {
    kind: 'manufacturer',
    label: msg('Manufacturers'),
    hint: msg('Makes and brands.'),
  },
  {
    kind: 'supplier',
    label: msg('Suppliers & contractors'),
    hint: msg('Vendors, installers and maintenance contractors.'),
  },
  {
    kind: 'funding_source',
    label: msg('Funding sources'),
    hint: msg('Budget heads, grants and donors.'),
  },
  {
    kind: 'hospital_component',
    label: msg('Hospital components'),
    hint: msg('The hospitals and units of PIMS; each department belongs to one.'),
  },
]

const STALE_MS = 5 * 60_000

/** Active values, for forms. For item names, `categoryId` narrows to that category's names. */
export function useListValues(kind: ListKind, categoryId?: number | null) {
  const query = categoryId ? `?category_id=${categoryId}` : ''
  return useQuery({
    queryKey: ['lists', kind, categoryId ?? null],
    queryFn: () => api.get<ListValue[]>(`/lists/${kind}${query}`),
    staleTime: STALE_MS,
  })
}

export function useAdminListValues(kind: ListKind) {
  return useQuery({
    queryKey: ['lists', kind, 'all'],
    queryFn: () => api.get<ListValue[]>(`/lists/${kind}?include_inactive=true`),
  })
}

export function useUnlistedValues(kind: ListKind) {
  return useQuery({
    queryKey: ['lists', kind, 'unlisted'],
    queryFn: () => api.get<UnlistedValue[]>(`/lists/${kind}/unlisted`),
  })
}

function useListMutation<TInput>(mutationFn: (input: TInput) => Promise<ListValue>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['lists'] }),
  })
}

export const useCreateListValue = (kind: ListKind) =>
  useListMutation((body: ListValueInput) => api.post<ListValue>(`/lists/${kind}`, body))

export const useUpdateListValue = (kind: ListKind) =>
  useListMutation(
    ({ id, ...body }: Partial<ListValueInput & { is_active: boolean }> & { id: number }) =>
      api.patch<ListValue>(`/lists/${kind}/${id}`, body),
  )
