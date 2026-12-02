// The dashboard's charts, drawn with plain SVG and elements (no chart library:
// the app loads nothing it does not bundle). They share one look: neutral-500
// labels at 11px, hairline gridlines, rounded ends, and a dark tooltip. Colour
// comes from the design tokens only - brand colours for plain series, semantic
// colours where the colour means a status or a condition.
import { type ReactNode, useEffect, useLayoutEffect, useRef, useState } from 'react'

import { useTr } from '@/lib/i18n/tr'

/** A round number at or above `value`, so the top gridline has a clean label. */
export function niceMax(value: number): number {
  if (value <= 0) return 1
  const magnitude = 10 ** Math.floor(Math.log10(value))
  const step = [1, 2, 2.5, 5, 10].find((candidate) => candidate * magnitude >= value) ?? 10
  return step * magnitude
}

/** The dark label that follows the pointer or sits under a tapped mark. */
function Tip({ children }: { children: ReactNode }) {
  return (
    <span className="pointer-events-none rounded-md bg-neutral-900 px-2 py-1 text-xs font-medium whitespace-nowrap text-white shadow-sm">
      {children}
    </span>
  )
}

/** Counts up to `value` once, on first show. Still for reduced-motion users. */
export function useCountUp(value: number, duration = 700): number {
  const [shown, setShown] = useState(value)
  const done = useRef(false)
  useEffect(() => {
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (done.current || still || value === 0) {
      setShown(value)
      return
    }
    done.current = true
    let frame = 0
    const start = performance.now()
    const tick = (now: number) => {
      const progress = Math.min((now - start) / duration, 1)
      setShown(Math.round(value * (1 - (1 - progress) ** 3))) // ease-out
      if (progress < 1) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [value, duration])
  return shown
}

function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(0)
  useLayoutEffect(() => {
    const element = ref.current
    if (!element) return
    setWidth(element.clientWidth)
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(() => setWidth(element.clientWidth))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  return [ref, width]
}

// --- donut --------------------------------------------------------------------------

export interface DonutSlice {
  key: string
  label: string
  value: number
  /** Token classes: the ring colour and the matching dot. */
  stroke: string
  dot: string
  /** Where the label row links to. */
  to?: ReactNode
}

/**
 * A ring of parts of a whole, the total in the middle. Each part is named and
 * counted in the rows beside it (rendered by the caller via `renderRow`), so
 * there is no separate legend to match up by colour.
 */
export function Donut({
  slices,
  total,
  caption,
  highlight,
}: {
  slices: DonutSlice[]
  total: number
  caption: string
  highlight: string | null
}) {
  const radius = 42
  const circumference = 2 * Math.PI * radius
  const gap = slices.filter((slice) => slice.value > 0).length > 1 ? 1.5 : 0
  let offset = 0
  return (
    <svg viewBox="0 0 120 120" className="size-40 shrink-0 -rotate-90" role="img" aria-label={`${total} ${caption}`}>
      <circle cx="60" cy="60" r={radius} className="fill-none stroke-neutral-100" strokeWidth="14" />
      {total > 0 &&
        slices.map((slice) => {
          const length = (slice.value / total) * circumference
          const dash = Math.max(length - gap, 0)
          const circle = (
            <circle
              key={slice.key}
              cx="60"
              cy="60"
              r={radius}
              className={`fill-none ${slice.stroke} transition-opacity ${
                highlight && highlight !== slice.key ? 'opacity-30' : ''
              }`}
              strokeWidth={highlight === slice.key ? 17 : 14}
              strokeDasharray={`${dash} ${circumference - dash}`}
              strokeDashoffset={-offset}
            />
          )
          offset += length
          return slice.value > 0 ? circle : null
        })}
      <g className="rotate-90" style={{ transformOrigin: '60px 60px' }}>
        <text x="60" y="58" textAnchor="middle" className="fill-neutral-900 text-[22px] font-semibold">
          {total.toLocaleString()}
        </text>
        <text x="60" y="73" textAnchor="middle" className="fill-neutral-500 text-[9px]">
          {caption}
        </text>
      </g>
    </svg>
  )
}

// --- condition heat strip -----------------------------------------------------------

const HEAT = [
  'bg-condition-1',
  'bg-condition-2',
  'bg-condition-3',
  'bg-condition-4',
  'bg-condition-5',
  'bg-condition-6',
  'bg-condition-7',
  'bg-condition-8',
  'bg-condition-9',
  'bg-condition-10',
]

/**
 * One bar, red at rating 1 through amber to green at 10, each segment as wide
 * as its share of items. Hover, focus or tap a segment for its count.
 */
export function HeatStrip({
  ratings,
  onPick,
}: {
  ratings: { rating: number; count: number }[]
  /** Opens the items with that rating. */
  onPick?: (rating: number) => void
}) {
  const { tr } = useTr()
  const [active, setActive] = useState<number | null>(null)
  const total = ratings.reduce((sum, row) => sum + row.count, 0)
  const filled = ratings.filter((row) => row.count > 0)
  const current = ratings.find((row) => row.rating === active)
  return (
    <div>
      <div className="flex h-9 w-full gap-0.5 overflow-hidden rounded-lg" onPointerLeave={() => setActive(null)}>
        {filled.map((row) => (
          <button
            key={row.rating}
            type="button"
            aria-label={
              row.count === 1
                ? tr('Condition {rating}: 1 item', { rating: row.rating })
                : tr('Condition {rating}: {count} items', { rating: row.rating, count: row.count })
            }
            className={`h-full min-w-1.5 ${HEAT[row.rating - 1]} outline-offset-[-2px] focus-visible:outline-2 focus-visible:outline-neutral-900 ${
              active !== null && active !== row.rating ? 'opacity-40' : ''
            }`}
            style={{ flexGrow: row.count, flexBasis: 0 }}
            onPointerEnter={() => setActive(row.rating)}
            onFocus={() => setActive(row.rating)}
            onBlur={() => setActive(null)}
            onClick={() => (active === row.rating && onPick ? onPick(row.rating) : setActive(row.rating))}
          />
        ))}
      </div>
      {/* The scale under the strip: each segment's rating, in step with it. */}
      <div className="mt-1 flex w-full gap-0.5 text-[11px] text-neutral-500 tabular-nums">
        {filled.map((row) => (
          <span key={row.rating} className="min-w-1.5 text-center" style={{ flexGrow: row.count, flexBasis: 0 }}>
            {row.count / total >= 0.04 ? row.rating : ''}
          </span>
        ))}
      </div>
      <div className="mt-2 flex h-6 items-center justify-between gap-3 text-[11px] text-neutral-500">
        {current ? (
          <Tip>
            {current.count === 1
              ? tr('Condition {rating}/10 · 1 item', { rating: current.rating })
              : tr('Condition {rating}/10 · {count} items', {
                  rating: current.rating,
                  count: current.count,
                })}{' '}
            · {Math.round((current.count / total) * 100)}%
          </Tip>
        ) : (
          <>
            <span>{tr('1 · needs replacing')}</span>
            <span>{tr('10 · new')}</span>
          </>
        )}
      </div>
    </div>
  )
}

// --- area chart ---------------------------------------------------------------------

export interface AreaPoint {
  key: string
  /** Under the axis, e.g. "Mar". */
  label: string
  /** In the tooltip, e.g. "March 2026". */
  title: string
  value: number
  /** Second tooltip line, e.g. "4 repairs". */
  detail?: string
}

/** A line with a soft fill beneath it, for one measure over time. */
export function AreaChart({
  points,
  format,
  formatAxis,
}: {
  points: AreaPoint[]
  format: (value: number) => string
  formatAxis: (value: number) => string
}) {
  const { tr } = useTr()
  const [box, width] = useWidth<HTMLDivElement>()
  const [active, setActive] = useState<number | null>(null)
  const height = 220
  const pad = { top: 12, right: 12, bottom: 24, left: 52 }
  const top = niceMax(Math.max(...points.map((point) => point.value), 0))
  const innerWidth = Math.max(width - pad.left - pad.right, 1)
  const innerHeight = height - pad.top - pad.bottom
  const x = (index: number) => pad.left + (points.length > 1 ? (index / (points.length - 1)) * innerWidth : innerWidth / 2)
  const y = (value: number) => pad.top + innerHeight - (value / top) * innerHeight
  const line = points.map((point, index) => `${index === 0 ? 'M' : 'L'}${x(index).toFixed(1)},${y(point.value).toFixed(1)}`).join(' ')
  const area = `${line} L${x(points.length - 1).toFixed(1)},${pad.top + innerHeight} L${x(0).toFixed(1)},${pad.top + innerHeight} Z`
  const ticks = [0, 0.5, 1].map((share) => top * share)
  // Narrow charts label every other month so the labels never collide.
  const every = width < 420 ? 2 : 1
  const current = active === null ? null : points[active]

  const pick = (clientX: number, target: Element) => {
    const left = target.getBoundingClientRect().left
    const index = Math.round(((clientX - left - pad.left) / innerWidth) * (points.length - 1))
    setActive(Math.min(Math.max(index, 0), points.length - 1))
  }

  return (
    // Drawn in pixels from the left edge: it must not be mirrored for Urdu.
    <div ref={box} dir="ltr" className="relative">
      {width > 0 && (
        <svg
          width={width}
          height={height}
          role="img"
          aria-label={tr('{count} months. Highest: {value}', {
            count: points.length,
            value: format(Math.max(...points.map((p) => p.value))),
          })}
          className="touch-pan-y"
          onPointerMove={(event) => pick(event.clientX, event.currentTarget)}
          onPointerDown={(event) => pick(event.clientX, event.currentTarget)}
          onPointerLeave={() => setActive(null)}
        >
          {ticks.map((tick) => (
            <g key={tick}>
              <line x1={pad.left} x2={width - pad.right} y1={y(tick)} y2={y(tick)} className="stroke-neutral-200" strokeDasharray={tick === 0 ? undefined : '2 4'} />
              <text x={pad.left - 8} y={y(tick) + 3.5} textAnchor="end" className="fill-neutral-500 text-[11px] tabular-nums">
                {formatAxis(tick)}
              </text>
            </g>
          ))}
          <path d={area} className="fill-secondary-100/70" />
          <path d={line} className="fill-none stroke-secondary-600" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
          {points.map((point, index) =>
            index % every === (points.length - 1) % every ? (
              <text key={point.key} x={x(index)} y={height - 6} textAnchor="middle" className="fill-neutral-500 text-[11px]">
                {point.label}
              </text>
            ) : null,
          )}
          {current && active !== null && (
            <g>
              <line x1={x(active)} x2={x(active)} y1={pad.top} y2={pad.top + innerHeight} className="stroke-neutral-400" />
              <circle cx={x(active)} cy={y(current.value)} r="4.5" className="fill-white stroke-secondary-600" strokeWidth="2" />
            </g>
          )}
        </svg>
      )}
      {current && active !== null && (
        <div
          className="pointer-events-none absolute top-0 flex -translate-x-1/2 flex-col items-center"
          style={{ left: Math.min(Math.max(x(active), 70), Math.max(width - 70, 70)) }}
        >
          <Tip>
            {current.title} · {format(current.value)}
            {current.detail ? ` · ${current.detail}` : ''}
          </Tip>
        </div>
      )}
    </div>
  )
}

// --- ranked bars --------------------------------------------------------------------

/** Horizontal bars, largest first, each value at the end of its bar. */
export function RankedBars({
  rows,
}: {
  rows: { key: string | number; label: string; value: number; to?: string }[]
}) {
  const max = Math.max(...rows.map((row) => row.value), 1)
  return (
    <ul className="space-y-2">
      {rows.map((row) => (
        <li key={row.key} className="grid grid-cols-[minmax(0,7.5rem)_1fr] items-center gap-3 text-sm">
          <span className="truncate text-neutral-700" title={row.label}>
            {row.label}
          </span>
          <span className="flex items-center gap-2">
            <span
              className="h-3.5 rounded-e-full bg-primary-700"
              style={{ width: `max(${(row.value / max) * 82}%, 4px)` }}
            />
            <span className="text-xs font-semibold text-neutral-900 tabular-nums">{row.value.toLocaleString()}</span>
          </span>
        </li>
      ))}
    </ul>
  )
}
