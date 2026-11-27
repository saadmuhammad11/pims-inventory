import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type {
  AuditEntry,
  ChangeRequest,
  ItemStatus,
  Page,
  Repair,
  StatusEntry,
  TransferEntry,
} from '@/features/items/types'
import { api } from '@/lib/api/client'

// Timelines of one item. Keyed under ['items', 'detail', id, ...] so anything
// that invalidates the item refreshes its timelines too.
const timelineKey = (itemId: number, name: string) => ['items', 'detail', itemId, name] as const

export const useRepairs = (itemId: number) =>
  useQuery({
    queryKey: timelineKey(itemId, 'repairs'),
    queryFn: () => api.get<Repair[]>(`/items/${itemId}/repairs`),
  })

export const useTransfers = (itemId: number) =>
  useQuery({
    queryKey: timelineKey(itemId, 'transfers'),
    queryFn: () => api.get<TransferEntry[]>(`/items/${itemId}/transfers`),
  })

export const useStatusHistory = (itemId: number) =>
  useQuery({
    queryKey: timelineKey(itemId, 'status-history'),
    queryFn: () => api.get<StatusEntry[]>(`/items/${itemId}/status-history`),
  })

export const useAudit = (itemId: number, enabled: boolean) =>
  useQuery({
    queryKey: timelineKey(itemId, 'audit'),
    queryFn: () => api.get<AuditEntry[]>(`/items/${itemId}/audit`),
    enabled,
  })

const REQUESTS_KEY = ['change-requests'] as const

export function useChangeRequests(status: 'pending' | 'all', enabled = true) {
  return useQuery({
    queryKey: [...REQUESTS_KEY, status],
    queryFn: () =>
      api.get<Page<ChangeRequest>>(
        `/change-requests?limit=100${status === 'pending' ? '&status=pending' : ''}`,
      ),
    enabled,
    refetchInterval: status === 'pending' ? 60_000 : false,
  })
}

/** Every lifecycle action can change an item, its timelines and the approvals queue. */
function useLifecycleMutation<TInput, TResult>(mutationFn: (input: TInput) => Promise<TResult>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: ['items'] }),
        queryClient.invalidateQueries({ queryKey: REQUESTS_KEY }),
        // Repairs are part of maintenance (GET /maintenance/repairs).
        queryClient.invalidateQueries({ queryKey: ['maintenance'] }),
      ]),
  })
}

export interface RepairInput {
  repair_date: string
  issue: string
  action_taken: string
  technician: string
  cost: string | null
  downtime_days: number | null
  set_under_repair: boolean
  completed: boolean
  vendor: string | null
  vendor_called_on: string | null
  vendor_attended_on: string | null
}

export type VendorInput = Pick<RepairInput, 'vendor' | 'vendor_called_on' | 'vendor_attended_on'>

export const useLogRepair = (itemId: number) =>
  useLifecycleMutation((body: RepairInput) => api.post<Repair>(`/items/${itemId}/repairs`, body))

export const useCloseRepair = () =>
  useLifecycleMutation(
    ({ id, ...body }: { id: number } & Partial<Omit<RepairInput, 'issue' | 'repair_date'>>) =>
      api.post<Repair>(`/repairs/${id}/close`, body),
  )

/** The vendor's details of a repair, open or closed (PATCH /repairs/{id}). */
export const useUpdateRepairVendor = () =>
  useLifecycleMutation(({ id, ...body }: { id: number } & VendorInput) =>
    api.patch<Repair>(`/repairs/${id}`, body),
  )

export const useChangeStatus = (itemId: number) =>
  useLifecycleMutation((body: { status: ItemStatus; reason: string }) =>
    api.post<ChangeRequest>(`/items/${itemId}/status-changes`, body),
  )

export const useTransferItem = (itemId: number) =>
  useLifecycleMutation(
    (body: { to_department_id: number; to_location_id: number | null; reason: string }) =>
      api.post<ChangeRequest>(`/items/${itemId}/transfers`, body),
  )

export const useDecideRequest = () =>
  useLifecycleMutation(
    ({ id, decision, remarks }: { id: number; decision: 'approve' | 'reject'; remarks: string }) =>
      api.post<ChangeRequest>(`/change-requests/${id}/${decision}`, { remarks }),
  )

export const useCancelRequest = () =>
  useLifecycleMutation((id: number) => api.post<ChangeRequest>(`/change-requests/${id}/cancel`))
