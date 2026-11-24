// @vitest-environment jsdom
// The staff side of area checks: the two-button page, the history list and
// the Urdu / English switch, against a fake API.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

import { setTokens } from '@/lib/auth/tokenStore'
import { LanguageToggle } from '@/components/LanguageToggle'
import { primeLanguage, resetLanguage, useLanguage } from '@/lib/i18n/language'
import { STAFF_TEXT } from '@/lib/i18n/staffText'
import { MyHistoryPage } from '@/pages/areaChecks/MyHistoryPage'
import { SubmitCheckPage } from '@/pages/areaChecks/SubmitCheckPage'

const photo = (id: number, purged = false) => ({
  id,
  width: 1920,
  height: 1080,
  faces_blurred: 0,
  created_at: '2026-11-22T04:00:00Z',
  purged_at: purged ? '2026-11-23T00:00:00Z' : null,
})
const HISTORY = {
  items: [
    {
      key: 's3',
      at: '2026-11-22T10:05:00Z',
      status: 'problem',
      submission_id: 3,
      photo: photo(13),
    },
    {
      key: 's2',
      at: '2026-11-22T04:02:00Z',
      status: 'ok',
      submission_id: 2,
      photo: photo(12),
    },
    {
      key: 'm7',
      at: '2026-11-21T19:00:00Z',
      status: 'missed',
      submission_id: null,
      photo: null,
    },
  ],
  total: 3,
  limit: 30,
  offset: 0,
}

const NOTHING_DUE = {
  due: null,
  status: null,
  default_location_id: null,
  max_photos: 1,
}
const DUE = {
  due: {
    id: 4,
    shift_name: 'Morning',
    opens_at: '2026-11-23T03:00:00Z',
    closes_at: '2026-11-23T05:00:00Z',
  },
  status: 'pending',
  default_location_id: null,
  max_photos: 1,
}
const STATUS: { current: object } = { current: NOTHING_DUE }

function fakeApi() {
  const paths: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string) => {
      const path = new URL(input, 'http://pims.test').pathname.replace('/api/v1', '')
      paths.push(path)
      if (path === '/area-checks/my/status') {
        return new Response(JSON.stringify(STATUS.current), {
          headers: { 'Content-Type': 'application/json' },
        })
      }
      if (path === '/area-checks/my/history') {
        return new Response(JSON.stringify(HISTORY), {
          headers: { 'Content-Type': 'application/json' },
        })
      }
      if (path.startsWith('/area-checks/photos/')) {
        return new Response(new Blob(['x'], { type: 'image/jpeg' }))
      }
      return new Response(JSON.stringify({ detail: `no fake for ${path}` }), {
        status: 404,
      })
    }),
  )
  return paths
}

const Switch = () => <LanguageToggle language={useLanguage()} label="Language" />

