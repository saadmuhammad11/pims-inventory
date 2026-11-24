import { type ReactNode, useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import { DownloadIcon } from '@/components/icons'
import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, SelectField, TextField } from '@/components/ui'
import { queryString, useDownload } from '@/features/reports/api'
import { useCategories, useDepartments } from '@/features/reference/api'
import { useTr } from '@/lib/i18n/tr'

function ReportCard({
  title,
  children,
  extra,
  action,
}: {
  title: string
  children: ReactNode
  extra?: ReactNode
  action: ReactNode
}) {
  return (
    <li className="flex flex-col rounded-xl border border-neutral-200 bg-white p-4 sm:p-5">
      <h2 className="text-sm font-semibold text-neutral-900">{title}</h2>
      <p className="mt-1 flex-1 text-sm text-neutral-600">{children}</p>
      {extra && <div className="mt-3">{extra}</div>}
      <div className="mt-4">{action}</div>
    </li>
  )
}

export function ReportsPage() {
  const { tr } = useTr()
  const [params, setParams] = useSearchParams()
  const { data: departments } = useDepartments()
  const { data: categories } = useCategories()
  const { download, busy, error } = useDownload()
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')

  const scope = {
    department_id: params.get('department_id') ?? undefined,
    category_id: params.get('category_id') ?? undefined,
  }
  const scopeQuery = queryString(scope)

  function setScope(key: 'department_id' | 'category_id', value: string) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (value) next.set(key, value)
        else next.delete(key)
        return next
      },
      { replace: true },
    )
  }

  // The link to the inventory sits in the middle of this sentence.
  const narrower = tr(
    "One row per item with every detail, including each category's own fields as columns. For a narrower list, filter the {inventory} and use Export there.",
    { inventory: '\u0000' },
  ).split('\u0000')

  function button(name: string, label: string, path: string, extension: 'pdf' | 'xlsx') {
    return (
      <Button
        variant="secondary"
        className="w-full gap-2 sm:w-auto"
        disabled={busy !== null}
        onClick={() => void download(name, path, extension)}
      >
        <DownloadIcon />
        {busy === name ? tr('Preparing…') : label}
      </Button>
    )
  }

  return (
    <>
      <PageHeader
        title={tr('Reports')}
        description={tr(
          'Printable registers and exports. Every file records when it was generated and by whom.',
        )}
      />

      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:max-w-2xl">
        <SelectField
          label={tr('Department')}
          value={scope.department_id ?? ''}
          onChange={(e) => setScope('department_id', e.target.value)}
        >
          <option value="">{tr('All departments')}</option>
          {departments?.map((department) => (
            <option key={department.id} value={department.id}>
              {department.name}
            </option>
          ))}
        </SelectField>
        <SelectField
          label={tr('Category')}
          value={scope.category_id ?? ''}
          onChange={(e) => setScope('category_id', e.target.value)}
        >
          <option value="">{tr('All categories')}</option>
          {categories?.map((category) => (
            <option key={category.id} value={category.id}>
              {category.name}
            </option>
          ))}
        </SelectField>
      </div>

      {error && (
        <div className="mb-4">
          <ErrorNote>{error}</ErrorNote>
        </div>
      )}

      <ul className="grid gap-4 md:grid-cols-2">
        <ReportCard
          title={tr('Asset register')}
          action={button(
            'asset-register',
            tr('Download PDF'),
            `/exports/asset-register${scopeQuery}`,
            'pdf',
          )}
        >
          {tr(
            'Every item on record in asset ID order, whatever its status, with purchase cost totalled.',
          )}
        </ReportCard>
        <ReportCard
          title={tr('Department-wise inventory')}
          action={button(
            'department-inventory',
            tr('Download PDF'),
            `/exports/department-inventory${scopeQuery}`,
            'pdf',
          )}
        >
          {tr(
            'What each department holds, one department per page with its own total. Disposed items are left out.',
          )}
        </ReportCard>
        <ReportCard
          title={tr('Condemned and disposed register')}
          action={button(
            'condemned-disposed-register',
            tr('Download PDF'),
            `/exports/condemned-disposed-register${scopeQuery}`,
            'pdf',
          )}
        >
          {tr('Items written off, with the date, the reason and who authorised it.')}
        </ReportCard>
        <ReportCard
          title={tr('Repair history')}
          extra={
            <div className="grid grid-cols-2 gap-3">
              <TextField
                label={tr('From')}
                type="date"
                value={dateFrom}
                max={dateTo || undefined}
                onChange={(e) => setDateFrom(e.target.value)}
              />
              <TextField
                label={tr('To')}
                type="date"
                value={dateTo}
                min={dateFrom || undefined}
                onChange={(e) => setDateTo(e.target.value)}
              />
            </div>
          }
          action={button(
            'repair-history',
            tr('Download PDF'),
            `/exports/repair-history${queryString({ ...scope, date_from: dateFrom, date_to: dateTo })}`,
            'pdf',
          )}
        >
          {tr(
            'Every repair in the period with cost and downtime totals. Leave the dates empty for all repairs.',
          )}
        </ReportCard>
        <ReportCard
          title={tr('Inventory spreadsheet')}
          action={button('inventory', tr('Download Excel'), `/exports/items${scopeQuery}`, 'xlsx')}
        >
          {narrower[0]}
          <Link
            to={`/inventory${scopeQuery}`}
            className="font-medium text-primary-600 hover:underline"
          >
            {tr('inventory')}
          </Link>
          {narrower[1]}
        </ReportCard>
      </ul>

      <p className="mt-4 text-xs text-neutral-500">
        {tr('PDFs are A4 landscape. Large registers can take a little while to prepare.')}
      </p>
    </>
  )
}
