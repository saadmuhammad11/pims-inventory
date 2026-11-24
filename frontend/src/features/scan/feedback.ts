// What the person feels and hears when a code is read, and the rule that one
// sticker held in view is one read.

export type Tone = 'read' | 'found' | 'elsewhere' | 'again' | 'missing'

// Frequency in Hz and length in ms of each beep; two notes = two beeps.
const TONES: Record<Tone, [number, number][]> = {
  read: [[880, 110]],
  found: [[988, 110]],
  elsewhere: [
    [660, 110],
    [880, 140],
  ],
  again: [[440, 90]],
  missing: [
    [330, 160],
    [262, 220],
  ],
}
const BUZZ: Record<Tone, number | number[]> = {
  read: 60,
  found: 60,
  elsewhere: [60, 60, 60],
  again: 30,
  missing: [150, 60, 150],
}

let audio: AudioContext | null = null

/**
 * Call from a tap (opening the scanner): phones only let a page make sound
 * once the person has touched it.
 */
export function primeSound() {
  try {
    const Context =
      globalThis.AudioContext ??
      (globalThis as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
    if (!Context) return
    audio ??= new Context()
    if (audio.state === 'suspended') void audio.resume().catch(() => undefined)
  } catch {
    audio = null
  }
}

/** A short beep made here (no sound file) and a vibration where the phone has one. */
export function signal(tone: Tone) {
  try {
    navigator.vibrate?.(BUZZ[tone])
  } catch {
    // Not allowed here: the beep is enough.
  }
  primeSound()
  if (!audio) return
  let at = audio.currentTime
  for (const [frequency, length] of TONES[tone]) {
    const oscillator = audio.createOscillator()
    const gain = audio.createGain()
    oscillator.frequency.value = frequency
    gain.gain.setValueAtTime(0.25, at)
    gain.gain.exponentialRampToValueAtTime(0.001, at + length / 1000)
    oscillator.connect(gain).connect(audio.destination)
    oscillator.start(at)
    oscillator.stop(at + length / 1000)
    at += length / 1000 + 0.04
  }
}

/**
 * One sticker = one read. The camera sees the same code many times a second;
 * it counts again only after it has been out of view, or `repeatAfterMs` has
 * passed with it still there.
 */
export function createReadGate(repeatAfterMs = 4000, goneAfterMs = 1200) {
  let last: string | null = null
  let acceptedAt = 0
  let seenAt = 0
  return {
    /** `code` is what this look at the picture found (null = nothing). */
    accept(code: string | null, now: number): boolean {
      if (code === null) {
        if (last !== null && now - seenAt > goneAfterMs) last = null
        return false
      }
      const same = code === last
      seenAt = now
      if (same && now - acceptedAt < repeatAfterMs) return false
      last = code
      acceptedAt = now
      return true
    },
    reset() {
      last = null
    },
  }
}
