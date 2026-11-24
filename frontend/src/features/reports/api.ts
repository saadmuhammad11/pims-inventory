import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import type { AlertType, ItemRef } from '@/features/alerts/api'
import type { Department } from '@/features/auth/types'
import type { ItemStatus, ItemSummary } from '@/features/items/types'
import { api, apiBlob, errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

// Mirrors the OpenAPI schema DashboardRead. Money arrives as a decimal string.

export interface RepairMonth {
  /** "2026-03" */
  month: string
  repairs: number
  cost: string
}

export interface RepairLeader {
  item: ItemRef
  repairs: number
  cost: string
  condition_rating: number | null
}

export interface DueCount {
  alert_type: AlertType
  overdue: number
  /** Cumulative: within_60 includes within_30. */
  within_30: number
  within_60: number
  within_90: number
}

export interface ReplacementCandidate {
  item: ItemRef
  condition_rating: number | null
  recent_repairs: number
  reasons: ('frequent_repairs' | 'low_condition')[]
}

export interface Dashboard {
  generated_at: string
  today: string
  total_items: number
  /** Not condemned or disposed. */
  in_service_items: number
  by_category: { category: { id: number; name: string; code: string }; count: number }[]
  by_department: { department: Department; count: number }[]
  by_status: { status: ItemStatus; count: number }[]
  condition: {
    bands: { min: number; max: number; count: number }[]
    unrated: number
    /** Every rating 1-10, in order, zero counts included. */
    by_rating: { rating: number; count: number }[]
    /** Mean of the rated items, one decimal. Null when none are rated. */
    average: number | null
  }
  repairs: {
    months: RepairMonth[]
    total_repairs: number
    total_cost: string
    top_by_cost: RepairLeader[]
    top_by_count: RepairLeader[]
  }
  due: DueCount[]
  due_items: { item: ItemRef; alert_type: AlertType; due_date: string; days_left: number }[]
  replacement: {
    total: number
    repair_threshold: number
    repair_window_months: number
    condition_max: number
    items: ReplacementCandidate[]
  }
  recent_items: ItemSummary[]
  /** The same scope when this month began. Null if nothing was on record then. */
  previous_month: {
    as_of: string
    total_items: number
    in_use: number
    under_repair: number
  } | null
}

export interface ReportScope {
  department_id?: string
  category_id?: string
}

/** Drops empty values, so `{department_id: ''}` adds nothing to the URL. */
export function queryString(params: Record<string, string | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value) search.set(key, value)
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export function useDashboard(scope: ReportScope) {
  return useQuery({
    queryKey: ['reports', 'dashboard', scope],
    queryFn: () => api.get<Dashboard>(`/reports/dashboard${queryString({ ...scope })}`),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  })
}

// --- file downloads (Excel export, PDF reports) -----------------------------------

function save(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
}

/**
 * Downloads a generated file. Exports need the bearer token, so they cannot
 * be plain links: the file is fetched, then handed to the browser to save.
 * `busy` is the name of the download in progress, for the button's label.
 */
export function useDownload() {
  const { tr } = useTr()
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function download(name: string, path: string, extension: 'pdf' | 'xlsx') {
    setBusy(name)
    setError(null)
    try {
      const blob = await apiBlob(path)
      save(blob, `pims-${name}-${new Date().toLocaleDateString('en-CA')}.${extension}`)
    } catch (caught) {
      setError(errorMessage(caught, tr('The file could not be generated. Please try again.')))
    } finally {
      setBusy(null)
    }
  }

  return { download, busy, error }
}

// --- equipment downtime and replacement planning --------------------------------
// Mirror the OpenAPI schemas DowntimeReport and ReplacementPlan.

export interface PlanningItem {
  id: number
  asset_id: string
  name: string
  category: string
  department: string
  location: string | null
  status: ItemStatus
}

export interface DowntimeItem {
  item: PlanningItem
  days_down: number
  availability_percent: number
  repairs: number
  repair_cost: string
  down_now: boolean
  down_since: string | null
  vendors: string[]
}

export interface VendorTurnaround {
  vendor: string
  repairs: number
  calls: number
  response_days_average: number | null
  response_days_longest: number | null
  fix_days_average: number | null
  fix_days_longest: number | null
  awaiting_visit: number
}

export interface DowntimeReport {
  period_start: string
  period_end: string
  period_days: number
  critical_only: boolean
  totals: {
    items: number
    items_with_downtime: number
    days_down: number
    down_now: number
    availability_percent: number | null
  }
  items: DowntimeItem[]
  vendors: VendorTurnaround[]
}

export type ReplacementReason =
  | 'past_useful_life'
  | 'poor_condition'
  | 'frequent_repairs'
  | 'costly_repairs'

export interface ReplacementRow {
  rank: number
  item: PlanningItem
  critical: boolean
  score: number
  reasons: ReplacementReason[]
  age_years: number | null
  useful_life_years: number | null
  condition_rating: number | null
  purchase_cost: string | null
  repairs_3y: number
  repair_cost_3y: string
  estimated_cost: string | null
  cost_basis: 'category_estimate' | 'purchase_cost_inflated' | 'unknown'
  missing: string[]
}

export interface ReplacementPlan {
  budget_year: number
  inflation_percent: number
  weights: Record<string, number>
  totals: { items: number; critical_items: number; estimated_cost: string; without_estimate: number }
  rows: ReplacementRow[]
}

export type PlanningParams = Record<string, string | undefined>

export function useDowntimeReport(params: PlanningParams) {
  return useQuery({
    queryKey: ['reports', 'downtime', params],
    queryFn: () => api.get<DowntimeReport>(`/reports/downtime${queryString(params)}`),
    placeholderData: keepPreviousData,
  })
}

export function useReplacementPlan(params: PlanningParams) {
  return useQuery({
    queryKey: ['reports', 'replacement-plan', params],
    queryFn: () => api.get<ReplacementPlan>(`/reports/replacement-plan${queryString(params)}`),
    placeholderData: keepPreviousData,
  })
}
