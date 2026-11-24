import { useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { useAuth } from '@/features/auth/useAuth'
import { formatDate } from '@/features/items/format'
import { locationLabel, useDepartments, useLocations } from '@/features/reference/api'
import {
  type Verification,
  useStartVerification,
  useVerifications,
} from '@/features/scan/api'
import { BIG_BUTTON } from '@/features/scan/ScanItemCard'
import { errorMessage } from '@/lib/api/client'
import { type StaffText, useStaffText } from '@/lib/i18n/staffText'
import { useTr } from '@/lib/i18n/tr'

export const VERIFICATION_STATUS: Record<Verification['status'], keyof StaffText> = {
  open: 'inProgress',
  finished: 'finished',
  cancelled: 'cancelled',
}
export const VERIFICATION_STATUS_STYLE: Record<Verification['status'], string> = {
  open: 'bg-attention-50 text-attention-800',
  finished: 'bg-success-50 text-success-700',
  cancelled: 'bg-neutral-100 text-neutral-600',
}

/**
 * Stock-take (administrators and managers): choose a room or ward and start
 * counting, or continue a count in progress; the counts done before.
 * A manager counts their own department's locations only.
 */
export function VerificationsPage() {
  const { t, language, dir, locale } = useStaffText()
  const { tr } = useTr()
  const { user, can } = useAuth()
  const navigate = useNavigate()
  const everywhere = can('inventory:view_all')
  const departments = useDepartments()
  const [chosenDepartment, setChosenDepartment] = useState<number | null>(null)
  const departmentId = everywhere ? chosenDepartment : (user?.department?.id ?? null)
  const locations = useLocations(departmentId)
  const [locationId, setLocationId] = useState<number | null>(null)
  const list = useVerifications()
  const start = useStartVerification()
  const open = list.data?.items.find(
    (row) => row.status === 'open' && row.location.id === locationId,
  )

  async function begin() {
    if (locationId === null) return
    if (open) {
      navigate(`/verifications/${open.id}?scan=1`)
      return
    }
    try {
      const created = await start.mutateAsync(locationId)
      navigate(`/verifications/${created.id}?scan=1`)
    } catch {
      // Shown below.
    }
  }

  const select =
    'w-full rounded-xl border border-neutral-300 bg-white px-3 py-3 text-base focus:border-secondary-500 focus:outline-none'

  return (
    <div lang={language} dir={dir} className="mx-auto flex max-w-2xl flex-col gap-6">
      <div>
        <h1 className="text-2xl font-semibold text-neutral-900">{t.stockTakeTitle}</h1>
        <p className="mt-1 text-base text-neutral-600">{t.stockTakeIntro}</p>
      </div>

      <section className="flex flex-col gap-4 rounded-2xl border border-neutral-200 bg-white p-4 shadow-sm">
        {everywhere && (
          <label className="flex flex-col gap-2 text-base font-medium text-neutral-800">
            {t.chooseDepartment}
            <select
              className={select}
              value={chosenDepartment ?? ''}
              onChange={(event) => {
                setChosenDepartment(event.target.value ? Number(event.target.value) : null)
                setLocationId(null)
              }}
            >
              <option value="">{t.choose}</option>
              {departments.data?.map((department) => (
                <option key={department.id} value={department.id}>
                  {department.name}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="flex flex-col gap-2 text-base font-medium text-neutral-800">
          {t.chooseLocation}
          <select
            className={select}
            value={locationId ?? ''}
            disabled={departmentId === null}
            onChange={(event) =>
              setLocationId(event.target.value ? Number(event.target.value) : null)
            }
          >
            <option value="">{t.choose}</option>
            {locations.data?.map((place) => (
              <option key={place.id} value={place.id}>
                {locationLabel(place, tr)}
              </option>
            ))}
          </select>
        </label>
        {start.isError && (
          <p role="alert" className="rounded-xl bg-danger-50 px-4 py-3 text-base text-danger-700">
            {errorMessage(start.error)}
          </p>
        )}
        <button
          type="button"
          disabled={locationId === null || start.isPending}
          onClick={() => void begin()}
          className={`${BIG_BUTTON} bg-primary-800 text-white`}
        >
          {open ? t.continueCount : t.startCount}
        </button>
      </section>

      <section>
        <h2 className="mb-3 text-lg font-semibold text-neutral-900">{t.recentCounts}</h2>
        {list.isPending ? (
          <p className="text-neutral-600">{t.loading}</p>
        ) : list.isError ? (
          <p role="alert" className="text-danger-700">
            {errorMessage(list.error)}
          </p>
        ) : list.data.items.length === 0 ? (
          <p className="text-neutral-600">{t.noCounts}</p>
        ) : (
          <ul className="flex flex-col gap-3">
            {list.data.items.map((row) => (
              <li key={row.id}>
                <Link
                  to={`/verifications/${row.id}`}
                  className="flex flex-col gap-2 rounded-2xl border border-neutral-200 bg-white p-4 shadow-sm hover:border-secondary-400"
                >
                  <div className="flex items-start justify-between gap-3">
                    <bdi className="text-base font-semibold text-neutral-900">
                      {locationLabel(row.location, tr)}
                    </bdi>
                    <span
                      className={`shrink-0 rounded-full px-3 py-1 text-sm font-medium ${VERIFICATION_STATUS_STYLE[row.status]}`}
                    >
                      {t[VERIFICATION_STATUS[row.status]]}
                    </span>
                  </div>
                  <span className="text-sm text-neutral-600">
                    <bdi>{row.department.name}</bdi> · <bdi>{formatDate(row.started_at, locale)}</bdi>{' '}
                    · <bdi>{row.started_by.full_name}</bdi>
                  </span>
                  <span className="text-sm text-neutral-700">
                    {t.countFound}: {row.counts.found} · {t.countMissing}: {row.counts.missing} ·{' '}
                    {t.countElsewhere}: {row.counts.elsewhere}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