function renderAt(path: string, page: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>{page}</MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  STATUS.current = NOTHING_DUE
  localStorage.clear()
  resetLanguage()
  primeLanguage('ur') // what the shell does for staff
  setTokens('access-token', 'refresh-token')
  URL.createObjectURL = vi.fn(() => 'blob:photo')
  URL.revokeObjectURL = vi.fn()
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('every staff label exists in both languages', () => {
  expect(Object.keys(STAFF_TEXT.ur).sort()).toEqual(Object.keys(STAFF_TEXT.en).sort())
  for (const [key, value] of Object.entries(STAFF_TEXT.ur)) {
    expect(value.trim(), key).not.toBe('')
    // Urdu means Urdu letters, not the English left in place.
    expect(value, key).toMatch(/[؀-ۿ]/)
  }
})

test('the staff page starts in Urdu, and the switch is remembered', async () => {
  fakeApi()
  // The switch itself lives in the top bar; here it stands beside the page.
  const first = renderAt(
    '/area-checks/submit',
    <>
      <Switch />
      <SubmitCheckPage />
    </>,
  )
  expect(screen.getByRole('button', { name: 'تصویر لیں' })).toBeTruthy()
  expect(await screen.findByRole('link', { name: 'سب دیکھیں' })).toBeTruthy()
  expect(first.container.querySelector('[dir="rtl"][lang="ur"]')).not.toBeNull()

  await userEvent.click(screen.getByRole('button', { name: 'English' }))
  expect(screen.getByRole('button', { name: 'Take Photo' })).toBeTruthy()
  expect(screen.getByRole('link', { name: 'See all' })).toBeTruthy()
  expect(first.container.querySelector('[dir="ltr"][lang="en"]')).not.toBeNull()

  // Another screen, later: still English.
  first.unmount()
  resetLanguage()
  primeLanguage('ur') // what the shell does for staff
  renderAt('/area-checks/history', <MyHistoryPage />)
  expect(screen.getByRole('heading', { name: 'History' })).toBeTruthy()
})

test('the link in the notification opens the camera straight away', async () => {
  fakeApi()
  renderAt('/area-checks/submit?camera=1', <SubmitCheckPage />)
  // No camera in jsdom, so the camera screen says so - but it is the camera
  // screen, opened without a tap.
  const camera = await screen.findByRole('dialog', { name: 'کیمرہ' })
  await waitFor(() => expect(camera.textContent).toContain('یہ براؤزر کیمرہ نہیں کھول سکتا۔'))

  cleanup()
  renderAt('/area-checks/submit', <SubmitCheckPage />)
  expect(screen.queryByRole('dialog')).toBeNull()
})

test('history shows a photo, when, and one mark per check - nothing else', async () => {
  const paths = fakeApi()
  const view = renderAt('/area-checks/history', <MyHistoryPage />)

  const rows = await screen.findAllByRole('listitem')
  expect(rows).toHaveLength(3)
  const marks = rows.map((row) => row.querySelector('[data-status]')?.getAttribute('data-status'))
  expect(marks).toEqual(['problem', 'ok', 'missed'])
  expect(screen.getByRole('img', { name: 'مسئلہ ملا' }).className).toContain('bg-attention-500')
  expect(screen.getByRole('img', { name: 'کوئی مسئلہ نہیں ملا' }).className).toContain(
    'bg-success-600',
  )
  expect(screen.getByRole('img', { name: 'تصویر نہیں بھیجی گئی' }).className).toContain(
    'bg-neutral-400',
  )
  // Two photos to open; the missed check has none.
  const thumbnails = screen.getAllByRole('button', { name: 'تصویر کھولیں' })
  expect(thumbnails).toHaveLength(2)
  expect(view.container.textContent).not.toMatch(/Ward|issue|analys/i)

  await userEvent.click(thumbnails[0])
  expect(screen.getByRole('dialog')).toBeTruthy()
  await waitFor(() => expect(paths).toContain('/area-checks/photos/13'))
  await userEvent.click(screen.getByRole('button', { name: 'بند کریں' }))
  expect(screen.queryByRole('dialog')).toBeNull()
})

test('the staff page says whether a photo is due, and shows the last checks', async () => {
  fakeApi()
  const idle = renderAt('/area-checks/submit', <SubmitCheckPage />)
  const card = await screen.findByRole('status')
  await waitFor(() => expect(card.textContent).toContain('ابھی کوئی تصویر نہیں بھیجنی'))
  expect(card.getAttribute('data-state')).toBe('idle')
  expect(await screen.findAllByRole('listitem')).toHaveLength(3)
  idle.unmount()

  STATUS.current = DUE
  renderAt('/area-checks/submit', <SubmitCheckPage />)
  await waitFor(() => expect(screen.getByRole('status').getAttribute('data-state')).toBe('due'))
  expect(screen.getByRole('status').textContent).toContain('ابھی تصویر بھیجنی ہے')

  cleanup()
  STATUS.current = { ...DUE, status: 'submitted' }
  renderAt('/area-checks/submit', <SubmitCheckPage />)
  await waitFor(() => expect(screen.getByRole('status').getAttribute('data-state')).toBe('sent'))
})
