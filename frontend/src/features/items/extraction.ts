// AI auto-fill: start a server-side extraction job and poll it to completion.
import { useCallback, useEffect, useRef, useState } from 'react'

import { api } from '@/lib/api/client'
import { msg } from '@/lib/i18n/tr'

// Mirrors the OpenAPI schema ExtractionRead.
export interface Extraction {
  id: number
  status: 'pending' | 'running' | 'completed' | 'failed' | 'timed_out' | 'unavailable'
  stage: 'ocr' | 'vision' | null
  category_id: number | null
  /** Keyed by a core field ("manufacturer") or "custom.<key>". Unreadable fields are absent. */
  fields: Record<string, { value: string | number | boolean; confidence: number }>
  suggested_category: { category_id: number; code: string; name: string; confidence: number } | null
  message: string | null
  low_confidence_threshold: number
  timeout_seconds: number
}

export type ExtractionState =
  | { phase: 'idle' }
  | { phase: 'running'; stage: Extraction['stage'] }
  | { phase: 'done'; result: Extraction }
  /** No suggestions this time; the user fills the form in by hand. `message`
   * is English (ours, or the server's): show it with `tr(message)`. */
  | { phase: 'stopped'; reason: 'failed' | 'timed_out' | 'unavailable'; message: string }

const POLL_MS = 1000
const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

/**
 * Runs extractions without ever blocking the form. Starting a new run (or
 * unmounting) abandons the previous one; its late result is ignored.
 */
export function useExtraction(onCompleted: (result: Extraction) => void) {
  const [state, setState] = useState<ExtractionState>({ phase: 'idle' })
  const currentRun = useRef(0)
  const onCompletedRef = useRef(onCompleted)
  onCompletedRef.current = onCompleted

  useEffect(
    () => () => {
      currentRun.current += 1
    },
    [],
  )

  const start = useCallback(async (categoryId: number | null, photoIds: number[]) => {
    const run = ++currentRun.current
    const stale = () => run !== currentRun.current
    setState({ phase: 'running', stage: null })
    try {
      let extraction = await api.post<Extraction>('/ai/extractions', {
        category_id: categoryId,
        photo_ids: photoIds,
      })
      // The server enforces the timeout; this is a backstop in case it stops answering.
      const giveUpAt = Date.now() + (extraction.timeout_seconds + 20) * 1000

      while (extraction.status === 'pending' || extraction.status === 'running') {
        if (stale()) return
        if (Date.now() > giveUpAt) {
          setState({
            phase: 'stopped',
            reason: 'timed_out',
            message: msg('AI took too long to read the photos. Please fill in the details.'),
          })
          return
        }
        setState({ phase: 'running', stage: extraction.stage })
        await sleep(POLL_MS)
        extraction = await api.get<Extraction>(`/ai/extractions/${extraction.id}`)
      }
      if (stale()) return

      if (extraction.status === 'completed') {
        setState({ phase: 'done', result: extraction })
        onCompletedRef.current(extraction)
      } else {
        setState({
          phase: 'stopped',
          reason: extraction.status,
          message: extraction.message ?? msg('AI could not read the photos.'),
        })
      }
    } catch {
      if (stale()) return
      setState({
        phase: 'stopped',
        reason: 'failed',
        message: msg('AI auto-fill could not be reached. Please fill in the details.'),
      })
    }
  }, [])

  const reset = useCallback(() => {
    currentRun.current += 1
    setState({ phase: 'idle' })
  }, [])

  return { state, start, reset }
}
