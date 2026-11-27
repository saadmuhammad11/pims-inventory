import { useState } from 'react'

import { Button } from '@/components/ui'
import type { ConditionAssessment } from '@/features/conditionRatings/api'
import { RateDialog } from '@/features/conditionRatings/RateDialog'
import { formatDate } from '@/features/items/format'
import { useTr } from '@/lib/i18n/tr'

/** Under the item's condition: who rated it, whether an expert is asked, and
 * (for an expert of its category) the Rate condition button. */
export function ConditionAssessmentNote({
  item,
  assessment,
}: {
  item: { id: number; name: string; asset_id: string; condition_rating: number | null }
  assessment: ConditionAssessment
}) {
  const { tr, locale } = useTr()
  const [rating, setRating] = useState(false)
  return (
    <div className="mt-2 space-y-2 text-xs text-neutral-600">
      {assessment.pending && (
        <p>
          <span className="rounded-full bg-warning-100 px-2 py-0.5 font-medium text-warning-900">
            {tr('Waiting for an expert to rate it')}
          </span>
        </p>
      )}
      {assessment.rated_by && assessment.rated_at && (
        <p>
          {tr('Rated by {name} on {date}', {
            name: assessment.rated_by.full_name,
            date: formatDate(assessment.rated_at, locale),
          })}
          {assessment.note && ` — ${assessment.note}`}
        </p>
      )}
      {assessment.can_rate && (
        <Button variant="secondary" onClick={() => setRating(true)}>
          {item.condition_rating === null ? tr('Rate condition') : tr('Rate again')}
        </Button>
      )}
      {rating && (
        <RateDialog item={item} current={item.condition_rating} onClose={() => setRating(false)} />
      )}
    </div>
  )
}
