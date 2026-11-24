import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { Location } from '@/features/reference/api'
import { api } from '@/lib/api/client'
import { msg } from '@/lib/i18n/tr'

// Mirrors the OpenAPI schemas AreaTypeRead, ChecklistItemRead, ShiftRead,
// AreaCheckSettingsRead. Labels here are English keys: show them with tr().

export type Domain = 'ipc' | 'safety' | 'equipment'
export type Severity = 'critical' | 'high' | 'medium' | 'low'

export const DOMAINS: { value: Domain; label: string }[] = [
  { value: 'ipc', label: msg('Infection prevention') },
  { value: 'safety', label: msg('Safety') },
  { value: 'equipment', label: msg('Equipment') },
]

export const SEVERITIES: { value: Severity; label: string }[] = [
  { value: 'critical', label: msg('Critical') },
  { value: 'high', label: msg('High') },
  { value: 'medium', label: msg('Medium') },
  { value: 'low', label: msg('Low') },
]

export const domainLabel = (domain: Domain) =>
  DOMAINS.find((d) => d.value === domain)?.label ?? domain

export interface AreaType {
  value: string
  label: string
}

export interface ChecklistItem {
  id: number
  code: string
  domain: Domain
  title: string
  description: string | null
  /** What the model is told to look for. */
  visual_cues: string
  default_severity: Severity
  source_reference: string | null
  area_types: string[]
  is_active: boolean
}

export type ChecklistItemInput = Pick<
  ChecklistItem,
  'title' | 'visual_cues' | 'default_severity' | 'source_reference' | 'area_types'
>

export interface Shift {
  id: number
  name: string
  /** Local time of day, "HH:MM:SS". */
  start_time: string
  is_active: boolean
}

export interface AreaCheckSettings {
  window_minutes: number
  reminder_minutes: number
  retention_clean_days: number
  retention_issue_days: number
  confidence_threshold: number
  due_days: Record<Severity, number>
  blur_text: boolean
  timezone: string
}

const KEY = 'area-checks'
const STALE_MS = 5 * 60_000

export function useAreaTypes() {
  return useQuery({
    queryKey: [KEY, 'area-types'],
    queryFn: () => api.get<AreaType[]>('/area-checks/area-types'),
    staleTime: Infinity,
  })
}

export function useChecklist(includeInactive = false) {
  return useQuery({
    queryKey: [KEY, 'checklist', { includeInactive }],
    queryFn: () =>
      api.get<ChecklistItem[]>(`/area-checks/checklist?include_inactive=${includeInactive}`),
    staleTime: STALE_MS,
  })
}

export function useShifts(includeInactive = false) {
  return useQuery({
    queryKey: [KEY, 'shifts', { includeInactive }],
    queryFn: () => api.get<Shift[]>(`/area-checks/shifts?include_inactive=${includeInactive}`),
    staleTime: STALE_MS,
  })
}

export function useAreaCheckSettings() {
  return useQuery({
    queryKey: [KEY, 'settings'],
    queryFn: () => api.get<AreaCheckSettings>('/area-checks/settings'),
  })
}

/** Every location of every department (the area-type screen sets them all). */
export function useAllLocations() {
  return useQuery({
    queryKey: ['locations', 'every'],
    queryFn: () => api.get<Location[]>('/locations'),
  })
}

function useAreaMutation<TInput, TResult>(
  mutationFn: (input: TInput) => Promise<TResult>,
  invalidate: readonly unknown[] = [KEY],
) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: invalidate }),
  })
}

export const useCreateChecklistItem = () =>
  useAreaMutation((body: ChecklistItemInput & { domain: Domain }) =>
    api.post<ChecklistItem>('/area-checks/checklist', body),
  )

export const useUpdateChecklistItem = () =>
  useAreaMutation(
    ({ id, ...body }: Partial<ChecklistItemInput> & { id: number; is_active?: boolean }) =>
      api.patch<ChecklistItem>(`/area-checks/checklist/${id}`, body),
  )

export const useCreateShift = () =>
  useAreaMutation((body: { name: string; start_time: string }) =>
    api.post<Shift>('/area-checks/shifts', body),
  )

export const useUpdateShift = () =>
  useAreaMutation(
    ({ id, ...body }: { id: number; name?: string; start_time?: string; is_active?: boolean }) =>
      api.patch<Shift>(`/area-checks/shifts/${id}`, body),
  )

export const useUpdateAreaCheckSettings = () =>
  useAreaMutation((body: Partial<Omit<AreaCheckSettings, 'timezone'>>) =>
    api.patch<AreaCheckSettings>('/area-checks/settings', body),
  )

export const useSetAreaType = () =>
  useAreaMutation(
    ({ id, area_type }: { id: number; area_type: string | null }) =>
      api.patch<Location>(`/locations/${id}`, { area_type }),
    ['locations'],
  )

/** "08:00:00" -> "08:00". */
export const shiftTime = (shift: Pick<Shift, 'start_time'>) => shift.start_time.slice(0, 5)

// Mirrors TestRoundRead / TestRoundPerson / TestRoundCreate.

export interface TestRoundPerson {
  user_id: number
  full_name: string
  status: 'pending' | 'submitted' | 'missed' | null
  notified_at: string | null
  reminded_at: string | null
  submission_id: number | null
  /** Why this person was not asked (inactive, excused, ...). */
  skipped_reason: string | null
}

export interface TestRound {
  id: number
  opens_at: string
  reminder_at: string
  closes_at: string
  closed_at: string | null
  people: TestRoundPerson[]
  skipped: TestRoundPerson[]
}

export function useTestRounds() {
  return useQuery({
    queryKey: [KEY, 'test-rounds'],
    queryFn: () => api.get<TestRound[]>('/area-checks/test-rounds'),
    // While a test is running, watch it move.
    refetchInterval: (query) =>
      query.state.data?.some((round) => round.closed_at === null) ? 10_000 : false,
  })
}

export const useStartTestRound = () =>
  useAreaMutation(
    (body: { user_ids: number[]; window_minutes: number; reminder_minutes: number }) =>
      api.post<TestRound>('/area-checks/test-rounds', body),
  )
