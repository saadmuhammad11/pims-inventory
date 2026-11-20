import { useQuery } from '@tanstack/react-query'

import type { Location } from '@/features/reference/api'
import { api } from '@/lib/api/client'

// Mirrors the OpenAPI schemas ComplianceRead, LocationHealthRead, AreaDashboardRead.

export interface Tally {
  label: string
  key: number | string | null
  department: string | null
  asked: number
  submitted: number
  missed: number
  /** submitted / asked; null when nothing was asked. */
  rate: number | null
}

export interface Compliance {
  day_from: string
  day_to: string
  department_id: number | null
  total: Tally
  by_shift: Tally[]
  by_department: Tally[]
  by_person: Tally[]
  trend: Tally[]
  missed: {
    day: string
    shift_name: string
    user_id: number
    full_name: string
    department: string | null
  }[]
}

export interface Recurring {
  code: string
  title: string
  times: number
}

export interface LocationHealth {
  location: Location
  department_name: string
  open_issues: Record<string, number>
  open_total: number
  overdue: number
  recurring: Recurring[]
  last_check_at: string | null
}

export interface AreaDashboard {
  today: Tally
  pending_today: number
  open_issues: number
  open_critical: number
  overdue: number
  pending_flags: number
  by_domain: Record<string, number>
  top_recurring: Recurring[]
}

export interface Period {
  from: string
  to: string
  department_id: string
}

export function periodQuery(period: Period): string {
  const params = new URLSearchParams({ from: period.from, to: period.to })
  if (period.department_id) params.set('department_id', period.department_id)
  return params.toString()
}

export function useCompliance(period: Period) {
  return useQuery({
    queryKey: ['area-checks', 'compliance', period],
    queryFn: () => api.get<Compliance>(`/area-checks/compliance?${periodQuery(period)}`),
    enabled: Boolean(period.from && period.to),
    placeholderData: (previous) => previous,
  })
}

export function useAreaHealth(departmentId: string) {
  return useQuery({
    queryKey: ['area-checks', 'area-health', departmentId],
    queryFn: () =>
      api.get<LocationHealth[]>(
        `/area-checks/area-health${departmentId ? `?department_id=${departmentId}` : ''}`,
      ),
  })
}

export function useAreaDashboard(enabled: boolean) {
  return useQuery({
    queryKey: ['area-checks', 'dashboard'],
    queryFn: () => api.get<AreaDashboard>('/area-checks/dashboard'),
    enabled,
    refetchInterval: 60_000,
  })
}

export const rate = (value: number | null) => (value === null ? '-' : `${Math.round(value * 100)}%`)

/** A day `days` before today, as YYYY-MM-DD in local time. */
export function daysAgo(days: number): string {
  const day = new Date()
  day.setDate(day.getDate() - days)
  return day.toLocaleDateString('en-CA')
}
