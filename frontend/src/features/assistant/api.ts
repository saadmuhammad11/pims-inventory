import { useQuery } from '@tanstack/react-query'

import { api, apiStream } from '@/lib/api/client'
import { currentLanguage, useLanguage } from '@/lib/i18n/language'

// Mirrors the OpenAPI schemas AssistantInfo, AssistantChatRequest, AssistantReply.

export interface AssistantInfo {
  /** False when no local chat model is configured: hide the assistant. */
  enabled: boolean
  name: string
  starters: string[]
}

export interface AssistantSource {
  id: number
  asset_id: string
  name: string
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  sources?: AssistantSource[]
}

export interface AssistantReply {
  content: string
  sources: AssistantSource[]
}

export function useAssistantInfo(enabled: boolean) {
  // Starter questions in the language the app is shown in.
  const language = useLanguage()
  return useQuery({
    queryKey: ['assistant', language],
    queryFn: () => api.get<AssistantInfo>(`/assistant?language=${language}`),
    enabled,
    staleTime: 5 * 60_000,
  })
}

/** One server-sent event from POST /assistant/chat/stream. */
export type AssistantEvent =
  | { type: 'status'; text: string }
  | { type: 'delta'; text: string }
  | { type: 'reset' }
  | { type: 'done'; content: string; sources: AssistantSource[] }
  | { type: 'error'; detail: string }

/**
 * Sends the whole conversation (the server keeps nothing between calls) and
 * reports the answer as it is written.
 */
export function streamAssistant(
  messages: ChatMessage[],
  itemId: number | null,
  onEvent: (event: AssistantEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  return apiStream<AssistantEvent>(
    '/assistant/chat/stream',
    {
      messages: messages.map(({ role, content }) => ({ role, content })),
      item_id: itemId,
      // ANA answers in the app's language (a question in Urdu: in Urdu anyway).
      language: currentLanguage(),
    },
    onEvent,
    signal,
  )
}
