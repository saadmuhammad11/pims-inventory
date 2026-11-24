import { AuthImage } from '@/components/AuthImage'
import type { Severity } from '@/features/areaChecks/api'
import type { Box } from '@/features/areaChecks/review'
import { useTr } from '@/lib/i18n/tr'

// Status colours (never brand colours): the outline says how serious it is.
const OUTLINE: Record<Severity, string> = {
  critical: 'border-danger-500 bg-danger-500/10',
  high: 'border-attention-800 bg-attention-800/10',
  medium: 'border-warning-500 bg-warning-500/10',
  low: 'border-neutral-100 bg-neutral-100/10',
}
const TAG: Record<Severity, string> = {
  critical: 'bg-danger-600 text-white',
  high: 'bg-attention-800 text-white',
  medium: 'bg-warning-500 text-warning-950',
  low: 'bg-neutral-100 text-neutral-900',
}

export interface Region {
  box: Box
  label: string
  severity: Severity
  /** Drawn with a dashed outline: the model was not sure. */
  uncertain?: boolean
  /** Drawn more strongly (the row the pointer is on). */
  active?: boolean
}

interface PhotoWithBoxesProps {
  photoId: number
  alt: string
  regions: Region[]
  purged?: boolean
}

/** A stored (blurred) photo with the flagged regions drawn over it. */
export function PhotoWithBoxes({ photoId, alt, regions, purged }: PhotoWithBoxesProps) {
  const { tr } = useTr()
  if (purged) {
    return (
      <div className="flex aspect-[4/3] items-center justify-center rounded-lg bg-neutral-100 text-sm text-neutral-500">
        {tr('This photo has been deleted (retention policy)')}
      </div>
    )
  }
  return (
    // The boxes are fractions of the picture: they must not mirror in Urdu.
    <div dir="ltr" className="relative overflow-hidden rounded-lg bg-neutral-900">
      <AuthImage path={`/area-checks/photos/${photoId}`} alt={alt} className="block w-full" />
      {regions.map((region, index) => (
        <div
          key={index}
          className={`pointer-events-none absolute border-2 ${OUTLINE[region.severity]} ${
            region.uncertain ? 'border-dashed' : ''
          } ${region.active ? 'ring-2 ring-white' : ''}`}
          style={{
            left: `${region.box.x * 100}%`,
            top: `${region.box.y * 100}%`,
            width: `${region.box.width * 100}%`,
            height: `${region.box.height * 100}%`,
          }}
        >
          <span
            className={`absolute top-0 left-0 px-1 font-mono text-[10px] leading-4 font-semibold ${TAG[region.severity]}`}
          >
            {region.label}
          </span>
        </div>
      ))}
    </div>
  )
}
