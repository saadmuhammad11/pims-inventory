import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { PlanningItem } from '@/features/reports/api'
import { queryString } from '@/features/reports/api'
import { api } from '@/lib/api/client'
import { msg } from '@/lib/i18n/tr'

// Mirrors the OpenAPI schemas TicketRead, TicketDetail, TicketSummary.

export type TicketStatus =
  | 'open'
  | 'assigned'
  | 'in_progress'
  | 'waiting_vendor'
  | 'resolved'
  | 'cancelled'

export const TICKET_STATUS_LABELS: Record<TicketStatus, string> = {
  open: msg('Open|ticket'),
  assigned: msg('Assigned'),
  in_progress: msg('In progress'),
  waiting_vendor: msg('Waiting for vendor'),
  resolved: msg('Resolved'),
  cancelled: msg('Cancelled'),
}

export const TICKET_STATUS_STYLE: Record<TicketStatus, string> = {
  open: 'bg-danger-50 text-danger-700',
  assigned: 'bg-info-50 text-info-800',
  in_progress: 'bg-info-50 text-info-800',
  waiting_vendor: 'bg-warning-100 text-warning-900',
  resolved: 'bg-success-50 text-success-700',
  cancelled: 'bg-neutral-100 text-neutral-600',
}

export const PROBLEM_LABELS: Record<string, string> = {
  broken: msg('Broken'),
  not_working: msg('Not working'),
  damaged: msg('Damaged'),
  missing_parts: msg('Missing parts'),
  other: msg('Other'),
}

interface Person {
  id: number
  full_name: string
}

export interface Ticket {
  id: number
  number: string
  status: TicketStatus
  item: PlanningItem
  problem_type: string
  note: string | null
  photo_id: number | null
  repair_id: number
  reported_by: Person
  assignee: Person | null
  created_at: string
  updated_at: string
  closed_at: string | null
}

export interface TicketEvent {
  id: number
  kind: 'created' | 'assigned' | 'status' | 'comment' | 'resolved' | 'cancelled'
  status: TicketStatus | null
  assignee: Person | null
  text: string | null
  actor: Person
  created_at: string
}

export interface TicketDetail extends Ticket {
  events: TicketEvent[]
  can_manage: boolean
  can_work: boolean
}

interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export const useTickets = (params: Record<string, string | undefined>) =>
  useQuery({
    queryKey: ['tickets', 'list', params],
    queryFn: () => api.get<Page<Ticket>>(`/tickets${queryString({ limit: '100', ...params })}`),
    placeholderData: keepPreviousData,
  })

export const useTicket = (id: number) =>
  useQuery({
    queryKey: ['tickets', 'detail', id],
    queryFn: () => api.get<TicketDetail>(`/tickets/${id}`),
  })

export const useTicketSummary = (enabled: boolean) =>
  useQuery({
    queryKey: ['tickets', 'summary'],
    queryFn: () => api.get<{ unassigned: number; assigned_to_me: number }>('/tickets/summary'),
    enabled,
    staleTime: 60_000,
  })

export const useAssignees = (id: number, enabled: boolean) =>
  useQuery({
    queryKey: ['tickets', 'assignees', id],
    queryFn: () => api.get<Person[]>(`/tickets/${id}/assignees`),
    enabled,
  })

/** Every ticket action answers with the ticket as it now is. */
export function useTicketAction(id: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ action, body }: { action: string; body: object }) =>
      api.post<TicketDetail>(`/tickets/${id}/${action}`, body),
    onSuccess: (ticket) => {
      queryClient.setQueryData(['tickets', 'detail', id], ticket)
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: ['tickets'] }),
        queryClient.invalidateQueries({ queryKey: ['items'] }),
      ])
    },
  })
}
