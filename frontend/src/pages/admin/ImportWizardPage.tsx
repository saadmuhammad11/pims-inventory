import { type FormEvent, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'

import { DownloadIcon } from '@/components/icons'
import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, SelectField, TextField } from '@/components/ui'
import {
  type ColumnTargets,
  type DateOrder,
  fetchLayout,
  type ImportBatch,
  type ImportLayout,
  type ImportMapping,
  type ImportRow,
  mappingProblems,
  PREVIEW_PAGE_SIZE,
  type RowStatus,
  targetsFromMapping,
  useCommitImport,
  useDeleteTemplate,
  useImport,
  useImportTemplates,
  usePreview,
  useSaveTemplate,
} from '@/features/imports/api'
import { useDownload } from '@/features/reports/api'
import { locationLabel, useDepartments, useLocations } from '@/features/reference/api'
import { errorMessage, errorMessages } from '@/lib/api/client'

const SELECT =
  'block w-full rounded-lg border border-neutral-300 bg-white px-3 py-2.5 text-base text-neutral-900 focus:border-secondary-600 focus:outline-2 focus:outline-secondary-600/30 sm:text-sm'

function Steps({ current }: { current: 1 | 2 | 3 }) {
  const steps = ['Match columns', 'Check rows', 'Done']
  return (
    <ol className="mb-5 flex gap-2 text-xs font-medium">
      {steps.map((label, index) => {
        const state = index + 1 === current ? 'now' : index + 1 < current ? 'done' : 'next'
        return (
          <li
            key={label}
            aria-current={state === 'now' ? 'step' : undefined}
            className={`flex-1 rounded-lg border px-2 py-2 text-center ${
              state === 'now'
                ? 'border-secondary-600 bg-secondary-600 text-white'
                : state === 'done'
                  ? 'border-secondary-200 bg-secondary-50 text-secondary-800'
                  : 'border-neutral-200 bg-white text-neutral-500'
            }`}
          >
            {index + 1}. {label}
          </li>
        )
      })}
    </ol>
  )
}

// --- step 1: match columns ---------------------------------------------------------------

function SaveTemplateForm({
  batch,
  layout,
  chosen,
  dateOrder,
}: {
  batch: ImportBatch
  layout: ImportLayout
  chosen: ColumnTargets
  dateOrder: DateOrder
}) {
  const save = useSaveTemplate()
  const [name, setName] = useState('')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    save.mutate(
      {
        category_id: batch.category.id,
        name,
        date_order: dateOrder,
        columns: layout.columns.map((column) => ({
          header: column.header,
          target: chosen[column.index] ?? 'ignore',
        })),
      },
      { onSuccess: () => setName('') },
    )
  }

  return (
    <form onSubmit={onSubmit} className="space-y-2">
      <div className="flex items-end gap-2">
        <div className="min-w-0 flex-1">
          <TextField
            label="Save this matching for next time"
            placeholder="e.g. Radiology register"
            maxLength={80}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </div>
        <Button type="submit" variant="secondary" disabled={!name.trim() || save.isPending}>
          {save.isPending ? 'Saving…' : 'Save'}
        </Button>
      </div>
      {save.isSuccess && !name && (
        <p className="text-xs text-success-700" role="status">
          Saved as “{save.data.name}”. It will be offered for the next {batch.category.name} file.
        </p>
      )}
      <ErrorNote>{save.isError && errorMessage(save.error)}</ErrorNote>
    </form>
  )
}

interface Draft {
  layout: ImportLayout
  chosen: ColumnTargets
  departmentId: string
  locationId: string
  dateOrder: DateOrder
}

function initialDraft(batch: ImportBatch): Draft {
  const mapping = batch.mapping ?? batch.layout.suggested
  return {
    layout: batch.layout,
    chosen: targetsFromMapping(batch.layout, mapping),
    departmentId: mapping.default_department_id ? String(mapping.default_department_id) : '',
    locationId: mapping.default_location_id ? String(mapping.default_location_id) : '',
    dateOrder: mapping.date_order,
  }
}

function toMapping(draft: Draft): ImportMapping {
  return {
    header_row: draft.layout.header_row,
    columns: Object.entries(draft.chosen)
      .filter(([, target]) => target !== 'ignore')
      .map(([index, target]) => ({ index: Number(index), target })),
    default_department_id: draft.departmentId ? Number(draft.departmentId) : null,
    default_location_id: draft.locationId ? Number(draft.locationId) : null,
    default_status: 'in_use',
    date_order: draft.dateOrder,
  }
}

