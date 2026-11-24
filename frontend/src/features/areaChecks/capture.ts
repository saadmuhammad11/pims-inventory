import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { Location } from '@/features/reference/api'
import { api } from '@/lib/api/client'

// Mirrors the OpenAPI schemas MyAreaCheckStatus, AreaPhotoRead, SubmissionRead.

export interface RoundBrief {
  id: number
  shift_name: string
  opens_at: string
  /** A check for this round must be submitted before this moment. */
  closes_at: string
  /** Started by an administrator to try the flow. */
  is_test?: boolean
}

export interface MyStatus {
  /** The round the user is being asked for right now; null = nothing is due. */
  due: RoundBrief | null
  status: 'pending' | 'submitted' | 'missed' | null
  default_location_id: number | null
  max_photos: number
}

export interface AreaPhoto {
  id: number
  width: number
  height: number
  faces_blurred: number
  created_at: string
  purged_at: string | null
}

export type AnalysisStatus = 'queued' | 'running' | 'completed' | 'failed'

export interface Submission {
  id: number
  created_at: string
  user: { id: number; full_name: string }
  location: Location
  area_type: string | null
  round_id: number | null
  purpose: 'check' | 'after'
  analysis_status: AnalysisStatus
  outcome: 'no_issues' | 'flagged' | null
  error: string | null
  photos: AreaPhoto[]
  /** Flags still waiting for an administrator; flags confirmed as real. */
  flags_pending: number
  issues_raised: number
}

interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

const KEY = 'area-checks'

export function useMyStatus() {
  return useQuery({
    queryKey: [KEY, 'my-status'],
    queryFn: () => api.get<MyStatus>('/area-checks/my/status'),
    refetchInterval: 60_000, // a round may open while the page is on screen
  })
}

/** Sends one picture; the server blurs faces before keeping it. */
export function useUploadAreaPhoto() {
  return useMutation({
    mutationFn: (image: Blob) => api.post<AreaPhoto>('/area-checks/photos', image),
  })
}

export function useSubmitCheck() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { location_id?: number; photo_ids: number[] }) =>
      api.post<Submission>('/area-checks/submissions', body),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [KEY] }),
  })
}

export function useMySubmissions(limit = 30) {
  return useQuery({
    queryKey: [KEY, 'my-submissions', limit],
    queryFn: () => api.get<Page<Submission>>(`/area-checks/my/submissions?limit=${limit}`),
    // While something is still being analysed, look again soon.
    refetchInterval: (query) =>
      query.state.data?.items.some((s) => ['queued', 'running'].includes(s.analysis_status))
        ? 10_000
        : false,
  })
}

/** One line of the person's own history. Mirrors MyHistoryEntry. */
export interface HistoryEntry {
  key: string
  /** When it was sent; for a missed check, when it was asked for. */
  at: string
  status: 'ok' | 'problem' | 'missed'
  submission_id: number | null
  photo: AreaPhoto | null
}

export function useMyHistory(limit = 30) {
  return useQuery({
    queryKey: [KEY, 'my-history', limit],
    queryFn: () => api.get<Page<HistoryEntry>>(`/area-checks/my/history?limit=${limit}`),
    placeholderData: (previous) => previous, // "Show more" keeps the list on screen
  })
}

/** "1 h 12 min", "4 min 09 s", or null once the moment has passed. */
export function timeLeft(until: string, now: number): string | null {
  const seconds = Math.floor((new Date(until).getTime() - now) / 1000)
  if (seconds <= 0) return null
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  if (hours > 0) return `${hours} h ${String(minutes).padStart(2, '0')} min`
  return `${minutes} min ${String(seconds % 60).padStart(2, '0')} s`
}
