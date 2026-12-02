import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type {
  ItemDetail,
  ItemSaved,
  ItemSummary,
  Page,
  Photo,
  PhotoKind,
  SheetLayout,
} from '@/features/items/types'
import { api, apiBlob } from '@/lib/api/client'

export interface ItemFilters {
  q?: string
  category_id?: string
  department_id?: string
  /** A ward or unit: items at places of it. */
  unit?: string
  /** 'false' = items whose location is not defined. */
  has_location?: string
  status?: string
  condition_min?: string
  condition_max?: string
  warranty_expiring_days?: string
  replacement_candidate?: string
  /** 'false' = items still waiting for a photo. */
  has_photo?: string
  /** 'true' = only items that came from a bulk import. */
  imported?: string
  import_batch_id?: string
}

export const PAGE_SIZE = 25

export function useItems(filters: ItemFilters, page: number) {
  return useQuery({
    queryKey: ['items', 'list', filters, page],
    queryFn: () => {
      const params = new URLSearchParams({
        limit: String(PAGE_SIZE),
        offset: String(page * PAGE_SIZE),
      })
      for (const [key, value] of Object.entries(filters)) {
        if (value) params.set(key, value)
      }
      return api.get<Page<ItemSummary>>(`/items?${params}`)
    },
    placeholderData: keepPreviousData,
  })
}

export function useItem(id: number) {
  return useQuery({
    queryKey: ['items', 'detail', id],
    queryFn: () => api.get<ItemDetail>(`/items/${id}`),
  })
}

export function useCreateItem() {
  const queryClient = useQueryClient()
  return useMutation({
    // The key makes a retry (lost response, double tap) return the item that
    // was already created instead of registering it twice.
    mutationFn: ({ body, requestKey }: { body: object; requestKey: string }) =>
      api.post<ItemSaved>('/items', body, { headers: { 'Idempotency-Key': requestKey } }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['items'] }),
  })
}

/** PATCH /items/{id}: only the fields in `body` change. */
export function useUpdateItem(id: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: object) => api.patch<ItemSaved>(`/items/${id}`, body),
    onSuccess: (saved) => {
      queryClient.setQueryData(['items', 'detail', id], saved)
      return queryClient.invalidateQueries({ queryKey: ['items'] })
    },
  })
}

/** Soft delete: the record, its photos and its history are kept. */
export function useDeleteItem(id: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.delete<void>(`/items/${id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['items'] }),
  })
}

/** Lock (true) or unlock (false) a record against edits by the person who registered it. */
/** Bring a deleted item back (administrators; a reason is required and kept). */
export function useRestoreItem(id: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (reason: string) => api.post<ItemDetail>(`/items/${id}/restore`, { reason }),
    onSuccess: (item) => {
      queryClient.setQueryData(['items', 'detail', id], item)
      return queryClient.invalidateQueries({ queryKey: ['items'] })
    },
  })
}

export function useLockItem(id: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (lock: boolean) =>
      api.post<ItemDetail>(`/items/${id}/${lock ? 'lock' : 'unlock'}`),
    onSuccess: (item) => {
      queryClient.setQueryData(['items', 'detail', id], item)
      return queryClient.invalidateQueries({ queryKey: ['items', 'list'] })
    },
  })
}

/** Other items with the same manufacturer + serial. A warning, never a block. */
export function useDuplicateCheck(manufacturer: string, serialNumber: string) {
  const serial = serialNumber.trim()
  return useQuery({
    queryKey: ['items', 'duplicates', manufacturer.trim().toLowerCase(), serial.toLowerCase()],
    queryFn: () => {
      const params = new URLSearchParams({ serial_number: serial })
      if (manufacturer.trim()) params.set('manufacturer', manufacturer.trim())
      return api.get<ItemSummary[]>(`/items/duplicate-check?${params}`)
    },
    enabled: serial.length > 0,
    staleTime: 30_000,
  })
}

/** Without `itemId` the photos wait to be claimed by a new item (Add Item). */
export function uploadPhotos(files: File[], kind: PhotoKind, itemId?: number): Promise<Photo[]> {
  const form = new FormData()
  for (const file of files) form.append('files', file)
  form.append('kind', kind)
  if (itemId !== undefined) form.append('item_id', String(itemId))
  return api.post<Photo[]>('/photos', form)
}

/** Adds photos to an item that already exists (e.g. one that was imported). */
export function useAddPhotos(itemId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ files, kind }: { files: File[]; kind: PhotoKind }) =>
      uploadPhotos(files, kind, itemId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['items'] }),
  })
}

export function deletePhoto(id: number): Promise<void> {
  return api.delete<void>(`/photos/${id}`)
}

export function fetchStickerSheet(
  itemIds: number[],
  layout: SheetLayout,
  startPosition: number,
): Promise<Blob> {
  return apiBlob('/items/qr-sheet', {
    method: 'POST',
    body: { item_ids: itemIds, layout, start_position: startPosition },
  })
}
