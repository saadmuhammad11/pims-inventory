import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { ItemStatus, Page } from '@/features/items/types'
import { api } from '@/lib/api/client'
import { type Tr, trNow } from '@/lib/i18n/tr'

// Mirrors the OpenAPI schemas ImportBatchRead, ImportLayout, ImportMapping,
// ImportPreview, ImportTemplateRead.

export interface ImportTarget {
  /** "name", "custom.<key>", "department", ... or "notes_extra" / "ignore". */
  key: string
  label: string
  group: 'standard' | 'category' | 'other'
  kind: string
  required: boolean
  /** More than one column may be mapped to it. */
  repeatable: boolean
  options: string[] | null
}

export interface ImportColumn {
  index: number
  header: string
  samples: string[]
}

export type DateOrder = 'dmy' | 'mdy'

export interface ImportMapping {
  /** Spreadsheet row number of the headings (1 = first row). */
  header_row: number
  columns: { index: number; target: string }[]
  default_department_id: number | null
  default_location_id: number | null
  default_status: ItemStatus
  date_order: DateOrder
}

export interface ImportLayout {
  header_row: number
  columns: ImportColumn[]
  data_rows: number
  suggested: ImportMapping
  /** Column index -> how sure the suggestion is (0..1). */
  confidence: Record<string, number>
}

export interface ImportBatchBrief {
  id: number
  filename: string
  category: { id: number; name: string; code: string }
  /** importing = stopped part way: the rows done are in; commit again to continue. */
  status: 'uploaded' | 'importing' | 'imported'
  created_by: { id: number; full_name: string }
  created_at: string
  imported_at: string | null
  imported_count: number | null
  skipped_count: number | null
  failed_count: number | null
}

export interface ImportBatch extends ImportBatchBrief {
  sheet: string | null
  sheet_names: string[]
  targets: ImportTarget[]
  layout: ImportLayout
  /** The mapping last used for a dry run, if any. */
  mapping: ImportMapping | null
  top_rows: string[][]
}

export type RowStatus = 'valid' | 'warning' | 'error'

export interface RowMessage {
  column: string | null
  message: string
}

export interface ImportRow {
  row: number
  status: RowStatus
  values: Record<string, string>
  errors: RowMessage[]
  warnings: RowMessage[]
  duplicates: { id: number; asset_id: string; name: string }[]
}

export interface ImportPreview {
  summary: { rows: number; valid: number; warnings: number; errors: number; duplicates: number }
  rows: ImportRow[]
  matching: number
}

export interface ImportTemplate {
  id: number
  category_id: number
  name: string
  columns: { header: string; target: string }[]
  date_order: DateOrder
  updated_at: string
}

export const PREVIEW_PAGE_SIZE = 25

export function useImports() {
  return useQuery({
    queryKey: ['imports', 'list'],
    queryFn: () => api.get<Page<ImportBatchBrief>>('/imports?limit=10'),
  })
}

export function useImport(id: number) {
  return useQuery({
    queryKey: ['imports', 'detail', id],
    queryFn: () => api.get<ImportBatch>(`/imports/${id}`),
    staleTime: Infinity, // an upload does not change under us; mutations refresh it
  })
}

export function useUploadImport() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ file, categoryId, sheet }: { file: File; categoryId: number; sheet?: string }) => {
      const form = new FormData()
      form.append('file', file)
      form.append('category_id', String(categoryId))
      if (sheet) form.append('sheet', sheet)
      return api.post<ImportBatch>('/imports', form)
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['imports', 'list'] }),
  })
}

/** The columns for another heading row, or the mapping a saved template gives. */
export function fetchLayout(
  id: number,
  options: { headerRow?: number; templateId?: number },
): Promise<ImportLayout> {
  const params = new URLSearchParams()
  if (options.headerRow) params.set('header_row', String(options.headerRow))
  if (options.templateId) params.set('template_id', String(options.templateId))
  return api.get<ImportLayout>(`/imports/${id}/layout?${params}`)
}

/** The dry run. Nothing is saved; safe to repeat as the mapping changes. */
export function usePreview(
  id: number,
  mapping: ImportMapping,
  status: RowStatus | null,
  page: number,
  enabled: boolean,
) {
  return useQuery({
    queryKey: ['imports', 'preview', id, mapping, status, page],
    queryFn: () => {
      const params = new URLSearchParams({
        limit: String(PREVIEW_PAGE_SIZE),
        offset: String(page * PREVIEW_PAGE_SIZE),
      })
      if (status) params.set('status', status)
      return api.post<ImportPreview>(`/imports/${id}/preview?${params}`, mapping)
    },
    enabled,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
    retry: false,
  })
}

export function useCommitImport(id: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { include_warnings: boolean; skip_duplicates: boolean }) =>
      api.post<ImportBatch>(`/imports/${id}/commit`, body),
    onSuccess: (batch) => {
      queryClient.setQueryData(['imports', 'detail', id], batch)
      void queryClient.invalidateQueries({ queryKey: ['imports', 'list'] })
      void queryClient.invalidateQueries({ queryKey: ['items'] })
      void queryClient.invalidateQueries({ queryKey: ['reports'] })
    },
    // Stopped part way: the rows done are in, and the batch now says so.
    onError: () => {
      void queryClient.invalidateQueries({ queryKey: ['imports'] })
      void queryClient.invalidateQueries({ queryKey: ['items'] })
    },
  })
}

export function useImportTemplates(categoryId: number) {
  return useQuery({
    queryKey: ['import-templates', categoryId],
    queryFn: () => api.get<ImportTemplate[]>(`/import-templates?category_id=${categoryId}`),
  })
}

export function useSaveTemplate() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Omit<ImportTemplate, 'id' | 'updated_at'>) =>
      api.post<ImportTemplate>('/import-templates', body),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['import-templates'] }),
  })
}

export function useDeleteTemplate() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => api.delete<void>(`/import-templates/${id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['import-templates'] }),
  })
}

// --- the mapping as the screen edits it ------------------------------------------------

/** Column index -> target key. Every column has an entry ("ignore" if unused). */
export type ColumnTargets = Record<number, string>

export function targetsFromMapping(layout: ImportLayout, mapping: ImportMapping): ColumnTargets {
  const chosen = new Map(mapping.columns.map((column) => [column.index, column.target]))
  return Object.fromEntries(
    layout.columns.map((column) => [column.index, chosen.get(column.index) ?? 'ignore']),
  )
}

/** Problems that would make the server refuse the mapping, in plain words. */
export function mappingProblems(
  targets: ImportTarget[],
  chosen: ColumnTargets,
  defaultDepartmentId: number | null,
  tr: Tr = trNow,
): string[] {
  const used = Object.values(chosen)
  const problems: string[] = []
  if (!used.includes('name')) problems.push(tr('Choose the column that holds the item name.'))
  if (!used.includes('department') && defaultDepartmentId === null) {
    problems.push(tr('Choose a department column, or a department for all rows.'))
  }
  for (const target of targets) {
    if (!target.repeatable && used.filter((key) => key === target.key).length > 1) {
      problems.push(tr('More than one column is set to “{label}”.', { label: target.label }))
    }
  }
  return problems
}
