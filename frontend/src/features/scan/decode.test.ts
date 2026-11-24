import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

import { createReadGate } from '@/features/scan/feedback'
import { decodeLuminance, decodeRgba } from '@/features/scan/zxingDecoder'

// The pictures are grey camera frames of a sticker (binary PGM): as printed,
// in poor light, turned at an angle, and with scratches across it.
function pgm(name: string) {
  const data = readFileSync(join(__dirname, 'fixtures', name))
  const match = /^P5\s+(\d+)\s+(\d+)\s+255\s/.exec(data.subarray(0, 32).toString('latin1'))
  if (!match) throw new Error(`${name} is not a binary PGM`)
  const [width, height] = [Number(match[1]), Number(match[2])]
  return { luminance: new Uint8ClampedArray(data.subarray(match[0].length)), width, height }
}

const read = (name: string) => {
  const { luminance, width, height } = pgm(name)
  return decodeLuminance(luminance, width, height)
}

const ASSET_ID = 'PIMS-MED-2026-000123'

describe('the bundled reader (browsers without BarcodeDetector)', () => {
  it.each(['qr-clean.pgm', 'qr-dim.pgm', 'qr-rotated.pgm', 'qr-h-clean.pgm'])(
    'reads the asset id from %s',
    (name) => expect(read(name)).toBe(ASSET_ID),
  )

  it('reads a scratched sticker printed at error correction H', () => {
    expect(read('qr-h-scratched.pgm')).toBe(ASSET_ID)
  })

  it('cannot read the same scratches on an old level-M sticker - why stickers are now H', () => {
    // qr-h-scratched.pgm carries exactly the damage of this picture.
    expect(read('qr-scratched.pgm')).toBeNull()
  })

  it("reads a maker's EAN-13 barcode, held upright or on its side", () => {
    expect(read('ean13.pgm')).toBe('5901234123457')
    const { luminance, width, height } = pgm('ean13.pgm')
    const turned = new Uint8ClampedArray(luminance.length)
    for (let y = 0; y < height; y++)
      for (let x = 0; x < width; x++) turned[x * height + (height - 1 - y)] = luminance[y * width + x]
    expect(decodeLuminance(turned, height, width)).toBe('5901234123457')
  })

  it('reads canvas pixels (RGBA) the same way', () => {
    const { luminance, width, height } = pgm('qr-clean.pgm')
    const rgba = new Uint8ClampedArray(width * height * 4)
    luminance.forEach((value, i) => rgba.set([value, value, value, 255], i * 4))
    expect(decodeRgba(rgba, width, height)).toBe(ASSET_ID)
  })

  it('finds nothing in a blank picture', () => {
    expect(decodeLuminance(new Uint8ClampedArray(200 * 200).fill(255), 200, 200)).toBeNull()
  })
})

describe('one sticker is one read', () => {
  it('ignores the same code held in view, and counts it again once it has left', () => {
    const gate = createReadGate(4000, 1200)
    expect(gate.accept('A', 0)).toBe(true)
    expect(gate.accept('A', 100)).toBe(false)
    expect(gate.accept('A', 3000)).toBe(false)
    expect(gate.accept(null, 3500)).toBe(false)
    expect(gate.accept(null, 4300)).toBe(false) // out of view long enough: forgotten
    expect(gate.accept('A', 4400)).toBe(true)
  })

  it('takes a different code at once, and the same one again after a while', () => {
    const gate = createReadGate(4000, 1200)
    expect(gate.accept('A', 0)).toBe(true)
    expect(gate.accept('B', 50)).toBe(true)
    expect(gate.accept('B', 4100)).toBe(true)
  })
})
