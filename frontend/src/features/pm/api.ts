import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { PlanningItem } from '@/features/reports/api'
import { queryString } from '@/features/reports/api'
import { api } from '@/lib/api/client'
import { msg } from '@/lib/i18n/tr'

// Mirrors the OpenAPI schemas PmTaskRead, ItemPmTask, PmRecordRead, PmDue,
// PmSummary and PmCompliance (preventive maintenance schedules).

export type PmStatus = 'overdue' | 'due_soon' | 'ok'

export const PM_STATUS_LABELS: Record<PmStatus, string> = {
  overdue: msg('Overdue'),
  due_soon: msg('Due soon'),
  ok: msg('Up to date'),
}

export const PM_STATUS_STYLE: Record<PmStatus, string> = {
  overdue: 'bg-danger-50 text-danger-700',
  due_soon: 'bg-warning-100 text-warning-900',
  ok: 'bg-success-50 text-success-700',
}

export interface PmTask {
  id: number
  category_id: number
  name: string
  description: string | null
  interval_months: number
  is_active: boolean
}

export interface ItemPmTask {
  task_id: number
  name: string
  description: string | null
  interval_months: number
  interval_overridden: boolean
  is_active: boolean
  last_done_on: string | null
  next_due_on: string | null
  status: PmStatus | null
  never_done: boolean
}

export interface PmRecord {
  id: number
  item_id: number
  task_id: number
  task_name: string
  done_on: string
  due_on: string
  on_time: boolean
  notes: string | null
  vendor: string | null
  cost: string | null
  done_by: { id: number; full_name: string }
  created_at: string
}

export interface PmDue {
  item: PlanningItem
  task_id: number
  task_name: string
  interval_months: number
  last_done_on: string | null
  next_due_on: string
  status: Exclude<PmStatus, 'ok'>
  days_left: number
  never_done: boolean
}

export interface PmComplianceRow {
  name: string
  done: number
  on_time: number
  late: number
  overdue_now: number
  compliance_percent: number | null
}

export interface PmCompliance {
  period_start: string
  period_end: string
  grace_days: number
  totals: PmComplianceRow
  by_category: PmComplianceRow[]
  by_department: PmComplianceRow[]
}

export interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

// --- tasks of a category (administrators) ---

export const usePmTasks = (categoryId: number) =>
  useQuery({
    queryKey: ['pm', 'tasks', categoryId],
    queryFn: () =>
      api.get<PmTask[]>(`/categories/${categoryId}/pm-tasks?include_inactive=true`),
  })

function useInvalidatePm() {
  const queryClient = useQueryClient()
  return () => queryClient.invalidateQueries({ queryKey: ['pm'] })
}

export function useCreatePmTask(categoryId: number) {
  const done = useInvalidatePm()
  return useMutation({
    mutationFn: (body: { name: string; interval_months: number; description: string | null }) =>
      api.post<PmTask>(`/categories/${categoryId}/pm-tasks`, body),
    onSuccess: done,
  })
}

export function useUpdatePmTask() {
  const done = useInvalidatePm()
  return useMutation({
    mutationFn: ({ id, ...body }: { id: number } & Partial<Omit<PmTask, 'id' | 'category_id'>>) =>
      api.patch<PmTask>(`/pm-tasks/${id}`, body),
    onSuccess: done,
  })
}

// --- one item ---

export const useItemPm = (itemId: number) =>
  useQuery({
    queryKey: ['pm', 'item', itemId],
    queryFn: () => api.get<ItemPmTask[]>(`/items/${itemId}/pm`),
  })

export const useItemPmRecords = (itemId: number) =>
  useQuery({
    queryKey: ['pm', 'records', itemId],
    queryFn: () => api.get<PmRecord[]>(`/items/${itemId}/pm/records`),
  })

export function useRecordPm(itemId: number) {
  const done = useInvalidatePm()
  return useMutation({
    mutationFn: ({
      taskId,
      ...body
    }: {
      taskId: number
      done_on: string
      notes: string | null
      vendor: string | null
      cost: string | null
    }) => api.post<PmRecord>(`/items/${itemId}/pm/${taskId}/records`, body),
    onSuccess: done,
  })
}

export function useSetItemPm(itemId: number) {
  const done = useInvalidatePm()
  return useMutation({
    mutationFn: ({
      taskId,
      ...body
    }: {
      taskId: number
      interval_months: number | null
      is_active: boolean
    }) => api.put<ItemPmTask[]>(`/items/${itemId}/pm/${taskId}`, body),
    onSuccess: done,
  })
}

export function useDeletePmRecord() {
  const done = useInvalidatePm()
  return useMutation({
    mutationFn: (id: number) => api.delete<void>(`/pm-records/${id}`),
    onSuccess: done,
  })
}

// --- across the inventory ---

export const usePmDue = (params: Record<string, string | undefined>) =>
  useQuery({
    queryKey: ['pm', 'due', params],
    queryFn: () => api.get<Page<PmDue>>(`/pm/due${queryString({ limit: '200', ...params })}`),
    placeholderData: keepPreviousData,
  })

export const usePmSummary = (enabled: boolean) =>
  useQuery({
    queryKey: ['pm', 'summary'],
    queryFn: () => api.get<{ overdue: number; due_soon: number }>('/pm/summary'),
    enabled,
    staleTime: 60_000,
  })

export const usePmCompliance = (params: Record<string, string | undefined>, enabled: boolean) =>
  useQuery({
    queryKey: ['pm', 'compliance', params],
    queryFn: () => api.get<PmCompliance>(`/reports/pm-compliance${queryString(params)}`),
    enabled,
    placeholderData: keepPreviousData,
  })
