import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { Domain, Severity } from '@/features/areaChecks/api'
import type { AnalysisStatus, AreaPhoto, Submission } from '@/features/areaChecks/capture'
import type { Location } from '@/features/reference/api'
import { api } from '@/lib/api/client'
import { msg } from '@/lib/i18n/tr'

// Mirrors the OpenAPI schemas FlagRead, ReviewSummaryRead, IssueRead, IssueDetail,
// AccuracyRead.

interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface Box {
  x: number
  y: number
  width: number
  height: number
}

export interface ChecklistItemBrief {
  id: number
  code: string
  title: string
  domain: Domain
  /** The standard the item comes from (document, section, indicator). */
  source_reference: string | null
}

export type FlagDecision = 'pending' | 'confirmed' | 'attached' | 'rejected'

export interface Flag {
  id: number
  created_at: string
  checklist_item: ChecklistItemBrief
  severity: Severity
  confidence: number
  low_confidence: boolean
  description: string
  box: Box
  photo: AreaPhoto
  submission_id: number
  submitted_by: { id: number; full_name: string }
  location: Location
  department_id: number
  round_id: number | null
  /** Flags with the same key belong together on screen. */
  group_key: string
  decision: FlagDecision
  decision_note: string | null
  issue_id: number | null
  /** An issue already open for this problem here: confirming adds to it. */
  open_issue_id: number | null
}

export interface Queue {
  queued: number
  running: number
  failed: number
  oldest_queued_at: string | null
  analysed_last_hour: number
  average_seconds: number | null
  model: string | null
  ai_enabled: boolean
  workers: number
}

export interface ReviewSummary {
  pending: number
  pending_critical: number
  queue: Queue
  /** Active locations with no area type: photos taken there cannot be checked. */
  locations_without_area_type: number
}

export type IssueStatus = 'open' | 'assigned' | 'in_progress' | 'resolved' | 'closed'

/** English keys: show them with tr(). */
export const ISSUE_STATUS_LABELS: Record<IssueStatus, string> = {
  open: msg('Open'),
  assigned: msg('Assigned'),
  in_progress: msg('In progress'),
  resolved: msg('Resolved - to check'),
  closed: msg('Closed'),
}

export interface Issue {
  id: number
  created_at: string
  checklist_item: ChecklistItemBrief
  location: Location
  department_id: number
  severity: Severity
  status: IssueStatus
  description: string
  assignee: { id: number; full_name: string } | null
  due_date: string
  is_overdue: boolean
  item: { id: number; asset_id: string; name: string } | null
  repair_log_id: number | null
  resolved_at: string | null
  closed_at: string | null
  evidence_count: number
}

export interface IssueEvent {
  id: number
  created_at: string
  kind:
    | 'opened'
    | 'evidence_added'
    | 'assigned'
    | 'status_changed'
    | 'severity_changed'
    | 'due_changed'
    | 'item_linked'
    | 'after_photo'
    | 'comment'
  user: { id: number; full_name: string } | null
  from_value: string | null
  to_value: string | null
  comment: string | null
}

export interface IssueDetail extends Issue {
  evidence: {
    id: number
    kind: 'before' | 'after'
    photo: AreaPhoto
    created_at: string
    box: Box | null
  }[]
  events: IssueEvent[]
  after_result: {
    submission_id: number
    analysis_status: AnalysisStatus
    error: string | null
    status: 'ok' | 'issue' | 'not_visible' | null
    confidence: number | null
    seen: string | null
  } | null
}

export interface ItemAccuracy {
  checklist_item_id: number
  code: string
  title: string
  domain: Domain
  flagged: number
  confirmed: number
  rejected: number
  pending: number
  low_confidence: number
  low_confidence_rejected: number
  precision: number | null
}

export interface Accuracy {
  items: ItemAccuracy[]
  flagged: number
  confirmed: number
  rejected: number
  precision: number | null
  models: string[]
}

const KEY = 'area-checks'

export interface FlagFilters {
  severity?: string
  department_id?: string
  domain?: string
}

function query(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '' && value !== false) search.set(key, String(value))
  }
  return search.toString()
}

export function useReviewSummary(enabled = true) {
  return useQuery({
    queryKey: [KEY, 'review-summary'],
    queryFn: () => api.get<ReviewSummary>('/area-checks/review/summary'),
    enabled,
    refetchInterval: 30_000,
  })
}

