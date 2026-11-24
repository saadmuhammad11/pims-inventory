import { ErrorNote } from '@/components/ui'
import { useAllLocations, useAreaTypes, useSetAreaType } from '@/features/areaChecks/api'
import { EmptyState } from '@/features/reference/adminUi'
import { locationLabel, useDepartments } from '@/features/reference/api'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

/** One select per location: the kind of area decides what is checked there. */
export function AreaTypesTab() {
  const { tr } = useTr()
  const { data: locations, isPending, isError, error } = useAllLocations()
  const { data: departments = [] } = useDepartments()
  const { data: areaTypes = [] } = useAreaTypes()
  const setAreaType = useSetAreaType()
  const unset = locations?.filter((location) => !location.area_type).length ?? 0

  return (
    <>
      <p className="mb-4 text-sm text-neutral-600">
        {tr(
          'Say what kind of place each location is. A photo taken there is checked against the checklist items for that kind of area.',
        )}
        {unset > 0 && (
          <>
            {' '}
            <strong className="text-warning-800">
              {unset === 1
                ? tr('1 location has no area type yet')
                : tr('{count} locations have no area type yet', { count: unset })}
            </strong>{' '}
            {tr('- photos taken there cannot be checked until one is chosen.')}
          </>
        )}
      </p>
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      <ErrorNote>{setAreaType.isError && errorMessage(setAreaType.error)}</ErrorNote>
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {locations?.length === 0 && (
        <EmptyState>
          {tr('No locations yet. Add them under Departments & locations.')}
        </EmptyState>
      )}

      {departments.map((department) => {
        const rows = locations?.filter((l) => l.department_id === department.id) ?? []
        if (rows.length === 0) return null
        return (
          <section key={department.id} className="mb-6">
            <h2 className="mb-2 text-sm font-semibold tracking-wide text-neutral-500 uppercase">
              {department.name}
            </h2>
            <ul className="divide-y divide-neutral-200 rounded-xl border border-neutral-200 bg-white">
              {rows.map((location) => (
                <li
                  key={location.id}
                  className="flex flex-col gap-2 p-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <span className="text-sm font-medium text-neutral-900">
                    {locationLabel(location)}
                  </span>
                  <select
                    aria-label={tr('Area type of {place}', { place: locationLabel(location) })}
                    className={`w-full rounded-lg border bg-white px-3 py-2 text-sm sm:w-64 ${
                      location.area_type
                        ? 'border-neutral-300 text-neutral-900'
                        : 'border-warning-500 text-neutral-600'
                    }`}
                    value={location.area_type ?? ''}
                    disabled={setAreaType.isPending}
                    onChange={(e) =>
                      setAreaType.mutate({ id: location.id, area_type: e.target.value || null })
                    }
                  >
                    <option value="">{tr('Not set')}</option>
                    {areaTypes.map((a) => (
                      <option key={a.value} value={a.value}>
                        {tr(a.label)}
                      </option>
                    ))}
                  </select>
                </li>
              ))}
            </ul>
          </section>
        )
      })}
    </>
  )
}
