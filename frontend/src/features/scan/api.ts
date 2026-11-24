import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { Department } from '@/features/auth/types'
import type { ChangeRequest, ItemStatus } from '@/features/items/types'
import type { Location } from '@/features/reference/api'
import { api } from '@/lib/api/client'

// Mirrors the OpenAPI schemas ScanResult, ScanItem, ScanSuggestion,
// ProblemReportRead, SightingRead, VerificationRead, VerificationDetail,
// VerificationEntryRead, VerificationScanRead (backend/app/schemas/scan.py).

type CategoryBrief = { id: number; name: string; code: string }

export interface ScanItem {
  id: number
  asset_id: string
  name: string
  category: CategoryBrief
  department: Department
  location: Location | null
  status: ItemStatus
  /** 1-10. */
  condition_rating: number | null
  /** Null for another department's item (its photo stays with that department). */
  primary_photo_id: number | null
  is_deleted: boolean
  /** read_only = another department's item: shown, nothing can be done to it. */
  access: 'full' | 'read_only'
  can_open_detail: boolean
  can_report_problem: boolean
  can_confirm_here: boolean
  /** Only the requests this user may approve. */
  pending_requests: ChangeRequest[]
}

export interface ScanResult {
  code: string
  matched_by: 'asset_id' | 'serial' | null
  items: ScanItem[]
}

export interface ScanSuggestion {
  id: number
  asset_id: string
  name: string
  serial_number: string | null
}

export type ProblemType = 'broken' | 'not_working' | 'damaged' | 'missing_parts' | 'other'

export interface Sighting {
  id: number
  item_id: number
  location: Location
  matches_registered: boolean
  created_at: string
}

/** Looks a code up. The server logs every call, so: once per read. */
export function lookUp(code: string): Promise<ScanResult> {
  return api.post<ScanResult>('/scan', { code })
}

export function useScanSearch(text: string) {
  const q = text.trim()
  return useQuery({
    queryKey: ['scan', 'search', q],
    queryFn: () => api.get<ScanSuggestion[]>(`/scan/search?q=${encodeURIComponent(q)}&limit=8`),
    enabled: q.length >= 2,
    staleTime: 30_000,
  })
}

export function useReportProblem(itemId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { problem_type: ProblemType; note?: string; photo_id?: number }) =>
      api.post<{ id: number; ticket_id: number | null }>(`/items/${itemId}/problems`, body),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: ['items'] }),
        queryClient.invalidateQueries({ queryKey: ['repairs'] }),
      ]),
  })
}

/** A photo of the fault, uploaded before the report that claims it. */
export async function uploadProblemPhoto(image: Blob): Promise<number> {
  const form = new FormData()
  form.append('files', image, 'problem.jpg')
  form.append('kind', 'other')
  const [photo] = await api.post<{ id: number }[]>('/photos', form)
  return photo.id
}

export function useConfirmHere(itemId: number) {
  return useMutation({
    mutationFn: (body: { location_id?: number | null }) =>
      api.post<Sighting>(`/items/${itemId}/sightings`, body),
  })
}

// --- stock-take ---------------------------------------------------------------------

export interface Counts {
  expected: number
  found: number
  elsewhere: number
  missing: number
}

export interface Verification {
  id: number
  location: Location
  department: Department
  status: 'open' | 'finished' | 'cancelled'
  started_by: { id: number; full_name: string }
  started_at: string
  finished_at: string | null
  counts: Counts
}

export interface VerificationEntry {
  /** Null for a "missing" row while the session is still open. */
  id: number | null
  outcome: 'found' | 'elsewhere' | 'missing'
  item: {
    id: number
    asset_id: string
    name: string
    category: CategoryBrief
    department: Department
    status: ItemStatus
  }
  registered_location: Location | null
  scanned_at: string | null
  flagged: boolean
  flag_note: string | null
  can_transfer: boolean
}

export interface VerificationDetail extends Verification {
  found: VerificationEntry[]
  elsewhere: VerificationEntry[]
  missing: VerificationEntry[]
}

export type ScanOutcome = 'found' | 'elsewhere' | 'already_scanned' | 'not_found'

export interface VerificationScan {
  outcome: ScanOutcome
  item: ScanItem | null
  counts: Counts
}

interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

const KEY = 'verifications'

export function useVerifications(limit = 30) {
  return useQuery({
    queryKey: [KEY, 'list', limit],
    queryFn: () => api.get<Page<Verification>>(`/verifications?limit=${limit}&offset=0`),
  })
}

export function useVerification(id: number) {
  return useQuery({
    queryKey: [KEY, id],
    queryFn: () => api.get<VerificationDetail>(`/verifications/${id}`),
  })
}

export function useStartVerification() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (locationId: number) =>
      api.post<Verification>('/verifications', { location_id: locationId }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [KEY] }),
  })
}

export function scanInto(id: number, code: string): Promise<VerificationScan> {
  return api.post<VerificationScan>(`/verifications/${id}/scans`, { code })
}

export function useEndVerification(id: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (how: 'finish' | 'cancel') =>
      api.post<Verification | VerificationDetail>(`/verifications/${id}/${how}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [KEY] }),
  })
}

export function useFlagEntry(id: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ entryId, note }: { entryId: number; note: string }) =>
      api.post<VerificationEntry>(`/verifications/${id}/entries/${entryId}/flag`, {
        note: note.trim() || undefined,
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [KEY, id] }),
  })
}

/** Kept in English: it is written into the item's record. */
const MOVE_REASON = 'Found here during stock-take'

/**
 * Moves an item found in the wrong place to where it was found. The owning
 * department stays as it is: only where the item stands changes.
 */
export function useTransferHere(id: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ entry, to }: { entry: VerificationEntry; to: Location }) =>
      api.post<ChangeRequest>(`/items/${entry.item.id}/transfers`, {
        to_department_id: entry.item.department.id,
        to_location_id: to.id,
        reason: `${MOVE_REASON} #${id}`,
      }),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: [KEY, id] }),
        queryClient.invalidateQueries({ queryKey: ['items'] }),
        queryClient.invalidateQueries({ queryKey: ['change-requests'] }),
      ]),
  })
}
