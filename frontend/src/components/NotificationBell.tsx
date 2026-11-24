import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { BellIcon } from '@/components/icons'
import { AlertSubject, DueBadge } from '@/features/alerts/AlertRow'
import { useAcknowledgeAlert, useAlerts, useAlertSummary } from '@/features/alerts/api'
import { useAuth } from '@/features/auth/useAuth'
import {
  type AppNotification,
  useMarkAllRead,
  useMarkRead,
  useNotifications,
  useNotificationSummary,
} from '@/features/notifications/api'
import { timeAgo } from '@/features/notifications/time'
import { appPath } from '@/lib/appPath'
import { useTr } from '@/lib/i18n/tr'

const PANEL_SIZE = 6

/** Bell in the top bar, for everyone: the user's own notifications, and - for
 *  those who manage alerts - the most urgent alerts. The badge counts what is
 *  new: unread notifications plus alerts nobody has acknowledged. */
export function NotificationBell() {
  const { can } = useAuth()
  const navigate = useNavigate()
  const { tr, language, dir, locale } = useTr()
  const managesAlerts = can('alerts:manage')
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  const unread = useNotificationSummary().data?.unread ?? 0
  const notifications = useNotifications(0, PANEL_SIZE, open)
  const markRead = useMarkRead()
  const markAllRead = useMarkAllRead()

  const alertSummary = useAlertSummary(managesAlerts).data
  const alerts = useAlerts({ show: 'active' }, 0, PANEL_SIZE, managesAlerts && open)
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

  const unseenAlerts = alertSummary?.open ?? 0
  const activeAlerts = unseenAlerts + (alertSummary?.acknowledged ?? 0)
  const badge = unread + unseenAlerts
  const close = () => setOpen(false)

  function openNotification(notification: AppNotification) {
    if (!notification.read_at) markRead.mutate(notification.id)
    close()
    void navigate(appPath(notification.url) ?? '/notifications')
  }

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={
          badge > 0 ? tr('Notifications, {count} new', { count: badge }) : tr('Notifications')
        }
        className="relative rounded-lg p-2 text-neutral-600 hover:bg-neutral-100"
      >
        <BellIcon />
        {badge > 0 && (
          <span className="absolute -end-0.5 -top-0.5 min-w-5 rounded-full bg-danger-600 px-1 text-center text-xs leading-5 font-semibold text-white">
            {badge > 99 ? '99+' : badge}
          </span>
        )}
      </button>

      {open && (
        <div
          role="dialog"
          aria-label={tr('Notifications')}
          lang={language}
          dir={dir}
          className="fixed inset-x-2 top-16 z-30 mt-1 max-h-[75vh] overflow-y-auto rounded-xl border border-neutral-200 bg-white shadow-lg sm:absolute sm:inset-x-auto sm:top-auto sm:end-0 sm:w-96"
        >
          <div className="flex items-baseline justify-between border-b border-neutral-100 px-4 py-3">
            <h2 className="text-sm font-semibold text-neutral-900">{tr('Notifications')}</h2>
            {unread > 0 ? (
              <button
                type="button"
                className="text-xs font-medium text-primary-600 hover:underline disabled:text-neutral-400"
                disabled={markAllRead.isPending}
                onClick={() => markAllRead.mutate(undefined)}
              >
                {tr('Mark all as read')}
              </button>
            ) : (
              <span className="text-xs text-neutral-500">{tr('Nothing new')}</span>
            )}
          </div>

          {notifications.isPending && <p className="px-4 py-3 text-sm text-neutral-500">{tr('Loading…')}</p>}
          {notifications.isError && (
            <p className="px-4 py-3 text-sm text-danger-700">
              {tr('Notifications could not be loaded.')}
            </p>
          )}
          {notifications.data?.items.length === 0 && (
            <p className="px-4 py-5 text-center text-sm text-neutral-600">
              {tr('You have no notifications yet.')}
            </p>
          )}
          <ul className="divide-y divide-neutral-100">
            {notifications.data?.items.map((notification) => (
              <li key={notification.id}>
                <button
                  type="button"
                  onClick={() => openNotification(notification)}
                  className={`block w-full px-4 py-3 text-start hover:bg-neutral-50 ${notification.read_at ? '' : 'bg-info-50/60'}`}
                >
                  <span className="flex items-baseline justify-between gap-3">
                    <span
                      className={`text-sm text-neutral-900 ${notification.read_at ? '' : 'font-semibold'}`}
                    >
                      {notification.title}
                    </span>
                    <span className="shrink-0 text-xs text-neutral-500">
                      {timeAgo(notification.created_at, new Date(), tr, locale)}
                    </span>
                  </span>
                  <span className="mt-0.5 block text-sm text-neutral-600">{notification.body}</span>
                </button>
              </li>
            ))}
          </ul>
          <Link
            to="/notifications"
            onClick={close}
            className="block border-t border-neutral-100 px-4 py-2.5 text-center text-sm font-medium text-primary-600 hover:bg-neutral-50"
          >
            {tr('All notifications and settings')}
          </Link>

          {managesAlerts && (
            <>
              <div className="flex items-baseline justify-between border-y border-neutral-100 bg-neutral-50 px-4 py-3">
                <h2 className="text-sm font-semibold text-neutral-900">{tr('Alerts')}</h2>
                <span className="text-xs text-neutral-500">
                  {activeAlerts === 0
                    ? tr('All clear')
                    : tr('{unseen} new · {overdue} overdue · {total} in all', {
                        unseen: unseenAlerts,
                        overdue: alertSummary?.overdue ?? 0,
                        total: activeAlerts,
                      })}
                </span>
              </div>
              {alerts.isPending && <p className="px-4 py-3 text-sm text-neutral-500">{tr('Loading…')}</p>}
              {alerts.isError && (
                <p className="px-4 py-3 text-sm text-danger-700">{tr('Alerts could not be loaded.')}</p>
              )}
              {alerts.data?.items.length === 0 && (
                <p className="px-4 py-5 text-center text-sm text-neutral-600">
                  {tr('Nothing is coming due. New alerts appear here after the daily check.')}
                </p>
              )}
              <ul className="divide-y divide-neutral-100">
                {alerts.data?.items.map((alert) => (
                  <li
                    key={alert.id}
                    className={`px-4 py-3 ${alert.status === 'open' ? 'bg-warning-50/40' : ''}`}
                  >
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
                        {tr('Acknowledge')}
                      </button>
                    ) : (
                      <div className="mt-1.5 text-xs text-neutral-500">
                        {alert.acknowledged_by
                          ? tr('Acknowledged by {name}', { name: alert.acknowledged_by.full_name })
                          : tr('Acknowledged')}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
              <Link
                to="/alerts"
                onClick={close}
                className="block border-t border-neutral-100 px-4 py-2.5 text-center text-sm font-medium text-primary-600 hover:bg-neutral-50"
              >
                {activeAlerts > PANEL_SIZE
                  ? tr('See all {count} alerts', { count: activeAlerts })
                  : tr('Open the alerts page')}
              </Link>
            </>
          )}
        </div>
      )}
    </div>
  )
}
