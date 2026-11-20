import { useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, SelectField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import {
  type AppNotification,
  describeTest,
  type DeviceState,
  NOTIFICATION_PAGE_SIZE,
  useMarkAllRead,
  useMarkRead,
  useNotifications,
  usePushDevice,
  usePushDevices,
  useRemoveDevice,
  useSendTest,
} from '@/features/notifications/api'
import { timeAgo } from '@/features/notifications/time'
import { useUsers } from '@/features/users/api'
import { errorMessage } from '@/lib/api/client'

const CARD = 'rounded-xl border border-neutral-200 bg-white p-5'

/** What each state means for the person looking at it, and what to do. */
const STATE_TEXT: Record<DeviceState, { label: string; style: string; help: string }> = {
  loading: { label: 'Checking…', style: 'bg-neutral-100 text-neutral-700', help: '' },
  on: {
    label: 'On',
    style: 'bg-success-50 text-success-700',
    help: 'This device is told about new notifications, even when the app is closed.',
  },
  off: {
    label: 'Off',
    style: 'bg-neutral-100 text-neutral-700',
    help: 'Notifications still appear in the app. Turn them on to be told on this device as well.',
  },
  blocked: {
    label: 'Blocked in the browser',
    style: 'bg-danger-50 text-danger-700',
    help: 'Notifications are blocked for this site. Tap the padlock (or the icon left of the address) in the address bar, open Site settings or Permissions, set Notifications to Allow, then reload this page. On a phone with the app installed: the phone’s Settings > Apps > PIMS Inventory > Notifications.',
  },
  untrusted: {
    label: 'Certificate not trusted',
    style: 'bg-warning-50 text-warning-800',
    help: 'This device does not trust the server’s certificate yet, so the browser will not allow notifications - even though the pages open. Install the certificate once, then come back here.',
  },
  'server-off': {
    label: 'Not available',
    style: 'bg-neutral-100 text-neutral-700',
    help: 'Push notifications are not switched on for this server. Notifications still appear in the app.',
  },
  'ios-needs-install': {
    label: 'Add to Home Screen first',
    style: 'bg-warning-50 text-warning-800',
    help: 'An iPhone or iPad only allows notifications from apps on the Home Screen. In Safari tap Share (the square with an arrow), then Add to Home Screen. Open PIMS Inventory from the Home Screen, sign in, and come back to this page.',
  },
  insecure: {
    label: 'Needs HTTPS',
    style: 'bg-warning-50 text-warning-800',
    help: 'Notifications only work when the address starts with https://. Ask your administrator for the right address.',
  },
  unsupported: {
    label: 'Not supported',
    style: 'bg-neutral-100 text-neutral-700',
    help: 'This browser cannot receive notifications. Use a current Chrome, Edge, Firefox or Safari. Notifications still appear in the app.',
  },
}

function when(iso: string | null): string {
  return iso ? timeAgo(iso) : 'never'
}

function ThisDevice() {
  const { user } = useAuth()
  const device = usePushDevice(user?.id)
  const test = useSendTest()
  const text = STATE_TEXT[device.state]

  return (
    <section className={CARD} aria-labelledby="this-device">
      <div className="flex flex-wrap items-center gap-3">
        <h2 id="this-device" className="text-base font-semibold text-neutral-900">
          This device
        </h2>
        <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${text.style}`}>
          {text.label}
        </span>
      </div>
      {text.help && <p className="mt-2 max-w-2xl text-sm text-neutral-600">{text.help}</p>}
      {device.state === 'untrusted' && (
        <p className="mt-2 text-sm">
          <Link to="/setup" className="font-medium text-primary-600 hover:underline">
            Open the set-up page for this device
          </Link>
        </p>
      )}

      <div className="mt-4 flex flex-wrap gap-2">
        {device.state === 'off' && (
          <Button disabled={device.busy} onClick={() => void device.enable()}>
            {device.busy ? 'Turning on…' : 'Turn on notifications'}
          </Button>
        )}
        {device.state === 'on' && (
          <Button variant="secondary" disabled={device.busy} onClick={() => void device.disable()}>
            {device.busy ? 'Turning off…' : 'Turn off on this device'}
          </Button>
        )}
        <Button
          variant="secondary"
          disabled={test.isPending}
          onClick={() => test.mutate(null)}
        >
          {test.isPending ? 'Sending…' : 'Send me a test notification'}
        </Button>
      </div>
      <div className="mt-3 space-y-2">
        <ErrorNote>{device.error}</ErrorNote>
        <ErrorNote>{test.isError ? errorMessage(test.error) : null}</ErrorNote>
        {test.data && (
          <p role="status" className="rounded-lg bg-success-50 px-3 py-2 text-sm text-success-800">
            {describeTest(test.data, true)}
          </p>
        )}
      </div>
    </section>
  )
}

function Devices() {
  const { user } = useAuth()
  const devices = usePushDevices()
  const remove = useRemoveDevice()
  const { endpoint } = usePushDevice(user?.id)

  return (
    <section className={CARD} aria-labelledby="my-devices">
      <h2 id="my-devices" className="text-base font-semibold text-neutral-900">
        Your devices
      </h2>
      <p className="mt-1 text-sm text-neutral-600">
        Every phone and computer where you turned notifications on. Signing out of a device also
        stops them there.
      </p>
      {devices.isPending && <p className="mt-3 text-sm text-neutral-500">Loading…</p>}
      {devices.isError && (
        <p className="mt-3 text-sm text-danger-700">Your devices could not be loaded.</p>
      )}
      {devices.data?.length === 0 && (
        <p className="mt-3 text-sm text-neutral-600">No device has notifications turned on.</p>
      )}
      <ul className="mt-3 divide-y divide-neutral-100">
        {devices.data?.map((device) => (
          <li key={device.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2 text-sm font-medium text-neutral-900">
                {device.device_label ?? 'Unnamed device'}
                {device.endpoint === endpoint && (
                  <span className="rounded-full bg-secondary-50 px-2 py-0.5 text-xs font-medium text-secondary-700">
                    This device
                  </span>
                )}
              </div>
              <div className="text-xs text-neutral-500">
                Added {when(device.created_at)} · last delivered {when(device.last_success_at)}
                {device.last_failure_at &&
                  (!device.last_success_at || device.last_failure_at > device.last_success_at) &&
                  ` · could not be reached ${when(device.last_failure_at)}`}
              </div>
            </div>
            <Button
              variant="secondary"
              className="px-3 py-1.5"
              disabled={remove.isPending}
              onClick={() => remove.mutate(device.id)}
            >
              Remove
            </Button>
          </li>
        ))}
      </ul>
      <ErrorNote>{remove.isError ? errorMessage(remove.error) : null}</ErrorNote>
    </section>
  )
}

/** Administrators: check that a particular person's devices are reached. */
function TestAUser() {
  const { user } = useAuth()
  const users = useUsers('')
  const test = useSendTest()
  const [userId, setUserId] = useState('')
  const sentTo = users.data?.items.find((u) => u.id === test.variables)

  return (
    <section className={CARD} aria-labelledby="test-user">
      <h2 id="test-user" className="text-base font-semibold text-neutral-900">
        Test a user’s notifications
      </h2>
      <p className="mt-1 max-w-2xl text-sm text-neutral-600">
        Sends a test notification to one person: it appears in their app and on every device where
        they turned notifications on. The message is fixed: it says an administrator is checking.
      </p>
      <div className="mt-3 flex max-w-xl flex-wrap items-end gap-3">
        <div className="min-w-56 flex-1">
          <SelectField label="User" value={userId} onChange={(e) => setUserId(e.target.value)}>
            <option value="">Choose a user…</option>
            {users.data?.items
              .filter((u) => u.is_active && u.id !== user?.id)
              .map((u) => (
                <option key={u.id} value={u.id}>
                  {u.full_name} ({u.username})
                </option>
              ))}
          </SelectField>
        </div>
        <Button disabled={!userId || test.isPending} onClick={() => test.mutate(Number(userId))}>
          {test.isPending ? 'Sending…' : 'Send test'}
        </Button>
      </div>
      <div className="mt-3 space-y-2">
        <ErrorNote>{test.isError ? errorMessage(test.error) : null}</ErrorNote>
        {test.data && (
          <p role="status" className="rounded-lg bg-success-50 px-3 py-2 text-sm text-success-800">
            {sentTo ? `${sentTo.full_name}: ` : ''}
            {describeTest(test.data, false)}
          </p>
        )}
      </div>
    </section>
  )
}

function Inbox() {
  const navigate = useNavigate()
  const [page, setPage] = useState(0)
  const notifications = useNotifications(page)
  const markRead = useMarkRead()
  const markAllRead = useMarkAllRead()
  const total = notifications.data?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / NOTIFICATION_PAGE_SIZE))
  const anyUnread = notifications.data?.items.some((n) => !n.read_at) ?? false

  function open(notification: AppNotification) {
    if (!notification.read_at) markRead.mutate(notification.id)
    if (notification.url !== '/notifications') void navigate(notification.url)
  }

  return (
    <section className={CARD} aria-labelledby="inbox">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="inbox" className="text-base font-semibold text-neutral-900">
          Your notifications
        </h2>
        {anyUnread && (
          <button
            type="button"
            className="text-sm font-medium text-primary-600 hover:underline disabled:text-neutral-400"
            disabled={markAllRead.isPending}
            onClick={() => markAllRead.mutate(undefined)}
          >
            Mark all as read
          </button>
        )}
      </div>
      {notifications.isPending && <p className="mt-3 text-sm text-neutral-500">Loading…</p>}
      {notifications.isError && (
        <p className="mt-3 text-sm text-danger-700">Notifications could not be loaded.</p>
      )}
      {notifications.data?.items.length === 0 && (
        <p className="mt-3 text-sm text-neutral-600">You have no notifications yet.</p>
      )}
      <ul className="mt-3 divide-y divide-neutral-100">
        {notifications.data?.items.map((notification) => (
          <li key={notification.id}>
            <button
              type="button"
              onClick={() => open(notification)}
              className="-mx-2 block w-[calc(100%+1rem)] rounded-lg px-2 py-3 text-left hover:bg-neutral-50"
            >
              <span className="flex items-baseline justify-between gap-3">
                <span className="flex min-w-0 items-center gap-2 text-sm text-neutral-900">
                  {!notification.read_at && (
                    <span className="size-2 shrink-0 rounded-full bg-info-600" aria-label="Unread" />
                  )}
                  <span className={notification.read_at ? '' : 'font-semibold'}>
                    {notification.title}
                  </span>
                </span>
                <span className="shrink-0 text-xs text-neutral-500">
                  {timeAgo(notification.created_at)}
                </span>
              </span>
              <span className="mt-0.5 block text-sm text-neutral-600">{notification.body}</span>
            </button>
          </li>
        ))}
      </ul>
      {pages > 1 && (
        <div className="mt-3 flex items-center justify-between text-sm text-neutral-600">
          <Button variant="secondary" className="px-3 py-1.5" disabled={page === 0} onClick={() => setPage(page - 1)}>
            Newer
          </Button>
          <span>
            Page {page + 1} of {pages}
          </span>
          <Button
            variant="secondary"
            className="px-3 py-1.5"
            disabled={page + 1 >= pages}
            onClick={() => setPage(page + 1)}
          >
            Older
          </Button>
        </div>
      )}
    </section>
  )
}

export function NotificationsPage() {
  const { can } = useAuth()
  return (
    <>
      <PageHeader
        title="Notifications"
        description="Everything the system has told you, and where you are told about it."
      />
      <div className="space-y-5">
        <ThisDevice />
        <Devices />
        {can('notifications:test') && can('users:manage') && <TestAUser />}
        <Inbox />
      </div>
    </>
  )
}
