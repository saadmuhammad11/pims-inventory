import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

import { shiftTime } from '@/features/areaChecks/api'
import { timeLeft } from '@/features/areaChecks/capture'
import { periodQuery, rate } from '@/features/areaChecks/reports'
import { type Flag, groupFlags, percent } from '@/features/areaChecks/review'

describe('countdown to the end of the window', () => {
  const now = new Date('2026-11-20T03:00:00Z').getTime()
  it('shows hours and minutes, then minutes and seconds', () => {
    expect(timeLeft('2026-11-20T04:12:30Z', now)).toBe('1 h 12 min')
    expect(timeLeft('2026-11-20T03:04:09Z', now)).toBe('4 min 09 s')
  })
  it('is null once the window has closed', () => {
    expect(timeLeft('2026-11-20T03:00:00Z', now)).toBeNull()
    expect(timeLeft('2026-11-20T02:00:00Z', now)).toBeNull()
  })
})

describe('review queue grouping', () => {
  const flag = (id: number, group_key: string) => ({ id, group_key }) as Flag
  it('keeps flags of one location and round together, in the order given', () => {
    const groups = groupFlags([flag(1, '5:r9'), flag(2, '7:r9'), flag(3, '5:r9')])
    expect(groups.map((g) => [g.key, g.flags.map((f) => f.id)])).toEqual([
      ['5:r9', [1, 3]],
      ['7:r9', [2]],
    ])
  })
})

describe('formatting', () => {
  it('shows rates and confidence as whole percentages', () => {
    expect(rate(0.714)).toBe('71%')
    expect(rate(null)).toBe('-')
    expect(percent(0.455)).toBe('46%')
  })
  it('shows a shift time without seconds', () => {
    expect(shiftTime({ start_time: '08:00:00' })).toBe('08:00')
  })
  it('builds the report period query', () => {
    expect(periodQuery({ from: '2026-11-01', to: '2026-11-19', department_id: '' })).toBe(
      'from=2026-11-01&to=2026-11-19',
    )
    expect(periodQuery({ from: '2026-11-01', to: '2026-11-19', department_id: '3' })).toContain(
      'department_id=3',
    )
  })
})

describe('live camera only', () => {
  // An area check must show the place as it is now: the capture screens may
  // open the camera, and must never offer a file or gallery picker.
  const sources = [
    'src/features/areaChecks/CameraCapture.tsx',
    'src/features/areaChecks/FullScreenCamera.tsx',
    'src/pages/areaChecks/SubmitCheckPage.tsx',
    'src/pages/areaChecks/IssueDetailPage.tsx',
  ].map((path) => readFileSync(path, 'utf8'))

  it('uses getUserMedia and has no file input', () => {
    expect(sources[0]).toContain('getUserMedia')
    for (const source of sources) {
      expect(source).not.toMatch(/type=["']file["']/)
      expect(source).not.toContain('capture=')
    }
  })
})