function MapStep({
  batch,
  draft,
  setDraft,
  onContinue,
}: {
  batch: ImportBatch
  draft: Draft
  setDraft: (update: (current: Draft) => Draft) => void
  onContinue: () => void
}) {
  const { data: departments } = useDepartments()
  const { data: locations } = useLocations(draft.departmentId ? Number(draft.departmentId) : null)
  const templates = useImportTemplates(batch.category.id)
  const removeTemplate = useDeleteTemplate()
  const [templateId, setTemplateId] = useState('')
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const { layout, chosen } = draft
  const problems = mappingProblems(batch.targets, chosen, draft.departmentId ? Number(draft.departmentId) : null)
  const unmatched = layout.columns.filter(
    (column) => !(String(column.index) in layout.confidence),
  )
  const groups = [
    { label: 'Standard details', targets: batch.targets.filter((t) => t.group === 'standard') },
    { label: `${batch.category.name} fields`, targets: batch.targets.filter((t) => t.group === 'category') },
    { label: 'Otherwise', targets: batch.targets.filter((t) => t.group === 'other') },
  ].filter((group) => group.targets.length > 0)
  const taken = new Set(Object.values(chosen))

  /** Re-reads the table for another heading row, or applies a saved matching. */
  async function reload(options: { headerRow?: number; templateId?: number }) {
    setLoading(true)
    setLoadError(null)
    try {
      const next = await fetchLayout(batch.id, { headerRow: layout.header_row, ...options })
      setDraft((current) => ({
        ...current,
        layout: next,
        chosen: targetsFromMapping(next, next.suggested),
        dateOrder: options.templateId ? next.suggested.date_order : current.dateOrder,
      }))
    } catch (caught) {
      setLoadError(errorMessage(caught))
    } finally {
      setLoading(false)
    }
  }

  function setAllUnmatched(target: 'ignore' | 'notes_extra') {
    setDraft((current) => ({
      ...current,
      chosen: {
        ...current.chosen,
        ...Object.fromEntries(unmatched.map((column) => [column.index, target])),
      },
    }))
  }

  return (
    <div className="space-y-4">
      <section className="grid gap-4 rounded-xl border border-neutral-200 bg-white p-4 sm:grid-cols-2 sm:p-5">
        <SelectField
          label="The headings are in row"
          value={layout.header_row}
          disabled={loading}
          hint={`${layout.data_rows.toLocaleString()} rows of data below it.`}
          onChange={(e) => void reload({ headerRow: Number(e.target.value) })}
        >
          {batch.top_rows.map((row, index) => (
            <option key={index} value={index + 1}>
              Row {index + 1}: {row.filter(Boolean).slice(0, 4).join(' | ').slice(0, 60) || '(empty)'}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Dates like 03/04/2021 mean"
          value={draft.dateOrder}
          onChange={(e) =>
            setDraft((current) => ({ ...current, dateOrder: e.target.value as DateOrder }))
          }
        >
          <option value="dmy">3 April 2021 (day first)</option>
          <option value="mdy">4 March 2021 (month first)</option>
        </SelectField>
        <SelectField
          label="Department"
          value={draft.departmentId}
          hint="Used for every row, unless a column below is set to Department."
          onChange={(e) =>
            setDraft((current) => ({ ...current, departmentId: e.target.value, locationId: '' }))
          }
        >
          <option value="">Taken from a column</option>
          {departments?.map((department) => (
            <option key={department.id} value={department.id}>
              {department.name}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Location"
          value={draft.locationId}
          disabled={!draft.departmentId}
          hint="Optional. For rows with no location of their own."
          onChange={(e) => setDraft((current) => ({ ...current, locationId: e.target.value }))}
        >
          <option value="">Not set</option>
          {locations?.map((location) => (
            <option key={location.id} value={location.id}>
              {locationLabel(location)}
            </option>
          ))}
        </SelectField>

        {templates.data && templates.data.length > 0 && (
          <div className="sm:col-span-2">
            <div className="flex items-end gap-2">
              <div className="min-w-0 flex-1">
                <SelectField
                  label="Use a saved matching"
                  value={templateId}
                  disabled={loading}
                  onChange={(e) => {
                    setTemplateId(e.target.value)
                    if (e.target.value) void reload({ templateId: Number(e.target.value) })
                  }}
                >
                  <option value="">Choose…</option>
                  {templates.data.map((template) => (
                    <option key={template.id} value={template.id}>
                      {template.name}
                    </option>
                  ))}
                </SelectField>
              </div>
              {templateId && (
                <Button
                  variant="secondary"
                  disabled={removeTemplate.isPending}
                  onClick={() =>
                    removeTemplate.mutate(Number(templateId), { onSuccess: () => setTemplateId('') })
                  }
                >
                  Remove
                </Button>
              )}
            </div>
          </div>
        )}
        {loadError && (
          <div className="sm:col-span-2">
            <ErrorNote>{loadError}</ErrorNote>
          </div>
        )}
      </section>

      <section aria-label="Columns">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-neutral-900">
            {layout.columns.length} columns in the file
          </h2>
          {unmatched.length > 0 && (
            <div className="flex items-center gap-2 text-xs text-neutral-600">
              {unmatched.length} not recognised:
              <button
                type="button"
                className="font-medium text-primary-600 hover:underline"
                onClick={() => setAllUnmatched('notes_extra')}
              >
                add all to notes
              </button>
              <button
                type="button"
                className="font-medium text-primary-600 hover:underline"
                onClick={() => setAllUnmatched('ignore')}
              >
                ignore all
              </button>
            </div>
          )}
        </div>
        <ul className={`space-y-2 ${loading ? 'opacity-60' : ''}`}>
          {layout.columns.map((column) => {
            const target = chosen[column.index] ?? 'ignore'
            const matched = String(column.index) in layout.confidence
            const ignored = target === 'ignore'
            return (
              <li
                key={column.index}
                className={`grid gap-2 rounded-xl border p-3 sm:grid-cols-2 sm:items-center sm:gap-4 ${
                  ignored ? 'border-neutral-200 bg-neutral-50' : 'border-neutral-200 bg-white'
                }`}
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium break-words text-neutral-900">
                      {column.header}
                    </span>
                    {!matched && (
                      <span className="rounded-full bg-warning-100 px-2 py-0.5 text-xs font-medium text-warning-900">
                        Not recognised
                      </span>
                    )}
                  </div>
                  <div className="truncate text-xs text-neutral-500">
                    {column.samples.length > 0 ? `e.g. ${column.samples.join(' · ')}` : 'No values'}
                  </div>
                </div>
                <select
                  aria-label={`Where “${column.header}” goes`}
                  className={SELECT}
                  value={target}
                  onChange={(e) =>
                    setDraft((current) => ({
                      ...current,
                      chosen: { ...current.chosen, [column.index]: e.target.value },
                    }))
                  }
                >
                  {groups.map((group) => (
                    <optgroup key={group.label} label={group.label}>
                      {group.targets.map((option) => (
                        <option
                          key={option.key}
                          value={option.key}
                          disabled={
                            !option.repeatable && option.key !== target && taken.has(option.key)
                          }
                        >
                          {option.label}
                          {option.required ? ' *' : ''}
                        </option>
                      ))}
                    </optgroup>
                  ))}
                </select>
              </li>
            )
          })}
        </ul>
      </section>

      <section className="rounded-xl border border-neutral-200 bg-white p-4 sm:p-5">
        <SaveTemplateForm batch={batch} layout={layout} chosen={chosen} dateOrder={draft.dateOrder} />
      </section>

      {problems.length > 0 && (
        <ul className="rounded-lg bg-warning-50 px-3 py-2 text-sm text-warning-900">
          {problems.map((problem) => (
            <li key={problem}>{problem}</li>
          ))}
        </ul>
      )}
      <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-between">
        <Link
          to="/admin/import"
          className="inline-flex items-center justify-center rounded-lg border border-neutral-300 bg-white px-4 py-2.5 text-sm font-medium text-neutral-700 hover:bg-neutral-50"
        >
          Upload a different file
        </Link>
        <Button disabled={problems.length > 0 || loading} onClick={onContinue}>
          Check the rows
        </Button>
      </div>
    </div>
  )
}

// --- step 2: check rows -----------------------------------------------------------------

const ROW_STYLES: Record<RowStatus, { badge: string; label: string; border: string }> = {
  valid: { badge: 'bg-success-50 text-success-700', label: 'Ready', border: 'border-neutral-200' },
  warning: { badge: 'bg-warning-100 text-warning-900', label: 'Check', border: 'border-warning-300' },
  error: { badge: 'bg-danger-50 text-danger-700', label: 'Cannot import', border: 'border-danger-300' },
}

function RowCard({ row }: { row: ImportRow }) {
  const style = ROW_STYLES[row.status]
  const { 'Item name': name, ...rest } = row.values
  return (
    <li className={`rounded-xl border bg-white p-3 ${style.border}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-sm font-medium break-words text-neutral-900">
            {name ?? <span className="text-neutral-400">(no name)</span>}
          </div>
          <div className="text-xs text-neutral-500">Row {row.row} of the file</div>
        </div>
        <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${style.badge}`}>
          {style.label}
        </span>
      </div>

      {(row.errors.length > 0 || row.warnings.length > 0) && (
        <ul className="mt-2 space-y-1 text-sm">
          {row.errors.map((message, index) => (
            <li key={`e${index}`} className="break-words text-danger-700">
              <span className="font-medium">{message.column ?? 'Row'}:</span> {message.message}
            </li>
          ))}
          {row.warnings.map((message, index) => (
            <li key={`w${index}`} className="break-words text-warning-900">
              {message.column && <span className="font-medium">{message.column}: </span>}
              {message.message}
            </li>
          ))}
        </ul>
      )}
      {row.duplicates.length > 0 && (
        <div className="mt-1 text-sm">
          {row.duplicates.map((duplicate) => (
            <Link
              key={duplicate.id}
              to={`/inventory/${duplicate.id}`}
              target="_blank"
              className="mr-3 font-medium text-primary-600 hover:underline"
            >
              Open {duplicate.asset_id}
            </Link>
          ))}
        </div>
      )}

      {Object.keys(rest).length > 0 && (
        <dl className="mt-2 grid grid-cols-1 gap-x-4 gap-y-0.5 border-t border-neutral-100 pt-2 text-xs sm:grid-cols-2">
          {Object.entries(rest).map(([label, value]) => (
            <div key={label} className="flex min-w-0 gap-1.5">
              <dt className="shrink-0 text-neutral-500">{label}:</dt>
              <dd className="min-w-0 truncate text-neutral-800" title={value}>
                {value}
              </dd>
            </div>
          ))}
        </dl>
      )}
    </li>
  )
}

function PreviewStep({
  batch,
  mapping,
  onBack,
}: {
  batch: ImportBatch
  mapping: ImportMapping
  onBack: () => void
}) {
  const [status, setStatus] = useState<RowStatus | null>(null)
  const [page, setPage] = useState(0)
  const [includeWarnings, setIncludeWarnings] = useState(true)
  const [skipDuplicates, setSkipDuplicates] = useState(true)
  const [confirming, setConfirming] = useState(false)
  const preview = usePreview(batch.id, mapping, status, page, true)
  const commit = useCommitImport(batch.id)
  const report = useDownload()

  const summary = preview.data?.summary
  const pages = Math.max(1, Math.ceil((preview.data?.matching ?? 0) / PREVIEW_PAGE_SIZE))
  // Duplicates are warnings; rows held back by one switch are not counted twice.
  const willImport = summary
    ? summary.valid +
      (includeWarnings ? summary.warnings - (skipDuplicates ? summary.duplicates : 0) : 0)
    : 0
  const tabs: { key: RowStatus | null; label: string; count: number | undefined }[] = [
    { key: null, label: 'All', count: summary?.rows },
    { key: 'valid', label: 'Ready', count: summary?.valid },
    { key: 'warning', label: 'Check', count: summary?.warnings },
    { key: 'error', label: 'Cannot import', count: summary?.errors },
  ]

  if (preview.isError) {
    return (
      <div className="space-y-4">
        <ErrorNote>
          {errorMessages(preview.error).map((message) => (
            <span key={message} className="block">
              {message}
            </span>
          ))}
        </ErrorNote>
        <Button variant="secondary" onClick={onBack}>
          Back to the columns
        </Button>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {preview.isPending && <p className="text-sm text-neutral-500">Checking every row…</p>}

      {summary && preview.data && (
        <>
          <div className="rounded-xl border border-neutral-200 bg-white p-4 text-sm text-neutral-700">
            <strong className="text-neutral-900">Nothing has been imported yet.</strong> Of{' '}
            {summary.rows.toLocaleString()} rows, {summary.valid.toLocaleString()} are ready,{' '}
            {summary.warnings.toLocaleString()} need a look and{' '}
            {summary.errors.toLocaleString()} cannot be imported
            {summary.duplicates > 0 &&
              `; ${summary.duplicates.toLocaleString()} match items already in the inventory`}
            .
          </div>

          <div className="flex flex-wrap gap-2" role="group" aria-label="Show rows">
            {tabs.map((tab) => (
              <button
                key={tab.label}
                type="button"
                aria-pressed={status === tab.key}
                onClick={() => {
                  setStatus(tab.key)
                  setPage(0)
                }}
                className={`rounded-lg border px-3 py-2 text-sm font-medium ${
                  status === tab.key
                    ? 'border-neutral-900 bg-neutral-900 text-white'
                    : 'border-neutral-300 bg-white text-neutral-700 hover:bg-neutral-50'
                }`}
              >
                {tab.label} <span className="tabular-nums">({tab.count?.toLocaleString()})</span>
              </button>
            ))}
          </div>

          {preview.data.rows.length === 0 && (
            <p className="rounded-xl border border-dashed border-neutral-300 p-6 text-center text-sm text-neutral-600">
              No rows of this kind.
            </p>
          )}
          <ul className={`space-y-2 ${preview.isPlaceholderData ? 'opacity-60' : ''}`}>
            {preview.data.rows.map((row) => (
              <RowCard key={row.row} row={row} />
            ))}
          </ul>
          {pages > 1 && (
            <div className="flex items-center justify-between text-sm text-neutral-600">
              <Button variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>
                Previous
              </Button>
              <span>
                Page {page + 1} of {pages}
              </span>
              <Button
                variant="secondary"
                disabled={page >= pages - 1}
                onClick={() => setPage(page + 1)}
              >
                Next
              </Button>
            </div>
          )}

          <section className="space-y-3 rounded-xl border border-neutral-200 bg-white p-4 sm:p-5">
            <label className="flex items-start gap-3 text-sm text-neutral-700">
              <input
                type="checkbox"
                className="mt-0.5 size-5 shrink-0 rounded border-neutral-300 accent-secondary-600"
                checked={includeWarnings}
                onChange={(e) => setIncludeWarnings(e.target.checked)}
              />
              <span>
                <span className="font-medium">Import the rows marked “Check” as well</span>
                <span className="block text-xs text-neutral-500">
                  Their values were read, but something about them is unusual.
                </span>
              </span>
            </label>
            <label className="flex items-start gap-3 text-sm text-neutral-700">
              <input
                type="checkbox"
                className="mt-0.5 size-5 shrink-0 rounded border-neutral-300 accent-secondary-600"
                checked={skipDuplicates}
                onChange={(e) => setSkipDuplicates(e.target.checked)}
              />
              <span>
                <span className="font-medium">
                  Leave out rows that match an item already in the inventory
                </span>
                <span className="block text-xs text-neutral-500">
                  Same manufacturer and serial number. Keeps a file uploaded twice from doubling up.
                </span>
              </span>
            </label>
            {summary.errors > 0 && (
              <button
                type="button"
                className="inline-flex items-center gap-2 text-sm font-medium text-primary-600 hover:underline disabled:text-neutral-400"
                disabled={report.busy !== null}
                onClick={() =>
                  void report.download(
                    `import-${batch.id}-errors`,
                    `/imports/${batch.id}/error-report`,
                    'xlsx',
                  )
                }
              >
                <DownloadIcon />
                {report.busy ? 'Preparing…' : `Download the ${summary.errors} rows that cannot be imported`}
              </button>
            )}
            {report.error && <ErrorNote>{report.error}</ErrorNote>}
          </section>

          <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-between">
            <Button variant="secondary" onClick={onBack}>
              Back to the columns
            </Button>
            <Button disabled={willImport === 0} onClick={() => setConfirming(true)}>
              Import {willImport.toLocaleString()} {willImport === 1 ? 'item' : 'items'}
            </Button>
          </div>
        </>
      )}

      {confirming && summary && (
        <Modal title="Import these items?" onClose={() => setConfirming(false)}>
          <div className="space-y-4 text-sm text-neutral-600">
            <p>
              <strong className="text-neutral-900">{willImport.toLocaleString()}</strong>{' '}
              {willImport === 1 ? 'item' : 'items'} will be added to{' '}
              <strong>{batch.category.name}</strong>, each with a new asset ID.{' '}
              {(summary.rows - willImport).toLocaleString()} rows will be left out.
            </p>
            <p className="rounded-lg bg-warning-50 px-3 py-2 text-warning-900">
              This cannot be undone in one step: items are never deleted in bulk. Check a few rows
              above first if you are unsure.
            </p>
            <ErrorNote>{commit.isError && errorMessage(commit.error)}</ErrorNote>
            <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
              <Button variant="secondary" onClick={() => setConfirming(false)}>
                Cancel
              </Button>
              <Button
                disabled={commit.isPending}
                onClick={() =>
                  commit.mutate({ include_warnings: includeWarnings, skip_duplicates: skipDuplicates })
                }
              >
                {commit.isPending ? 'Importing…' : 'Import'}
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  )
}

// --- step 3: done -----------------------------------------------------------------------

function DoneStep({ batch }: { batch: ImportBatch }) {
  const report = useDownload()
  const left = (batch.failed_count ?? 0) + (batch.skipped_count ?? 0)
  const link =
    'inline-flex items-center justify-center rounded-lg px-4 py-2.5 text-sm font-medium'
  return (
    <div className="space-y-4 lg:max-w-2xl">
      <div className="rounded-xl border border-success-200 bg-success-50 p-4 sm:p-5">
        <h2 className="text-lg font-semibold text-success-900">
          {(batch.imported_count ?? 0).toLocaleString()}{' '}
          {batch.imported_count === 1 ? 'item' : 'items'} imported
        </h2>
        <p className="mt-1 text-sm text-success-900">
          Each has its own asset ID and is marked as imported. They have no photos yet: staff can
          find them under <strong>Inventory → Filters → Photos → No photo yet</strong>, or by
          scanning the QR sticker, and add a photo from the item's page.
        </p>
      </div>

      {left > 0 && (
        <div className="rounded-xl border border-warning-300 bg-white p-4 sm:p-5">
          <h2 className="text-sm font-semibold text-neutral-900">
            {left.toLocaleString()} {left === 1 ? 'row was' : 'rows were'} left out
          </h2>
          <p className="mt-1 text-sm text-neutral-600">
            {batch.failed_count} with errors, {batch.skipped_count} skipped (duplicates or held
            back). The report lists each with the reason; correct the cells and upload that same
            file.
          </p>
          <Button
            variant="secondary"
            className="mt-3 w-full gap-2 sm:w-auto"
            disabled={report.busy !== null}
            onClick={() =>
              void report.download(
                `import-${batch.id}-not-imported`,
                `/imports/${batch.id}/error-report`,
                'xlsx',
              )
            }
          >
            <DownloadIcon />
            {report.busy ? 'Preparing…' : 'Download the error report'}
          </Button>
          {report.error && <ErrorNote>{report.error}</ErrorNote>}
        </div>
      )}

      <div className="flex flex-col gap-2 sm:flex-row">
        {(batch.imported_count ?? 0) > 0 && (
          <Link
            to={`/inventory?import_batch_id=${batch.id}`}
            className={`${link} bg-primary-800 text-white hover:bg-primary-900`}
          >
            See the imported items
          </Link>
        )}
        <Link
          to="/admin/import"
          className={`${link} border border-neutral-300 bg-white text-neutral-700 hover:bg-neutral-50`}
        >
          Import another file
        </Link>
      </div>
    </div>
  )
}

function Wizard({ batch }: { batch: ImportBatch }) {
  const [draft, setDraft] = useState(() => initialDraft(batch))
  const [checking, setChecking] = useState(false)
  const mapping = useMemo(() => toMapping(draft), [draft])

  if (batch.status === 'imported') {
    return (
      <>
        <Steps current={3} />
        <DoneStep batch={batch} />
      </>
    )
  }
  return checking ? (
    <>
      <Steps current={2} />
      <PreviewStep batch={batch} mapping={mapping} onBack={() => setChecking(false)} />
    </>
  ) : (
    <>
      <Steps current={1} />
      <MapStep batch={batch} draft={draft} setDraft={setDraft} onContinue={() => setChecking(true)} />
    </>
  )
}

export function ImportWizardPage() {
  const { id } = useParams()
  const { data: batch, isPending, isError, error } = useImport(Number(id))
  return (
    <>
      <Link to="/admin/import" className="mb-3 inline-block text-sm text-primary-600 hover:underline">
        ← Import
      </Link>
      {isPending && <p className="text-sm text-neutral-500">Loading…</p>}
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {batch && (
        <>
          <PageHeader
            title={batch.filename}
            description={`Into ${batch.category.name}${batch.sheet ? ` · sheet “${batch.sheet}”` : ''}`}
          />
          <Wizard key={batch.id} batch={batch} />
        </>
      )}
    </>
  )
}
