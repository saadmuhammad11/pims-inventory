import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'

import { BellIcon } from '@/components/icons'
import { AlertSubject, DueBadge } from '@/features/alerts/AlertRow'
import { useAcknowledgeAlert, useAlerts, useAlertSummary } from '@/features/alerts/api'
import { useAuth } from '@/features/auth/useAuth'

const PANEL_SIZE = 6

/** Bell in the top bar: a count of alerts nobody has acknowledged, and a panel
 *  with the most urgent ones. */
export function AlertBell() {
  const { can } = useAuth()
  const allowed = can('alerts:manage')
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  const summary = useAlertSummary(allowed).data
  const alerts = useAlerts({ show: 'active' }, 0, PANEL_SIZE, allowed && open)
  const acknowledge = useAcknowledgeAlert()

  useEffect(() => {
    if (!open) return
    const onPointerDown = (event: PointerEvent) => {
      if (!ref.current?.contains(event.target as Node)) setOpen(false)
    }
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && setOpen(false)
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onPointerDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  if (!allowed) return null
  const unseen = summary?.open ?? 0
  const active = unseen + (summary?.acknowledged ?? 0)
  const close = () => setOpen(false)

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={unseen > 0 ? `Alerts, ${unseen} new` : 'Alerts'}
        className="relative rounded-lg p-2 text-neutral-600 hover:bg-neutral-100"
      >
        <BellIcon />
        {unseen > 0 && (
          <span className="absolute -top-0.5 -right-0.5 min-w-5 rounded-full bg-danger-600 px-1 text-center text-xs leading-5 font-semibold text-white">
            {unseen > 99 ? '99+' : unseen}
          </span>
        )}
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Alerts"
          className="fixed inset-x-2 top-16 z-30 mt-1 max-h-[75vh] overflow-y-auto rounded-xl border border-neutral-200 bg-white shadow-lg sm:absolute sm:inset-x-auto sm:top-auto sm:right-0 sm:w-96"
        >
          <div className="flex items-baseline justify-between border-b border-neutral-100 px-4 py-3">
            <h2 className="text-sm font-semibold text-neutral-900">Alerts</h2>
            <span className="text-xs text-neutral-500">
              {active === 0
                ? 'All clear'
                : `${unseen} new · ${summary?.overdue ?? 0} overdue · ${active} in all`}
            </span>
          </div>

          {alerts.isPending && <p className="px-4 py-3 text-sm text-neutral-500">Loading…</p>}
          {alerts.isError && (
            <p className="px-4 py-3 text-sm text-danger-700">Alerts could not be loaded.</p>
          )}
          {alerts.data?.items.length === 0 && (
            <p className="px-4 py-6 text-center text-sm text-neutral-600">
              Nothing is coming due. New alerts appear here after the daily check.
            </p>
          )}
          <ul className="divide-y divide-neutral-100">
            {alerts.data?.items.map((alert) => (
              <li key={alert.id} className={`px-4 py-3 ${alert.status === 'open' ? 'bg-warning-50/40' : ''}`}>
                <div className="flex items-start justify-between gap-3">
                  <AlertSubject alert={alert} onNavigate={close} />
                  <DueBadge alert={alert} />
                </div>
                {alert.status === 'open' ? (
                  <button
                    type="button"
                    className="mt-1.5 text-xs font-medium text-primary-600 hover:underline disabled:text-neutral-400"
                    disabled={acknowledge.isPending}
                    onClick={() => acknowledge.mutate(alert.id)}
                  >
                    Acknowledge
                  </button>
                ) : (
                  <div className="mt-1.5 text-xs text-neutral-500">
                    Acknowledged{alert.acknowledged_by && ` by ${alert.acknowledged_by.full_name}`}
                  </div>
                )}
              </li>
            ))}
          </ul>

          <Link
            to="/alerts"
            onClick={close}
            className="block border-t border-neutral-100 px-4 py-3 text-center text-sm font-medium text-primary-600 hover:bg-neutral-50"
          >
            {active > PANEL_SIZE ? `See all ${active} alerts` : 'Open the alerts page'}
          </Link>
        </div>
      )}
    </div>
  )
}
