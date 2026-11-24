import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { msg, type Tr, trNow } from '@/lib/i18n/tr'

import type { Department } from '@/features/auth/types'
import type { Page } from '@/features/items/types'
import type { Location } from '@/features/reference/api'
import { api } from '@/lib/api/client'

// Mirrors the OpenAPI schemas AlertRead, AlertSummary, ItemRef.

export type AlertType = 'warranty_expiry' | 'calibration_due' | 'amc_expiry' | 'service_due'
export type AlertStatus = 'open' | 'acknowledged' | 'resolved' | 'dismissed'

/** Enough of an item to show a row and link to it. */
export interface ItemRef {
  id: number
  asset_id: string
  name: string
  category: { id: number; name: string; code: string }
  department: Department
  location: Location | null
}

export interface Alert {
  id: number
  alert_type: AlertType
  /** The date the alert is about (YYYY-MM-DD). */
  due_date: string
  status: AlertStatus
  item: ItemRef
  created_at: string
  acknowledged_at: string | null
  acknowledged_by: { id: number; full_name: string } | null
  /** Closed: `resolved` by a person, or `dismissed` by the daily check (no person). */
  resolved_at: string | null
  resolved_by: { id: number; full_name: string } | null
  note: string | null
}

export interface AlertSummary {
  open: number
  acknowledged: number
  overdue: number
}

// English keys: show them with `tr(ALERT_LABELS[type])`.
export const ALERT_LABELS: Record<AlertType, string> = {
  warranty_expiry: msg('Warranty expiring'),
  calibration_due: msg('Calibration due'),
  amc_expiry: msg('AMC expiring'),
  service_due: msg('Service due'),
}
const EXPIRED_LABELS: Partial<Record<AlertType, string>> = {
  warranty_expiry: msg('Warranty expired'),
  amc_expiry: msg('AMC expired'),
}

// Callers outside a component (and the tests) get the English.
// Callers that hand in no `tr` get the language in force.
const EN: Tr = trNow

/** Whole days from today (local) to a YYYY-MM-DD date; negative = past. */
export function daysUntil(isoDate: string, now = new Date()): number {
  const [year, month, day] = isoDate.split('-').map(Number)
  const due = Date.UTC(year, month - 1, day)
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())
  return Math.round((due - today) / 86_400_000)
}

/** Warranties and contracts lapse; calibrations and services fall overdue. */
const EXPIRES: AlertType[] = ['warranty_expiry', 'amc_expiry']
export const isExpiry = (type: AlertType) => EXPIRES.includes(type)

/** "Warranty expiring" before the date, "Warranty expired" after it. */
export function alertTitle(type: AlertType, days: number, tr: Tr = EN): string {
  return tr((days < 0 && EXPIRED_LABELS[type]) || ALERT_LABELS[type])
}

/** "in 5 days", "today", "3 days overdue" (or "3 days ago" for an expiry). */
export function dueText(days: number, type?: AlertType, tr: Tr = EN): string {
  if (days === 0) return tr('today')
  const count = Math.abs(days)
  if (days > 0) return count === 1 ? tr('in 1 day') : tr('in {count} days', { count })
  if (type && isExpiry(type)) return count === 1 ? tr('1 day ago') : tr('{count} days ago', { count })
  return count === 1 ? tr('1 day overdue') : tr('{count} days overdue', { count })
}

export interface AlertFilters {
  /** 'active' = open + acknowledged (the API default); 'closed' = resolved + dismissed. */
  show: 'active' | 'closed'
  alert_type?: string
  department_id?: string
}

export const ALERT_PAGE_SIZE = 25

export function useAlerts(filters: AlertFilters, page = 0, limit = ALERT_PAGE_SIZE, enabled = true) {
  return useQuery({
    queryKey: ['alerts', 'list', filters, page, limit],
    queryFn: () => {
      const params = new URLSearchParams({ limit: String(limit), offset: String(page * limit) })
      if (filters.show === 'closed') {
        params.append('status', 'resolved')
        params.append('status', 'dismissed')
      }
      if (filters.alert_type) params.set('alert_type', filters.alert_type)
      if (filters.department_id) params.set('department_id', filters.department_id)
      return api.get<Page<Alert>>(`/alerts?${params}`)
    },
    enabled,
    placeholderData: (previous) => previous,
  })
}

/** Counts for the bell. Re-checked every minute while the app is open. */
export function useAlertSummary(enabled: boolean) {
  return useQuery({
    queryKey: ['alerts', 'summary'],
    queryFn: () => api.get<AlertSummary>('/alerts/summary'),
    enabled,
    refetchInterval: 60_000,
  })
}

function useAlertMutation<TInput, TResult>(mutationFn: (input: TInput) => Promise<TResult>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['alerts'] }),
  })
}

export const useAcknowledgeAlert = () =>
  useAlertMutation((id: number) => api.post<Alert>(`/alerts/${id}/acknowledge`))

export const useResolveAlert = () =>
  useAlertMutation(({ id, note }: { id: number; note: string | null }) =>
    api.post<Alert>(`/alerts/${id}/resolve`, { note }),
  )

export const useRunAlertCheck = () =>
  useAlertMutation(() => api.post<{ created: number; dismissed: number }>('/alerts/check'))
