import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { msg } from '@/lib/i18n/tr'

import type { ItemRef } from '@/features/alerts/api'
import type { Repair } from '@/features/items/types'
import { api } from '@/lib/api/client'

// Mirrors the OpenAPI schemas MaintenanceDue, MaintenanceSummary, MaintenanceRecord,
// MaintenanceRepair.

export type MaintenanceKind = 'calibration' | 'service' | 'amc'

export interface MaintenanceDue {
  item: ItemRef
  kind: MaintenanceKind
  due_date: string
  /** Negative = overdue by that many days. */
  days_left: number
  overdue: boolean
  /** When it was last done, where the item records that. */
  last_done: string | null
}

export interface MaintenanceSummary {
  overdue: number
  due_30: number
  due_90: number
  /** Repairs logged and not closed yet. */
  open_repairs: number
}

/** A repair with the item it is for. */
export interface MaintenanceRepair extends Repair {
  item: ItemRef
  /** Days since it was logged (to today while open). */
  days_open: number
}

/** Repairs, open ones first (the longest-open at the top). */
export function useMaintenanceRepairs(
  state: 'open' | 'closed',
  departmentId?: string,
) {
  return useQuery({
    queryKey: ['maintenance', 'repairs', state, departmentId ?? null],
    queryFn: () => {
      const params = new URLSearchParams({ state, limit: '200' })
      if (departmentId) params.set('department_id', departmentId)
      return api.get<{ items: MaintenanceRepair[]; total: number; limit: number; offset: number }>(
        `/maintenance/repairs?${params}`,
      )
    },
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  })
}

// English keys: show them with `tr(KIND_LABELS[kind])`.
export const KIND_LABELS: Record<MaintenanceKind, string> = {
  calibration: msg('Calibration'),
  service: msg('Service'),
  amc: msg('Maintenance contract (AMC)'),
}

export interface MaintenanceFilters {
  kind?: string
  department_id?: string
  /** 'overdue' | '30' | '90' | '365' */
  show: string
}

export function useMaintenance(filters: MaintenanceFilters) {
  return useQuery({
    queryKey: ['maintenance', 'list', filters],
    queryFn: () => {
      const params = new URLSearchParams({ limit: '200' })
      if (filters.kind) params.set('kind', filters.kind)
      if (filters.department_id) params.set('department_id', filters.department_id)
      if (filters.show === 'overdue') params.set('overdue_only', 'true')
      else params.set('within_days', filters.show)
      return api.get<{ items: MaintenanceDue[]; total: number }>(`/maintenance?${params}`)
    },
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  })
}

export function useMaintenanceSummary(enabled = true) {
  return useQuery({
    queryKey: ['maintenance', 'summary'],
    queryFn: () => api.get<MaintenanceSummary>('/maintenance/summary'),
    enabled,
    staleTime: 60_000,
  })
}

/** Records the work on the item: when it was done and when it is next due. */
export function useRecordMaintenance() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: { itemId: number; kind: MaintenanceKind; done_on: string | null; next_due: string }) =>
      api.post<MaintenanceDue | null>(`/items/${input.itemId}/maintenance`, {
        kind: input.kind,
        done_on: input.done_on,
        next_due: input.next_due,
      }),
    onSuccess: () => {
      // The item's dates feed several screens.
      for (const key of ['maintenance', 'reports', 'alerts', 'items']) {
        void queryClient.invalidateQueries({ queryKey: [key] })
      }
    },
  })
}
