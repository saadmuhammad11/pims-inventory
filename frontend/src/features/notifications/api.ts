import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useState } from 'react'
import { type Tr, trNow } from '@/lib/i18n/tr'

import type { Page } from '@/features/items/types'
import { ApiError, api, errorMessage } from '@/lib/api/client'
import {
  currentSubscription,
  deviceLabel,
  deviceMemory,
  permission,
  type PushSupport,
  pushSupport,
  subscribeBrowser,
  UntrustedCertificateError,
  unsubscribeBrowser,
} from '@/lib/push/device'

// Mirrors the OpenAPI schemas NotificationRead, NotificationSummary, PushConfig,
// PushSubscriptionRead, TestNotificationResult.

export interface AppNotification {
  id: number
  kind: 'test' | 'alerts'
  title: string
  body: string
  /** A path inside the app to open, e.g. "/alerts". */
  url: string
  read_at: string | null
  created_at: string
}

export interface PushConfig {
  enabled: boolean
  vapid_public_key: string | null
}

export interface PushDevice {
  id: number
  channel: 'webpush'
  endpoint: string
  device_label: string | null
  created_at: string
  last_success_at: string | null
  last_failure_at: string | null
}

export interface TestResult {
  notification: AppNotification
  push_enabled: boolean
  devices: number
  delivered: number
  failed: number
  removed: number
}

const KEY = ['notifications'] as const
const DEVICES_KEY = [...KEY, 'devices'] as const
export const NOTIFICATION_PAGE_SIZE = 20

export function useNotifications(page = 0, limit = NOTIFICATION_PAGE_SIZE, enabled = true) {
  return useQuery({
    queryKey: [...KEY, 'list', page, limit],
    queryFn: () =>
      api.get<Page<AppNotification>>(`/notifications?limit=${limit}&offset=${page * limit}`),
    enabled,
    placeholderData: (previous) => previous,
  })
}

/** Unread count for the bell. Re-checked every minute, and at once when a push arrives. */
export function useNotificationSummary(enabled = true) {
  return useQuery({
    queryKey: [...KEY, 'summary'],
    queryFn: () => api.get<{ unread: number }>('/notifications/summary'),
    enabled,
    refetchInterval: 60_000,
  })
}

function useInboxMutation<TInput, TResult>(mutationFn: (input: TInput) => Promise<TResult>) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: KEY }),
  })
}

export const useMarkRead = () =>
  useInboxMutation((id: number) => api.post<AppNotification>(`/notifications/${id}/read`))

export const useMarkAllRead = () =>
  useInboxMutation(() => api.post<{ unread: number }>('/notifications/read-all'))

/** Without a user id: to myself. With one: needs `notifications:test`. */
export const useSendTest = () =>
  useInboxMutation((userId: number | null) =>
    api.post<TestResult>('/notifications/test', { user_id: userId }),
  )

export function usePushConfig(enabled = true) {
  return useQuery({
    queryKey: [...KEY, 'push-config'],
    queryFn: () => api.get<PushConfig>('/push/config'),
    enabled,
    staleTime: 10 * 60_000,
  })
}

export function usePushDevices(enabled = true) {
  return useQuery({
    queryKey: DEVICES_KEY,
    queryFn: () => api.get<PushDevice[]>('/push/subscriptions'),
    enabled,
  })
}

export const useRemoveDevice = () =>
  useInboxMutation((id: number) => api.delete<void>(`/push/subscriptions/${id}`))

// Callers that hand in no `tr` get the language in force.
const EN: Tr = trNow

/** What the push result of a test means, in a sentence. */
export function describeTest(result: TestResult, self: boolean, tr: Tr = EN): string {
  if (!result.push_enabled) {
    return self
      ? tr('Saved to your notifications in the app. Push is switched off on this server.')
      : tr('Saved to their notifications in the app. Push is switched off on this server.')
  }
  if (result.devices === 0 && result.removed === 0) {
    return self
      ? tr(
          'Saved to your notifications in the app. No device has push switched on, so nothing was pushed.',
        )
      : tr(
          'Saved to their notifications in the app. No device has push switched on, so nothing was pushed.',
        )
  }
  const parts = [
    tr('Pushed to {delivered} of {devices} device(s)', {
      delivered: result.delivered,
      devices: result.devices,
    }),
  ]
  if (result.failed > 0) {
    parts.push(tr('{count} could not be reached just now', { count: result.failed }))
  }
  if (result.removed > 0) {
    parts.push(tr('{count} had expired and was removed', { count: result.removed }))
  }
  const also = self
    ? tr('It is also in your notifications in the app.')
    : tr('It is also in their notifications in the app.')
  return `${parts.join('; ')}. ${also}`
}

// --- this device --------------------------------------------------------------------------
//
// Remembered per user on this device (localStorage, via deviceMemory):
//   off.<user>    "1": the user switched push off here - do not switch it back on for them
//   later.<user>  when they answered "Not now" to the prompt
//   id.<user>     the server's id for this device's subscription, to remove it at sign-out
//   owner         the user this browser's subscription was last registered for (the
//                 server gives a device to whoever registered it last)

const SNOOZE_MS = 7 * 24 * 3600_000

/** Sends this browser's subscription to the server (safe to repeat). */
async function registerDevice(userId: number, subscription: PushSubscription): Promise<void> {
  const device = await api.post<PushDevice>('/push/subscriptions', {
    ...subscription.toJSON(),
    device_label: deviceLabel(),
  })
  deviceMemory.set(`id.${userId}`, String(device.id))
  deviceMemory.set('owner', String(userId))
}

