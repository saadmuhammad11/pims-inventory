// Reading a QR code or barcode out of the live camera picture.

/** What stickers and equipment labels carry. */
const WANTED = ['qr_code', 'code_128', 'ean_13', 'ean_8', 'code_39', 'upc_a']
// The picture handed to the bundled reader: big enough for a sticker held at
// arm's length, small enough for a cheap phone to get through several a second.
const FALLBACK_SIDE = 720

export interface Detector {
  /** 'native' = the browser's own BarcodeDetector; 'bundled' = the JS reader. */
  kind: 'native' | 'bundled'
  /** The text of the first code in view, or null. */
  detect(video: HTMLVideoElement): Promise<string | null>
}

interface NativeDetector {
  detect(source: CanvasImageSource): Promise<{ rawValue: string }[]>
}
interface NativeDetectorClass {
  new (options: { formats: string[] }): NativeDetector
  getSupportedFormats(): Promise<string[]>
}

async function native(): Promise<Detector | null> {
  const Native = (globalThis as { BarcodeDetector?: NativeDetectorClass }).BarcodeDetector
  if (!Native) return null
  try {
    const supported = await Native.getSupportedFormats()
    const formats = WANTED.filter((format) => supported.includes(format))
    // Some desktops have the class but no reader behind it.
    if (!formats.includes('qr_code')) return null
    const detector = new Native({ formats })
    return {
      kind: 'native',
      async detect(video) {
        const found = await detector.detect(video)
        return found.find((code) => code.rawValue)?.rawValue ?? null
      },
    }
  } catch {
    return null
  }
}

async function bundled(): Promise<Detector> {
  const { decodeRgba } = await import('@/features/scan/zxingDecoder')
  const canvas = document.createElement('canvas')
  const context = canvas.getContext('2d', { willReadFrequently: true })
  return {
    kind: 'bundled',
    async detect(video) {
      const { videoWidth, videoHeight } = video
      if (!context || !videoWidth || !videoHeight) return null
      // The middle of the picture - where the frame guide is - scaled down.
      const side = Math.min(videoWidth, videoHeight)
      const size = Math.min(side, FALLBACK_SIDE)
      canvas.width = size
      canvas.height = size
      context.drawImage(
        video,
        (videoWidth - side) / 2,
        (videoHeight - side) / 2,
        side,
        side,
        0,
        0,
        size,
        size,
      )
      return decodeRgba(context.getImageData(0, 0, size, size).data, size, size)
    },
  }
}

/** The browser's own reader where it has one, otherwise the bundled one. */
export async function createDetector(): Promise<Detector> {
  return (await native()) ?? (await bundled())
}
