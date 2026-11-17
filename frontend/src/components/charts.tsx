// Charts for the dashboard, drawn with plain elements (no chart library: the
// app loads nothing it does not bundle). One series each, so no legend - the
// card title names what is measured. Labels stay in text colours; the mark
// alone carries the colour.
import { type ReactNode, useState } from 'react'

export interface BarRow {
  key: string | number
  label: ReactNode
  value: number
  /** Tailwind background class for the bar. Default: the single series green. */
  color?: string
  /** Shown after the value, e.g. a share. */
  note?: string
}

/** Horizontal bars for comparing a handful of named things. Sorted by the caller. */
export function BarList({ rows, emptyText }: { rows: BarRow[]; emptyText: string }) {
  const max = Math.max(...rows.map((row) => row.value), 1)
  if (rows.length === 0) return <p className="text-sm text-slate-500">{emptyText}</p>
  return (
    <ul className="space-y-2.5">
      {rows.map((row) => (
        <li key={row.key}>
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="min-w-0 truncate text-slate-700">{row.label}</span>
            <span className="shrink-0 font-medium text-slate-900 tabular-nums">
              {row.value.toLocaleString()}
              {row.note && <span className="ml-1.5 font-normal text-slate-500">{row.note}</span>}
            </span>
          </div>
          <div className="mt-1 h-2 rounded-r bg-slate-100">
            <div
              className={`h-2 rounded-r ${row.color ?? 'bg-emerald-600'}`}
              style={{ width: row.value > 0 ? `max(${(row.value / max) * 100}%, 3px)` : 0 }}
            />
          </div>
        </li>
      ))}
    </ul>
  )
}

export interface Column {
  key: string
  /** Under the bar, e.g. "Mar". */
  label: string
  /** In the tooltip, e.g. "March 2026". */
  title: string
  value: number
  /** Second tooltip line, e.g. "4 repairs". */
  detail?: string
}

/** A round number at or above `value`, so the top gridline has a clean label. */
export function niceMax(value: number): number {
  if (value <= 0) return 1
  const magnitude = 10 ** Math.floor(Math.log10(value))
  const step = [1, 2, 2.5, 5, 10].find((candidate) => candidate * magnitude >= value) ?? 10
  return step * magnitude
}

/** Vertical bars over time. Hover, tap or focus a bar for its exact figure. */
export function ColumnChart({
  columns,
  format,
  label,
}: {
  columns: Column[]
  format: (value: number) => string
  /** For screen readers: what the chart shows. */
  label: string
}) {
  const [active, setActive] = useState<string | null>(null)
  const top = niceMax(Math.max(...columns.map((column) => column.value)))
  const shown = columns.find((column) => column.key === active)

  return (
    <div role="group" aria-label={label}>
      {/* Fixed-height line so the plot does not jump when the tooltip text changes. */}
      <div className="mb-2 h-10 text-sm" aria-live="polite">
        {shown ? (
          <>
            <div className="font-medium text-slate-900">
              {shown.title}: {format(shown.value)}
            </div>
            <div className="text-slate-500">{shown.detail}</div>
          </>
        ) : (
          <div className="text-slate-400">Point at a bar for its figure.</div>
        )}
      </div>

      {/* Axis labels sit in a gutter on the left, clear of the bars. */}
      <div className="relative ml-14 h-44">
        {[1, 0.5].map((fraction) => (
          <div
            key={fraction}
            className="absolute inset-x-0 border-t border-slate-100"
            style={{ top: `${(1 - fraction) * 100}%` }}
          >
            <span className="absolute -top-2 right-full pr-2 text-[10px] leading-4 whitespace-nowrap text-slate-400">
              {format(top * fraction)}
            </span>
          </div>
        ))}
        <div className="absolute inset-0 flex items-end gap-0.5 border-b border-slate-300">
          {columns.map((column) => (
            <button
              key={column.key}
              type="button"
              aria-label={`${column.title}: ${format(column.value)}${column.detail ? `, ${column.detail}` : ''}`}
              className="group flex h-full min-w-0 flex-1 items-end justify-center focus:outline-none"
              onPointerEnter={() => setActive(column.key)}
              onPointerLeave={() => setActive(null)}
              onFocus={() => setActive(column.key)}
              onBlur={() => setActive(null)}
            >
              <span
                className={`block w-full max-w-10 rounded-t ${
                  active === column.key ? 'bg-emerald-800' : 'bg-emerald-600'
                } group-focus-visible:ring-2 group-focus-visible:ring-emerald-900`}
                style={{
                  height: column.value > 0 ? `max(${(column.value / top) * 100}%, 2px)` : 0,
                }}
              />
            </button>
          ))}
        </div>
      </div>
      <div className="mt-1 ml-14 flex gap-0.5" aria-hidden="true">
        {columns.map((column) => (
          <span key={column.key} className="min-w-0 flex-1 text-center text-[10px] text-slate-500">
            {/* Phones: twelve columns leave room for one letter each. */}
            <span className="sm:hidden">{column.label.slice(0, 1)}</span>
            <span className="hidden sm:inline">{column.label}</span>
          </span>
        ))}
      </div>
    </div>
  )
}
