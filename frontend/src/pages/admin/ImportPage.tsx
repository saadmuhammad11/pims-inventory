import { type FormEvent, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { DownloadIcon } from '@/components/icons'
import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, SelectField } from '@/components/ui'
import { useImports, useUploadImport } from '@/features/imports/api'
import { formatDate } from '@/features/items/format'
import { useDownload } from '@/features/reports/api'
import { useCategories } from '@/features/reference/api'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

/** Step 1 of an import: choose the category and the file. */
export function ImportPage() {
  const navigate = useNavigate()
  const { data: categories } = useCategories()
  const imports = useImports()
  const upload = useUploadImport()
  const template = useDownload()
  const [categoryId, setCategoryId] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const category = categories?.find((candidate) => String(candidate.id) === categoryId)
  const { tr } = useTr()

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!file || !categoryId) return
    upload.mutate(
      { file, categoryId: Number(categoryId) },
      { onSuccess: (batch) => navigate(`/admin/import/${batch.id}`) },
    )
  }

  return (
    <>
      <PageHeader
        title={tr('Import from a register')}
        description={tr(
          'Bring an existing Excel or CSV register into the inventory. Nothing is added until you have checked every row.',
        )}
      />

      <form
        onSubmit={onSubmit}
        className="space-y-4 rounded-xl border border-neutral-200 bg-white p-4 sm:p-5 lg:max-w-2xl"
      >
        <SelectField
          label={tr('Category *')}
          required
          value={categoryId}
          hint={tr(
            'Every row of the file becomes an item of this category. Import one category at a time.',
          )}
          onChange={(e) => setCategoryId(e.target.value)}
        >
          <option value="">{tr('Select…')}</option>
          {categories?.map((option) => (
            <option key={option.id} value={option.id}>
              {option.name}
            </option>
          ))}
        </SelectField>

        <div>
          <span className="mb-1 block text-sm font-medium text-neutral-700">{tr('File *')}</span>
          <input
            ref={input}
            type="file"
            accept=".xlsx,.xlsm,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            className="hidden"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="secondary" onClick={() => input.current?.click()}>
              {file ? tr('Choose another file') : tr('Choose a file')}
            </Button>
            <span className="min-w-0 text-sm break-all text-neutral-600">
              {file ? file.name : tr('Excel (.xlsx) or CSV')}
            </span>
          </div>
          <p className="mt-1 text-xs text-neutral-500">
            {tr(
              'Titles, blank rows and merged headings above the table are fine. Old .xls files must be saved as .xlsx first.',
            )}
          </p>
        </div>

        <ErrorNote>{upload.isError && errorMessage(upload.error)}</ErrorNote>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <Button type="submit" disabled={!file || !categoryId || upload.isPending}>
            {upload.isPending ? tr('Reading the file…') : tr('Upload and continue')}
          </Button>
          <button
            type="button"
            className="inline-flex items-center justify-center gap-2 text-sm font-medium text-primary-600 hover:underline disabled:text-neutral-400 disabled:no-underline"
            disabled={!category || template.busy !== null}
            title={category ? undefined : tr('Choose a category first')}
            onClick={() =>
              category &&
              void template.download(
                `import-template-${category.code.toLowerCase()}`,
                `/imports/template?category_id=${category.id}`,
                'xlsx',
              )
            }
          >
            <DownloadIcon />
            {category
              ? tr('Blank template for {category}', { category: category.name })
              : tr('Blank template')}
          </button>
        </div>
        {template.error && <ErrorNote>{template.error}</ErrorNote>}
      </form>

      <h2 className="mt-8 mb-3 text-sm font-semibold text-neutral-900">{tr('Recent uploads')}</h2>
      {imports.isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {imports.isError && <ErrorNote>{errorMessage(imports.error)}</ErrorNote>}
      {imports.data?.items.length === 0 && (
        <p className="text-sm text-neutral-500">{tr('Nothing has been uploaded yet.')}</p>
      )}
      <ul className="space-y-2 lg:max-w-2xl">
        {imports.data?.items.map((batch) => (
          <li key={batch.id}>
            <Link
              to={`/admin/import/${batch.id}`}
              className="flex items-start justify-between gap-3 rounded-xl border border-neutral-200 bg-white p-4 hover:border-secondary-600"
            >
              <div className="min-w-0">
                <div dir="auto" className="truncate text-sm font-medium text-neutral-900">
                  {batch.filename}
                </div>
                <div className="text-xs text-neutral-500">
                  {batch.category.name} · {formatDate(batch.created_at)} ·{' '}
                  {batch.created_by.full_name}
                </div>
              </div>
              <span
                className={`shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${
                  batch.status === 'imported'
                    ? 'bg-success-50 text-success-700'
                    : 'bg-warning-50 text-warning-800'
                }`}
              >
                {batch.status === 'imported'
                  ? tr('{count} imported', { count: batch.imported_count ?? 0 })
                  : batch.status === 'importing'
                    ? tr('Stopped part way')
                    : tr('Not imported yet')}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  )
}
