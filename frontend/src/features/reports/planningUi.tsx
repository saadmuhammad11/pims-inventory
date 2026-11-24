import { useSearchParams } from 'react-router'

import { DownloadIcon } from '@/components/icons'
import { Button, ErrorNote, SelectField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { useCategories, useDepartments } from '@/features/reference/api'
import { useDownload } from '@/features/reports/api'
import { useTr } from '@/lib/i18n/tr'

// Shared by the equipment downtime and replacement plan pages.

export const TH = 'px-3 py-2 text-start text-xs font-semibold text-neutral-600'
export const TD = 'px-3 py-2 align-top text-sm text-neutral-800'

export function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="rounded-xl border border-neutral-200 bg-white p-4">
      <div className="text-xs font-medium text-neutral-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold text-neutral-900 tabular-nums">{value}</div>
      {note && <div className="mt-0.5 text-xs text-neutral-500">{note}</div>}
    </div>
  )
}

/** The page's filters live in the address, so a view can be bookmarked or shared. */
export function useParamState() {
  const [params, setParams] = useSearchParams()
  function set(key: string, value: string) {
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
  return [params, set] as const
}

export function ScopeFields({
  params,
  set,
}: {
  params: URLSearchParams
  set: (key: string, value: string) => void
}) {
  const { tr } = useTr()
  const { data: departments } = useDepartments()
  const { data: categories } = useCategories()
  return (
    <>
      <SelectField
        label={tr('Department')}
        value={params.get('department_id') ?? ''}
        onChange={(e) => set('department_id', e.target.value)}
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
        value={params.get('category_id') ?? ''}
        onChange={(e) => set('category_id', e.target.value)}
      >
        <option value="">{tr('All categories')}</option>
        {categories?.map((category) => (
          <option key={category.id} value={category.id}>
            {category.name}
          </option>
        ))}
      </SelectField>
    </>
  )
}

/** PDF and Excel of a report: `${base}/pdf${query}` and `${base}/xlsx${query}`. */
export function DownloadButtons({ name, base, query }: { name: string; base: string; query: string }) {
  const { tr } = useTr()
  const { can } = useAuth()
  const { download, busy, error } = useDownload()
  if (!can('exports:create')) return null
  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
      {(['pdf', 'xlsx'] as const).map((format) => (
        <Button
          key={format}
          variant="secondary"
          className="gap-2"
          disabled={busy !== null}
          onClick={() => void download(name, `${base}/${format}${query}`, format)}
        >
          <DownloadIcon />
          {busy === name ? tr('Preparing…') : format === 'pdf' ? tr('Download PDF') : tr('Download Excel')}
        </Button>
      ))}
      {error && <ErrorNote>{error}</ErrorNote>}
    </div>
  )
}
