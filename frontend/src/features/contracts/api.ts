import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { PlanningItem } from '@/features/reports/api'
import { queryString } from '@/features/reports/api'
import { api } from '@/lib/api/client'
import { msg } from '@/lib/i18n/tr'

// Mirrors the OpenAPI schemas ContractRead, ContractDetail, ItemContract.

export type ContractType = 'amc' | 'cmc' | 'warranty'
export type ContractStatus = 'not_started' | 'active' | 'expiring' | 'expired' | 'cancelled'

export const CONTRACT_TYPE_LABELS: Record<ContractType, string> = {
  amc: msg('AMC (maintenance)'),
  cmc: msg('CMC (maintenance and parts)'),
  warranty: msg('Warranty'),
}

export const CONTRACT_STATUS_LABELS: Record<ContractStatus, string> = {
  not_started: msg('Not started'),
  active: msg('Active'),
  expiring: msg('Ending soon'),
  expired: msg('Ended'),
  cancelled: msg('Cancelled'),
}

export const CONTRACT_STATUS_STYLE: Record<ContractStatus, string> = {
  not_started: 'bg-info-50 text-info-800',
  active: 'bg-success-50 text-success-700',
  expiring: 'bg-warning-100 text-warning-900',
  expired: 'bg-danger-50 text-danger-700',
  cancelled: 'bg-neutral-100 text-neutral-600',
}

export interface Contract {
  id: number
  vendor: string
  contract_type: ContractType
  reference: string | null
  start_date: string
  end_date: string
  cost: string | null
  response_days: number | null
  uptime_percent: string | null
  pm_included: boolean
  notes: string | null
  is_active: boolean
  status: ContractStatus
  days_left: number
  item_count: number
}

export interface ContractDetail extends Contract {
  items: PlanningItem[]
  performance: {
    period_start: string
    period_end: string
    period_days: number
    response: {
      calls: number
      attended: number
      within_promise: number
      breaches: number
      response_days_average: number | null
      response_days_longest: number | null
    }
    uptime: {
      item: PlanningItem
      days_down: number
      availability_percent: number
      meets_promise: boolean | null
    }[]
    items_below_promise: number
  } | null
}

export type ItemContract = Pick<
  Contract,
  | 'id'
  | 'vendor'
  | 'contract_type'
  | 'reference'
  | 'start_date'
  | 'end_date'
  | 'status'
  | 'response_days'
  | 'uptime_percent'
  | 'pm_included'
>

export interface ContractInput {
  vendor: string
  contract_type: ContractType
  reference: string | null
  start_date: string
  end_date: string
  cost: string | null
  response_days: number | null
  uptime_percent: string | null
  pm_included: boolean
  notes: string | null
}

interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export const useContracts = (params: Record<string, string | undefined>) =>
  useQuery({
    queryKey: ['contracts', 'list', params],
    queryFn: () => api.get<Page<Contract>>(`/contracts${queryString({ limit: '200', ...params })}`),
    placeholderData: keepPreviousData,
  })

export const useContract = (id: number) =>
  useQuery({
    queryKey: ['contracts', 'detail', id],
    queryFn: () => api.get<ContractDetail>(`/contracts/${id}`),
  })

export const useItemContracts = (itemId: number) =>
  useQuery({
    queryKey: ['contracts', 'item', itemId],
    queryFn: () => api.get<ItemContract[]>(`/items/${itemId}/contracts`),
  })

function useSaved() {
  const queryClient = useQueryClient()
  return (contract: ContractDetail) => {
    queryClient.setQueryData(['contracts', 'detail', contract.id], contract)
    return queryClient.invalidateQueries({ queryKey: ['contracts'] })
  }
}

export function useCreateContract() {
  const saved = useSaved()
  return useMutation({
    mutationFn: (body: ContractInput & { item_ids: number[] }) =>
      api.post<ContractDetail>('/contracts', body),
    onSuccess: saved,
  })
}

export function useUpdateContract(id: number) {
  const saved = useSaved()
  return useMutation({
    mutationFn: (body: Partial<ContractInput & { is_active: boolean }>) =>
      api.patch<ContractDetail>(`/contracts/${id}`, body),
    onSuccess: saved,
  })
}

export function useContractItems(id: number) {
  const saved = useSaved()
  const add = useMutation({
    mutationFn: (itemIds: number[]) =>
      api.post<ContractDetail>(`/contracts/${id}/items`, { item_ids: itemIds }),
    onSuccess: saved,
  })
  const remove = useMutation({
    mutationFn: (itemId: number) => api.delete<ContractDetail>(`/contracts/${id}/items/${itemId}`),
    onSuccess: saved,
  })
  return { add, remove }
}
