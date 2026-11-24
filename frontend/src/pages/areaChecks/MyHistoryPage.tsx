import { useState } from 'react'
import { Link } from 'react-router'

import { HistoryRows } from '@/features/areaChecks/HistoryRows'
import { useMyHistory } from '@/features/areaChecks/capture'
import { useStaffText } from '@/lib/i18n/staffText'

const PAGE = 30
const MOST = 100 // the API's largest page

/**
 * The person's own checks: photo, date and time, one coloured mark. Nothing
 * else on purpose - what was found and where is the administrator's screen.
 */
export function MyHistoryPage() {
  const { t, language, dir } = useStaffText()
  const [limit, setLimit] = useState(PAGE)
  const { data, isPending, isError, isFetching } = useMyHistory(limit)

  return (
    <div lang={language} dir={dir} className="mx-auto max-w-xl">
      <h1 className="mb-4 text-2xl font-semibold text-neutral-900">{t.historyTitle}</h1>

      {isError && (
        <p role="alert" className="rounded-xl bg-danger-50 px-4 py-3 text-base text-danger-700">
          {t.historyFailed}
        </p>
      )}
      {isPending && <p className="text-base text-neutral-500">{t.loading}</p>}
      {data?.items.length === 0 && (
        <p className="rounded-xl border border-dashed border-neutral-300 px-4 py-10 text-center text-lg text-neutral-600">
          {t.historyEmpty}
        </p>
      )}
      {data && <HistoryRows entries={data.items} />}

      {data && data.total > data.items.length && limit < MOST && (
        <button
          type="button"
          disabled={isFetching}
          onClick={() => setLimit((current) => Math.min(current + PAGE, MOST))}
          className="mt-4 w-full rounded-2xl border border-neutral-300 bg-white py-4 text-lg font-medium text-neutral-800 hover:bg-neutral-50 disabled:opacity-60"
        >
          {t.showMore}
        </button>
      )}

      <Link
        to="/area-checks/submit"
        className="mt-4 block rounded-2xl border border-neutral-300 bg-white py-4 text-center text-lg font-medium text-neutral-800 hover:bg-neutral-50"
      >
        {t.back}
      </Link>
    </div>
  )
}
