import { Link } from 'react-router'

import type { ItemSummary } from '@/features/items/types'
import { useTr } from '@/lib/i18n/tr'

/** Other items with the same manufacturer + serial number. A warning only. */
export function DuplicateWarning({
  duplicates,
  note,
}: {
  duplicates: ItemSummary[] | undefined
  /** Replaces the closing line (the Add Item wording) where it does not fit. */
  note?: string
}) {
  const { tr } = useTr()
  if (!duplicates?.length) return null
  return (
    <div role="alert" className="rounded-lg border border-warning-300 bg-warning-50 p-3 text-sm">
      <p className="font-medium text-warning-900">
        {tr('This manufacturer and serial number is already registered')}
      </p>
      <ul className="mt-1 space-y-0.5 text-warning-900">
        {duplicates.map((item) => (
          <li key={item.id}>
            <Link
              to={`/inventory/${item.id}`}
              className="font-medium underline"
              dir="ltr"
            >
              {item.asset_id}
            </Link>{' '}
            — {item.name}, {item.department.name}
          </li>
        ))}
      </ul>
      <p className="mt-1 text-warning-800">
        {note ?? tr('Check you are not registering the same item twice. You can still save.')}
      </p>
    </div>
  )
}
