import { type FormEvent, useState } from 'react'

import { Button, ErrorNote, Modal, TextAreaField } from '@/components/ui'
import { useRateItem } from '@/features/conditionRatings/api'
import { CONDITION_RUBRIC, conditionBand } from '@/features/items/format'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

/** An expert rates one item's condition (a request or not). */
export function RateDialog({
  item,
  current,
  onClose,
}: {
  item: { id: number; name: string; asset_id: string }
  current: number | null
  onClose: () => void
}) {
  const { tr } = useTr()
  const rate = useRateItem(item.id)
  const [rating, setRating] = useState<number | null>(null)
  const [note, setNote] = useState('')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (rating === null) return
    rate.mutate({ condition_rating: rating, note: note.trim() || null }, { onSuccess: onClose })
  }

  return (
    <Modal title={tr('Rate condition: {name}', { name: item.name })} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <p className="text-sm text-neutral-600">
          <span dir="ltr" className="font-mono text-xs">
            {item.asset_id}
          </span>
          {current !== null && ` · ${tr('Rated now: {rating}/10', { rating: current })}`}
        </p>
        <div className="grid grid-cols-5 gap-2" role="radiogroup" aria-label={tr('Condition rating')}>
          {Array.from({ length: 10 }, (_, index) => 10 - index).map((value) => {
            const selected = rating === value
            return (
              <button
                key={value}
                type="button"
                role="radio"
                aria-checked={selected}
                onClick={() => setRating(value)}
                className={`h-12 rounded-lg border text-base font-semibold transition-colors ${
                  selected
                    ? `${conditionBand(value).style} border-transparent text-white`
                    : 'border-neutral-300 bg-white text-neutral-700 hover:bg-neutral-50'
                }`}
              >
                {value}
              </button>
            )
          })}
        </div>
        <p className="text-sm text-neutral-600" aria-live="polite">
          {rating === null
            ? tr('Choose a rating from 1 to 10.')
            : `${rating}/10 — ${tr(conditionBand(rating).description)}`}
        </p>
        <ul className="grid gap-1 text-xs text-neutral-600 sm:grid-cols-2">
          {CONDITION_RUBRIC.map((band) => (
            <li key={band.label} className="flex items-center gap-2">
              <span className={`size-2.5 shrink-0 rounded-full ${band.style}`} />
              <span dir="ltr">{band.label}</span> {tr(band.description)}
            </li>
          ))}
        </ul>
        <TextAreaField
          label={tr('Note')}
          hint={tr('What you saw, if it helps the next person.')}
          value={note}
          maxLength={2000}
          onChange={(event) => setNote(event.target.value)}
        />
        {rate.isError && <ErrorNote>{errorMessage(rate.error)}</ErrorNote>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={rating === null || rate.isPending}>
            {tr('Save rating')}
          </Button>
          <Button variant="secondary" onClick={onClose}>
            {tr('Cancel')}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
