import { keepPreviousData, useQuery } from '@tanstack/react-query'

import { api } from '@/lib/api/client'
import { msg } from '@/lib/i18n/tr'

// Mirrors the OpenAPI schema AuditLogEntry (GET /audit-log, administrators only).

export type AuditAction =
  | 'create'
  | 'update'
  | 'delete'
  | 'login'
  | 'login_failed'
  | 'logout'
  | 'download'
  | 'assistant'
  | 'photo_view'
  | 'scan'

export interface AuditLogEntry {
  id: number
  created_at: string
  /** Null = the system, or a failed sign-in (nobody was signed in). */
  user: { id: number; full_name: string } | null
  action: AuditAction
  entity_type: string
  entity_id: number
  /** One sentence saying what happened. */
  summary: string
  item: { id: number; asset_id: string; name: string } | null
  changes: { field: string; before: unknown; after: unknown }[]
  request_id: string | null
}

export interface AuditFilters {
  user_id?: string
  action?: string
  entity_type?: string
  date_from?: string
  date_to?: string
}

export const AUDIT_PAGE_SIZE = 50

/** What each kind of action is called (translate with `tr` where shown), and the semantic colour of its badge. */
export const ACTIONS: Record<AuditAction, { label: string; style: string }> = {
  create: { label: msg('Added'), style: 'bg-success-50 text-success-800' },
  update: { label: msg('Changed'), style: 'bg-info-50 text-info-800' },
  delete: { label: msg('Deleted'), style: 'bg-danger-50 text-danger-700' },
  login: { label: msg('Signed in'), style: 'bg-neutral-200 text-neutral-800' },
  logout: { label: msg('Signed out'), style: 'bg-neutral-200 text-neutral-800' },
  login_failed: { label: msg('Failed sign-in'), style: 'bg-warning-100 text-warning-900' },
  download: { label: msg('Download'), style: 'bg-ai-100 text-ai-800' },
  assistant: { label: msg('Assistant'), style: 'bg-neutral-200 text-neutral-800' },
  photo_view: { label: msg('Viewed photo'), style: 'bg-neutral-200 text-neutral-800' },
  scan: { label: msg('Scanned'), style: 'bg-info-50 text-info-800' },
}

/** The kinds of record an entry can be about, for the filter. */
export const RECORD_TYPES: [string, string][] = [
  ['items', msg('Items')],
  ['item_photos', msg('Photos')],
  ['repair_logs', msg('Repairs')],
  ['status_history', msg('Status changes')],
  ['transfers', msg('Transfers')],
  ['change_requests', msg('Requests and approvals')],
  ['users', msg('User accounts and sign-ins')],
  ['reports', msg('Reports and downloads')],
  ['alerts', msg('Alerts')],
  ['categories', msg('Categories')],
  ['category_fields', msg('Category fields')],
  ['departments', msg('Departments')],
  ['locations', msg('Locations')],
  ['assistant', msg('Assistant')],
  ['scans', msg('Scans')],
  ['verifications', msg('Stock-takes')],
  ['problem_reports', msg('Problem reports')],
  ['voided_asset_numbers', msg('Voided asset numbers')],
]

export function useAuditLog(filters: AuditFilters, page: number) {
  return useQuery({
    queryKey: ['audit-log', filters, page],
    queryFn: () => {
      const params = new URLSearchParams({
        limit: String(AUDIT_PAGE_SIZE),
        offset: String(page * AUDIT_PAGE_SIZE),
      })
      for (const [key, value] of Object.entries(filters)) if (value) params.set(key, value)
      return api.get<{ items: AuditLogEntry[]; total: number }>(`/audit-log?${params}`)
    },
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  })
}