/**
 * After sign-in: if this device was already given permission (and the user did
 * not switch push off here), make sure the server knows it belongs to them
 * now. Never prompts. Quietly does nothing when anything is missing.
 */
export async function syncDevice(userId: number, config: PushConfig): Promise<void> {
  if (!config.enabled || !config.vapid_public_key) return
  if (pushSupport() !== 'supported' || permission() !== 'granted') return
  if (deviceMemory.get(`off.${userId}`)) return
  await registerDevice(userId, await subscribeBrowser(config.vapid_public_key))
}

/**
 * At sign-out, while the token still works: the server forgets this device, so
 * the next person to use it does not get this user's notifications. The
 * browser keeps its permission; signing in again switches push back on.
 */
export async function releaseDevice(userId: number): Promise<void> {
  const id = deviceMemory.get(`id.${userId}`)
  if (!id) return
  deviceMemory.remove(`id.${userId}`)
  await api.delete<void>(`/push/subscriptions/${id}`).catch(() => undefined)
}

/**
 * When a session ends by itself (idle too long, signed out elsewhere) the token
 * no longer works, so the server cannot be asked to forget the device. Instead
 * this browser's subscription is cancelled - if it is this user's: the push
 * service then refuses it, and the server deletes it at its next push. The
 * next person to sign in here gets a new one (`syncDevice`).
 */
export async function abandonDevice(userId: number): Promise<void> {
  const id = deviceMemory.get(`id.${userId}`)
  deviceMemory.remove(`id.${userId}`)
  if (!id || deviceMemory.get('owner') !== String(userId)) return
  deviceMemory.remove('owner')
  await unsubscribeBrowser().catch(() => undefined)
}

export type DeviceState =
  /** Checking. */
  | 'loading'
  /** Push is on for this user on this device. */
  | 'on'
  /** Can be switched on (the browser will ask, or has already said yes). */
  | 'off'
  /** The user (or a policy) blocked notifications for this site in the browser. */
  | 'blocked'
  /** The certificate is not trusted here, so the browser refuses the service worker. */
  | 'untrusted'
  /** The server has no push keys. */
  | 'server-off'
  | Exclude<PushSupport, 'supported'>

/** Everything the UI needs to show and change push on this device for one user. */
export function usePushDevice(userId: number | undefined) {
  const queryClient = useQueryClient()
  const config = usePushConfig(userId !== undefined).data
  const devices = usePushDevices(userId !== undefined).data
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const support = pushSupport()

  // What the browser itself says. A query, not local state, so every part of
  // the screen (prompt, settings page) sees a change made by any other part.
  const local = useQuery({
    queryKey: [...KEY, 'this-device'],
    queryFn: async () => {
      if (support !== 'supported') return { endpoint: null, untrusted: false }
      try {
        return { endpoint: (await currentSubscription())?.endpoint ?? null, untrusted: false }
      } catch (e) {
        return { endpoint: null, untrusted: e instanceof UntrustedCertificateError }
      }
    },
    staleTime: Infinity,
    retry: false,
  }).data
  const endpoint = local?.endpoint ?? null

  let state: DeviceState
  if (support !== 'supported') state = support
  else if (local?.untrusted) state = 'untrusted'
  else if (!config || !devices || !local) state = 'loading'
  else if (!config.enabled) state = 'server-off'
  else if (permission() === 'denied') state = 'blocked'
  else if (endpoint && devices.some((device) => device.endpoint === endpoint)) state = 'on'
  else state = 'off'

  const run = useCallback(
    async (action: () => Promise<void>) => {
      setBusy(true)
      setError(null)
      try {
        await action()
      } catch (e) {
        // A refusal in the browser's own prompt needs no error: the state says "blocked".
        if (!(e instanceof UntrustedCertificateError) && permission() !== 'denied') {
          // Only an API failure has a server message; anything else here is the
          // browser refusing or failing to set up notifications.
          setError(
            e instanceof ApiError
              ? errorMessage(e)
              : trNow('Notifications could not be switched on on this device. Try again.'),
          )
        }
      } finally {
        await queryClient.invalidateQueries({ queryKey: KEY })
        setBusy(false)
      }
    },
    [queryClient],
  )

  /** Call from a button the user tapped: the browser may show its prompt. */
  const enable = useCallback(
    () =>
      run(async () => {
        if (userId === undefined || !config?.vapid_public_key) return
        const subscription = await subscribeBrowser(config.vapid_public_key)
        await registerDevice(userId, subscription)
        deviceMemory.remove(`off.${userId}`)
      }),
    [config, run, userId],
  )

  const disable = useCallback(
    () =>
      run(async () => {
        if (userId === undefined) return
        deviceMemory.set(`off.${userId}`, '1')
        const mine = devices?.find((device) => device.endpoint === endpoint)
        if (mine) await api.delete<void>(`/push/subscriptions/${mine.id}`)
        deviceMemory.remove(`id.${userId}`)
      }),
    [devices, endpoint, run, userId],
  )

  return { state, endpoint, busy, error, enable, disable }
}

/** "Not now" on the prompt: ask again in a week. */
export const promptSnooze = {
  active: (userId: number) => {
    const since = Number(deviceMemory.get(`later.${userId}`) ?? 0)
    return Date.now() - since < SNOOZE_MS
  },
  start: (userId: number) => deviceMemory.set(`later.${userId}`, String(Date.now())),
}
