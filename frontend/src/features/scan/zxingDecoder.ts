// The bundled reader for browsers without BarcodeDetector (iPhone Safari,
// desktop Chrome on Linux, Firefox). Pure JavaScript, loaded on demand with
// import() - nothing is fetched from anywhere else, and no wasm.
import {
  BarcodeFormat,
  BinaryBitmap,
  DecodeHintType,
  GlobalHistogramBinarizer,
  HybridBinarizer,
  MultiFormatReader,
  RGBLuminanceSource,
} from '@zxing/library'

const FORMATS = [
  BarcodeFormat.QR_CODE,
  BarcodeFormat.CODE_128,
  BarcodeFormat.EAN_13,
  BarcodeFormat.EAN_8,
  BarcodeFormat.CODE_39,
  BarcodeFormat.UPC_A,
]

function attempt(luminance: Uint8ClampedArray, width: number, height: number): string | null {
  const hints = new Map<DecodeHintType, unknown>([
    [DecodeHintType.POSSIBLE_FORMATS, FORMATS],
    [DecodeHintType.TRY_HARDER, true],
  ])
  // Two ways of telling dark from light: the first copes with shadows across
  // the sticker, the second with a picture that is evenly dim.
  for (const Binarizer of [HybridBinarizer, GlobalHistogramBinarizer]) {
    try {
      const source = new RGBLuminanceSource(luminance, width, height)
      const reader = new MultiFormatReader()
      const text = reader.decode(new BinaryBitmap(new Binarizer(source)), hints).getText()
      if (text) return text
    } catch {
      // Nothing readable this way.
    }
  }
  return null
}

function quarterTurn(luminance: Uint8ClampedArray, width: number, height: number) {
  const turned = new Uint8ClampedArray(luminance.length)
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      turned[x * height + (height - 1 - y)] = luminance[y * width + x]
    }
  }
  return turned
}

/**
 * Reads one grey picture (one byte per pixel, row by row). QR codes are found
 * at any angle; a barcode held upright is found by turning the picture.
 */
export function decodeLuminance(
  luminance: Uint8ClampedArray,
  width: number,
  height: number,
): string | null {
  return (
    attempt(luminance, width, height) ??
    attempt(quarterTurn(luminance, width, height), height, width)
  )
}

/** The same for canvas pixels (RGBA). */
export function decodeRgba(rgba: Uint8ClampedArray, width: number, height: number): string | null {
  const luminance = new Uint8ClampedArray(width * height)
  for (let i = 0, p = 0; i < luminance.length; i++, p += 4) {
    luminance[i] = (rgba[p] * 77 + rgba[p + 1] * 150 + rgba[p + 2] * 29) >> 8
  }
  return decodeLuminance(luminance, width, height)
}
