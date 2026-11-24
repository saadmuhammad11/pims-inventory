import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { BellIcon, CloseIcon } from '@/components/icons'
import { Button } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import {
  promptSnooze,
  syncDevice,
  usePushConfig,
  usePushDevice,
} from '@/features/notifications/api'
import { appPath } from '@/lib/appPath'
import { useTr } from '@/lib/i18n/tr'
import { deviceMemory, permission } from '@/lib/push/device'

const IOS_HINT_SEEN = 'iosHint'

/** "Tap **Share**" -> the marked words in bold, so a sentence is translated whole. */
function bold(text: string): ReactNode[] {
  return text
    .split('**')
    .map((part, index) => (index % 2 ? <strong key={index}>{part}</strong> : part))
}

/**
 * Lives in the app shell, so it only ever appears after sign-in. It
 *  - quietly re-registers a device that already has permission;
 *  - listens to the service worker (a tapped notification opens its page; a
 *    push that arrives refreshes the bell);
 *  - and, once the user has landed, offers to switch notifications on. The
 *    browser's own permission prompt appears only after they tap "Turn on" -
 *    never by itself.
 * On an iPhone in a browser tab it explains "Add to Home Screen" instead, once.
 */
export function NotificationPrompt() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const config = usePushConfig(user !== null).data
  const device = usePushDevice(user?.id)
  const [dismissed, setDismissed] = useState(false)
  const synced = useRef<number | null>(null)
  const { tr } = useTr()

  // A device that was given permission before belongs to whoever signs in on it.
  useEffect(() => {
    if (!user || !config || synced.current === user.id) return
    synced.current = user.id
    void syncDevice(user.id, config)
      .then(() => queryClient.invalidateQueries({ queryKey: ['notifications'] }))
      .catch(() => undefined)
  }, [user, config, queryClient])

  useEffect(() => {
    if (typeof navigator === 'undefined' || !('serviceWorker' in navigator)) return
    const onMessage = (event: MessageEvent) => {
      const message = event.data as { type?: string; url?: string } | null
      if (message?.type === 'pims:open') {
        // Checked here as well as in the worker: only ever a page of this app.
        const path = appPath(message.url)
        if (path) void navigate(path)
      }
      if (message?.type === 'pims:notification' || message?.type === 'pims:open') {
        void queryClient.invalidateQueries({ queryKey: ['notifications'] })
        void queryClient.invalidateQueries({ queryKey: ['alerts'] })
      }
    }
    navigator.serviceWorker.addEventListener('message', onMessage)
    return () => navigator.serviceWorker.removeEventListener('message', onMessage)
  }, [navigate, queryClient])

  if (!user || dismissed || !config?.enabled) return null

  if (device.state === 'ios-needs-install') {
    if (deviceMemory.get(IOS_HINT_SEEN)) return null
    const seen = () => {
      deviceMemory.set(IOS_HINT_SEEN, '1') // shown once per device
      setDismissed(true)
    }
    return (
      <Card title={tr('Get notifications on this iPhone')} onClose={seen}>
        <p>
          {tr(
            'An iPhone only allows notifications from apps on the Home Screen. To receive them, add PIMS Inventory there:',
          )}
        </p>
        <ol className="mt-2 list-decimal space-y-1 ps-5">
          <li>
            {bold(
              tr(
                'Open this page in **Safari** and tap the **Share** button (the square with an arrow pointing up).',
              ),
            )}
          </li>
          <li>
            {bold(tr('Scroll down and tap **Add to Home Screen**, then **Add**.'))}
          </li>
          <li>
            {bold(
              tr(
                'Open **PIMS Inventory** from the Home Screen, sign in, and tap **Turn on notifications** when it offers.',
              ),
            )}
          </li>
        </ol>
        <div className="mt-3">
          <Button variant="secondary" onClick={seen}>
            {tr('Got it')}
          </Button>
        </div>
      </Card>
    )
  }

  // Only when the browser has not been asked yet. Already allowed: the sync
  // above switches it on, unless the user switched it off here on purpose.
  if (device.state !== 'off' || permission() !== 'default') return null
  if (promptSnooze.active(user.id)) return null

  const later = () => {
    promptSnooze.start(user.id)
    setDismissed(true)
  }
  return (
    <Card title={tr('Turn on notifications on this device?')} onClose={later}>
      <p>
        {tr(
          'PIMS Inventory can tell you when something needs your attention - even when the app is closed. Your browser will ask you to allow it. You can switch it off again at any time under',
        )}{' '}
        <Link to="/notifications" className="font-medium text-primary-600 hover:underline">
          {tr('Notifications')}
        </Link>
        {tr('.')}
      </p>
      {device.error && <p className="mt-2 text-danger-700">{device.error}</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        <Button disabled={device.busy} onClick={() => void device.enable()}>
          {device.busy ? tr('Turning on…') : tr('Turn on notifications')}
        </Button>
        <Button variant="secondary" onClick={later}>
          {tr('Not now')}
        </Button>
      </div>
    </Card>
  )
}

function Card({
  title,
  onClose,
  children,
}: {
  title: string
  onClose: () => void
  children: ReactNode
}) {
  const { tr } = useTr()
  return (
    <section
      aria-label={title}
      className="mb-5 flex gap-3 rounded-xl border border-info-200 bg-info-50 p-4 text-sm text-neutral-700"
    >
      <span className="mt-0.5 hidden shrink-0 text-info-700 sm:block">
        <BellIcon />
      </span>
      <div className="min-w-0 flex-1">
        <h2 className="mb-1 text-sm font-semibold text-neutral-900">{title}</h2>
        {children}
      </div>
      <button
        type="button"
        onClick={onClose}
        aria-label={tr('Dismiss')}
        className="-me-1 -mt-1 self-start rounded-md p-1.5 text-neutral-500 hover:bg-info-100"
      >
        <CloseIcon />
      </button>
    </section>
  )
}
