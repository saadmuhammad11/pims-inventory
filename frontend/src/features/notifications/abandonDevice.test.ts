// @vitest-environment jsdom
import { beforeEach, expect, test, vi } from 'vitest'

const unsubscribeBrowser = vi.fn(async () => undefined)
vi.mock('@/lib/push/device', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/push/device')>()),
  unsubscribeBrowser: () => unsubscribeBrowser(),
}))

const { abandonDevice } = await import('@/features/notifications/api')
const { deviceMemory } = await import('@/lib/push/device')

beforeEach(() => {
  localStorage.clear()
  unsubscribeBrowser.mockClear()
})

test("a session that ends by itself cancels this browser's push for its owner", async () => {
  deviceMemory.set('id.7', '41')
  deviceMemory.set('owner', '7')
  await abandonDevice(7)
  expect(unsubscribeBrowser).toHaveBeenCalledOnce()
  expect(deviceMemory.get('id.7')).toBeNull()
  expect(deviceMemory.get('owner')).toBeNull()
  // Every caller of useAuth runs it: the second time there is nothing left to do.
  await abandonDevice(7)
  expect(unsubscribeBrowser).toHaveBeenCalledOnce()
})

test('the subscription is left alone when it now belongs to someone else', async () => {
  // User 7 registered here once; user 9 (another tab) registered it since.
  deviceMemory.set('id.7', '41')
  deviceMemory.set('id.9', '41')
  deviceMemory.set('owner', '9')
  await abandonDevice(7)
  expect(unsubscribeBrowser).not.toHaveBeenCalled()
  expect(deviceMemory.get('id.7')).toBeNull()
  expect(deviceMemory.get('owner')).toBe('9')
})

test('a user who never switched push on here changes nothing', async () => {
  deviceMemory.set('owner', '9')
  await abandonDevice(7)
  expect(unsubscribeBrowser).not.toHaveBeenCalled()
  expect(deviceMemory.get('owner')).toBe('9')
})