export function useFlags(filters: FlagFilters) {
  return useQuery({
    queryKey: [KEY, 'flags', filters],
    queryFn: () => api.get<Page<Flag>>(`/area-checks/flags?${query({ ...filters, limit: 200 })}`),
    refetchInterval: 60_000,
  })
}

export function useFailedSubmissions() {
  return useQuery({
    queryKey: [KEY, 'failed'],
    queryFn: () => api.get<Submission[]>('/area-checks/submissions'),
  })
}

function useReviewMutation<TInput, TResult>(mutationFn: (input: TInput) => Promise<TResult>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: [KEY] }),
  })
}

export interface ConfirmInput {
  id: number
  severity?: Severity
  note?: string | null
  assignee_id?: number | null
  item_id?: number | null
  create_repair?: boolean
}

export const useConfirmFlag = () =>
  useReviewMutation(({ id, ...body }: ConfirmInput) =>
    api.post<Flag>(`/area-checks/flags/${id}/confirm`, body),
  )

export const useRejectFlag = () =>
  useReviewMutation(({ id, note }: { id: number; note?: string | null }) =>
    api.post<Flag>(`/area-checks/flags/${id}/reject`, { note }),
  )

/** Says where a check was really taken; a different kind of area is analysed again. */
export const useCorrectLocation = () =>
  useReviewMutation(({ id, location_id }: { id: number; location_id: number }) =>
    api.patch<Submission>(`/area-checks/submissions/${id}`, { location_id }),
  )

export const useReanalyse = () =>
  useReviewMutation((id: number) =>
    api.post<Submission>(`/area-checks/submissions/${id}/reanalyse`),
  )

export interface IssueFilters {
  status?: string
  active?: boolean
  severity?: string
  department_id?: string
  domain?: string
  overdue?: boolean
}

export function useIssues(filters: IssueFilters) {
  return useQuery({
    queryKey: [KEY, 'issues', filters],
    queryFn: () => api.get<Page<Issue>>(`/area-checks/issues?${query({ ...filters, limit: 200 })}`),
  })
}

export function useMyIssues(enabled = true) {
  return useQuery({
    queryKey: [KEY, 'my-issues'],
    queryFn: () => api.get<Page<Issue>>('/area-checks/my/issues?limit=100'),
    enabled,
  })
}

export function useIssue(id: number) {
  return useQuery({
    queryKey: [KEY, 'issue', id],
    queryFn: () => api.get<IssueDetail>(`/area-checks/issues/${id}`),
    // The "after" photo is analysed in the background: look again until it is done.
    refetchInterval: (state) => {
      const status = state.state.data?.after_result?.analysis_status
      return status === 'queued' || status === 'running' ? 5_000 : false
    },
  })
}

export const useUpdateIssue = (id: number) =>
  useReviewMutation(
    (body: {
      assignee_id?: number | null
      severity?: Severity
      due_date?: string
      item_id?: number | null
      create_repair?: boolean
    }) => api.patch<IssueDetail>(`/area-checks/issues/${id}`, body),
  )

export const useChangeIssueStatus = (id: number) =>
  useReviewMutation((body: { status: IssueStatus; comment?: string | null }) =>
    api.post<IssueDetail>(`/area-checks/issues/${id}/status`, body),
  )

export const useCommentOnIssue = (id: number) =>
  useReviewMutation((comment: string) =>
    api.post<IssueDetail>(`/area-checks/issues/${id}/comments`, { comment }),
  )

export const useResolveIssue = (id: number) =>
  useReviewMutation((photoIds: number[]) =>
    api.post<IssueDetail>(`/area-checks/issues/${id}/resolve`, { photo_ids: photoIds }),
  )

export function useAccuracy(model: string) {
  return useQuery({
    queryKey: [KEY, 'accuracy', model],
    queryFn: () => api.get<Accuracy>(`/area-checks/accuracy?${query({ model })}`),
  })
}

/** Groups a flat, ordered list of flags by `group_key`, keeping the order. */
export function groupFlags(flags: Flag[]): { key: string; flags: Flag[] }[] {
  const groups = new Map<string, Flag[]>()
  for (const flag of flags) {
    const group = groups.get(flag.group_key)
    if (group) group.push(flag)
    else groups.set(flag.group_key, [flag])
  }
  return [...groups].map(([key, grouped]) => ({ key, flags: grouped }))
}

export const percent = (value: number) => `${Math.round(value * 100)}%`
