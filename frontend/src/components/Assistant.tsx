import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router'

import { CloseIcon } from '@/components/icons'
import {
  type AssistantSource,
  type ChatMessage,
  streamAssistant,
  useAssistantInfo,
} from '@/features/assistant/api'
import {
  type Block,
  type Inline,
  parseMarkdown,
  plainText,
} from '@/features/assistant/markdown'
import { useAuth } from '@/features/auth/useAuth'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

/**
 * ANA, the assistant's mascot - the same drawing as in RFP Radar (antenna with
 * a heart light, bow, lashes, blush, earrings, dress, waving arm), in the PIMS
 * colours from the design tokens. The animations are the `bot-*` rules in
 * index.css.
 */
export function AnaMascot({
  className = 'size-12',
  waving = true,
}: {
  className?: string
  waving?: boolean
}) {
  return (
    <svg viewBox="0 0 64 64" className={`bot-body ${className}`} aria-hidden="true">
      {/* antenna with a little heart light */}
      <line
        x1="32"
        y1="7"
        x2="32"
        y2="13"
        className="stroke-primary-950"
        strokeWidth="2.4"
        strokeLinecap="round"
      />
      <path
        className="bot-antenna fill-accent"
        d="M32 8.6 l-2.6-2.7 a1.7 1.7 0 0 1 2.6-2.2 a1.7 1.7 0 0 1 2.6 2.2 z"
      />
      {/* head */}
      <rect x="13" y="13" width="38" height="29" rx="14" className="fill-primary-950" />
      <rect x="18" y="18" width="28" height="20" rx="9" className="fill-primary-700" />
      {/* bow on the side of the head */}
      <g transform="translate(48 15) rotate(18)">
        <path d="M0 0 L-6.5 -4.5 Q-8.5 0 -6.5 4.5 Z" className="fill-accent" />
        <path d="M0 0 L6.5 -4.5 Q8.5 0 6.5 4.5 Z" className="fill-accent" />
        <circle r="2" className="fill-secondary-200" />
      </g>
      {/* eyes with lashes */}
      <g className="bot-eyes">
        <ellipse cx="25.5" cy="27" rx="3.4" ry="4" className="fill-accent" />
        <ellipse cx="38.5" cy="27" rx="3.4" ry="4" className="fill-accent" />
        <circle cx="26.7" cy="25.6" r="1.2" className="fill-white" />
        <circle cx="39.7" cy="25.6" r="1.2" className="fill-white" />
        <g className="fill-none stroke-accent" strokeWidth="1.1" strokeLinecap="round">
          <path d="M21.5 23.6 l-1.6 -1.4" />
          <path d="M23.2 22.2 l-1 -1.7" />
          <path d="M42.5 23.6 l1.6 -1.4" />
          <path d="M40.8 22.2 l1 -1.7" />
        </g>
      </g>
      {/* blush */}
      <ellipse cx="21.5" cy="32.5" rx="2.1" ry="1.2" className="fill-secondary-200" opacity=".55" />
      <ellipse cx="42.5" cy="32.5" rx="2.1" ry="1.2" className="fill-secondary-200" opacity=".55" />
      {/* smile */}
      <path
        d="M27 33 Q32 37 37 33"
        className="fill-none stroke-accent"
        strokeWidth="2.2"
        strokeLinecap="round"
      />
      {/* ears / earrings */}
      <rect x="9" y="23" width="4" height="9" rx="2" className="fill-accent" />
      <rect x="51" y="23" width="4" height="9" rx="2" className="fill-accent" />
      <circle cx="11" cy="34.5" r="1.4" className="fill-secondary-200" />
      <circle cx="53" cy="34.5" r="1.4" className="fill-secondary-200" />
      {/* body: a-line dress */}
      <path d="M24 43 h16 l4 14 h-24 z" className="fill-primary-950" />
      <rect x="25" y="47" width="14" height="2.6" rx="1.3" className="fill-accent" />
      <circle cx="32" cy="53" r="1.3" className="fill-accent" />
      {/* arms */}
      <rect x="15" y="44.5" width="9" height="3.6" rx="1.8" className="fill-primary-950" />
      <g className={waving ? 'bot-arm' : ''} style={{ transformOrigin: '41px 46px' }}>
        <rect x="40" y="44.5" width="9" height="3.6" rx="1.8" className="fill-primary-950" />
        <circle cx="49.5" cy="46.3" r="2.5" className="fill-accent" />
      </g>
      {/* feet */}
      <rect x="24.5" y="57" width="6.5" height="3.4" rx="1.7" className="fill-primary-950" />
      <rect x="33" y="57" width="6.5" height="3.4" rx="1.7" className="fill-primary-950" />
    </svg>
  )
}

function InlineText({ parts, sources }: { parts: Inline[]; sources: AssistantSource[] }) {
  return (
    <>
      {parts.map((part, index) => {
        if (part.kind === 'code') {
          return (
            <code key={index} className="rounded bg-neutral-200 px-1 font-mono text-[0.85em]">
              {part.text}
            </code>
          )
        }
        if (part.kind === 'asset') {
          const source = sources.find((s) => s.asset_id === part.text)
          return source ? (
            <Link
              key={index}
              to={`/inventory/${source.id}`}
              className="font-mono text-[0.85em] font-medium whitespace-nowrap text-primary-600 underline"
            >
              {part.text}
            </Link>
          ) : (
            <span key={index} className="font-mono text-[0.85em] whitespace-nowrap">
              {part.text}
            </span>
          )
        }
        const style = `${part.bold ? 'font-semibold text-neutral-900' : ''} ${part.italic ? 'italic' : ''}`
        return part.bold || part.italic ? (
          <span key={index} className={style}>
            {part.text}
          </span>
        ) : (
          <span key={index}>{part.text}</span>
        )
      })}
    </>
  )
}

/** Numbers, money and "7/10" read best right-aligned, like a ledger. */
const isNumeric = (parts: Inline[]) =>
  /^(PKR\s*)?-?[\d,]+(\.\d+)?\s*(%|\/10|days?)?$/i.test(plainText(parts).trim())

function Answer({ text, sources }: { text: string; sources: AssistantSource[] }) {
  const inline = (parts: Inline[]) => <InlineText parts={parts} sources={sources} />
  const render = (block: Block, key: number): ReactNode => {
    if (block.kind === 'rule') return <hr key={key} className="border-neutral-300" />
    if (block.kind === 'heading') {
      return (
        <p
          key={key}
          className={`font-semibold text-primary-800 ${block.level <= 2 ? 'text-base' : 'text-sm'} ${key > 0 ? 'pt-1' : ''}`}
        >
          {inline(block.content)}
        </p>
      )
    }
    if (block.kind === 'list') {
      const List = block.ordered ? 'ol' : 'ul'
      return (
        <List
          key={key}
          className={`space-y-1.5 ps-5 marker:text-secondary-700 ${
            block.ordered ? 'list-decimal marker:font-semibold' : 'list-disc'
          }`}
        >
          {block.items.map((item, index) => (
            <li key={index} className="ps-1">
              {inline(item)}
            </li>
          ))}
        </List>
      )
    }
    if (block.kind === 'table') {
      // A column is right-aligned when every filled cell in it is a number.
      const numeric = block.head.map((_, column) => {
        const filled = block.rows.map((row) => row[column]).filter((cell) => plainText(cell).trim())
        return filled.length > 0 && filled.every(isNumeric)
      })
      return (
        <div key={key} className="overflow-x-auto rounded-lg border border-neutral-200 bg-white">
          <table className="w-full border-collapse text-start text-xs">
            <thead>
              <tr className="bg-primary-800 text-white">
                {block.head.map((cell, index) => (
                  <th
                    key={index}
                    className={`px-2.5 py-1.5 font-semibold whitespace-nowrap ${numeric[index] ? 'text-end' : ''}`}
                  >
                    {plainText(cell)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((row, rowIndex) => (
                <tr key={rowIndex} className="border-t border-neutral-200 even:bg-neutral-50">
                  {row.map((cell, index) => (
                    <td
                      key={index}
                      className={`px-2.5 py-1.5 align-top ${numeric[index] ? 'text-end tabular-nums' : ''}`}
                    >
                      {plainText(cell).trim() ? inline(cell) : '–'}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )
    }
    return (
      <p key={key}>
        {block.lines.map((line, index) => (
          <span key={index}>
            {index > 0 && <br />}
            {inline(line)}
          </span>
        ))}
      </p>
    )
  }
  // What ANA wrote sets its own direction, whatever language the panel is in.
  return (
    <div dir="auto" className="space-y-2.5 leading-relaxed">
      {parseMarkdown(text).map(render)}
    </div>
  )
}

const HINT_SEEN = 'ana_hint_seen'

/**
 * ANA: a floating button that opens a chat panel. Shown only when the server
 * says a local chat model is configured. The conversation lives in memory and
 * is sent whole with every question; nothing is stored.
 */
export function Assistant() {
  const { can } = useAuth()
  const allowed = can('assistant:use')
  const info = useAssistantInfo(allowed)
  const location = useLocation()
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [error, setError] = useState('')
  // While an answer is being written: its text so far and what ANA is doing.
  const [busy, setBusy] = useState(false)
  const [draft, setDraft] = useState('')
  const [status, setStatus] = useState('')
  const stream = useRef<AbortController | null>(null)
  // Set by "Clear" so an answer still on its way does not bring the conversation back.
  const cleared = useRef(false)
  const [hint, setHint] = useState(false)
  const end = useRef<HTMLDivElement>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const { tr, language, dir } = useTr()

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'nearest' })
  }, [messages, busy, draft, status, open])
  useEffect(() => () => stream.current?.abort(), [])
  useEffect(() => {
    if (open) box.current?.focus()
  }, [open])
  // A greeting bubble a few seconds after loading, until ANA has been opened
  // once in this browser (a per-viewer nicety; fine if storage is unavailable).
  useEffect(() => {
    let seen = false
    try {
      seen = localStorage.getItem(HINT_SEEN) === '1'
    } catch {
      /* private mode */
    }
    if (seen) return
    const timer = setTimeout(() => setHint(true), 2500)
    return () => clearTimeout(timer)
  }, [])

  const toggle = (next: boolean) => {
    setOpen(next)
    setHint(false)
    try {
      localStorage.setItem(HINT_SEEN, '1')
    } catch {
      /* private mode */
    }
  }

  if (!allowed || !info.data?.enabled) return null

  // On an item's page ANA is told which item, so "this item" works.
  const viewing = /^\/inventory\/(\d+)$/.exec(location.pathname)
  const itemId = viewing ? Number(viewing[1]) : null

  const send = async (text: string) => {
    const question = text.trim()
    if (!question || busy) return
    const history: ChatMessage[] = [...messages, { role: 'user', content: question }]
    setMessages(history)
    setInput('')
    setError('')
    setDraft('')
    setStatus(tr('{name} is thinking…', { name: info.data.name }))
    setBusy(true)
    const controller = new AbortController()
    stream.current = controller
    cleared.current = false
    let written = ''
    let reply: ChatMessage | null = null
    let failure = ''
    try {
      await streamAssistant(
        history,
        itemId,
        (event) => {
          if (event.type === 'status') setStatus(event.text)
          else if (event.type === 'delta') {
            written += event.text
            setDraft(written)
            setStatus('')
          } else if (event.type === 'reset') {
            written = ''
            setDraft('')
          } else if (event.type === 'done') {
            reply = { role: 'assistant', content: event.content, sources: event.sources }
          } else if (event.type === 'error') failure = event.detail
        },
        controller.signal,
      )
    } catch (caught) {
      // Stopped by the user: keep what was written. Anything else is a failure.
      if (!controller.signal.aborted) failure = errorMessage(caught)
    }
    if (cleared.current) {
      // "Clear" was pressed while the answer was coming: it stays cleared.
    } else if (reply) {
      setMessages([...history, reply])
    } else if (written.trim()) {
      setMessages([...history, { role: 'assistant', content: written }])
      if (failure) setError(failure)
    } else {
      // Nothing arrived: put the question back so it can be sent again.
      setMessages(messages)
      setInput(question)
      setError(failure || (controller.signal.aborted ? '' : tr('No answer arrived. Please try again.')))
    }
    setDraft('')
    setStatus('')
    setBusy(false)
    stream.current = null
  }

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      send(input)
    }
  }

  if (!open) {
    return (
      <div className="fixed right-4 bottom-24 z-30 flex items-end gap-2 lg:right-6 lg:bottom-6 print:hidden">
        {hint && (
          <button
            type="button"
            onClick={() => toggle(true)}
            lang={language}
            dir={dir}
            className="bot-hint mb-3 rounded-lg border border-neutral-200 bg-white px-3 py-2 text-xs font-semibold text-neutral-900 shadow-sm"
          >
            {tr("Hi, I'm {name} 👋 Need a hand?", { name: info.data.name })}
          </button>
        )}
        <button
          type="button"
          onClick={() => toggle(true)}
          aria-label={tr('Chat with {name}', { name: info.data.name })}
          className="bot-btn relative flex size-16 items-center justify-center rounded-full bg-accent shadow-lg transition-colors hover:bg-secondary-300 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-secondary-600"
        >
          <span className="bot-ring absolute inset-0 rounded-full border-2 border-accent" />
          <AnaMascot className="size-12" />
        </button>
      </div>
    )
  }

  return (
    <aside
      aria-label={tr('{name}, the assistant', { name: info.data.name })}
      lang={language}
      dir={dir}
      className="ana-panel fixed inset-0 z-50 flex flex-col bg-white shadow-2xl sm:inset-y-0 sm:right-0 sm:left-auto sm:w-[30rem] sm:border-l sm:border-neutral-200 print:hidden"
    >
      <header className="flex shrink-0 items-center gap-3 bg-primary-800 px-4 py-3 text-white">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-full bg-accent">
          <AnaMascot className="size-9" waving={false} />
        </span>
        <div className="min-w-0 flex-1 leading-tight">
          <div className="font-semibold">{info.data.name}</div>
          <div className="text-xs text-primary-200">
            {itemId
              ? tr('Knows the item you are looking at')
              : tr('Ask about the inventory or how to use the system')}
          </div>
        </div>
        {messages.length > 0 && (
          <button
            type="button"
            onClick={() => {
              cleared.current = true
              stream.current?.abort()
              setMessages([])
              setError('')
            }}
            className="rounded-md px-2 py-1 text-xs text-primary-100 hover:bg-primary-700"
          >
            {tr('Clear')}
          </button>
        )}
        <button
          type="button"
          onClick={() => toggle(false)}
          aria-label={tr('Close the assistant')}
          className="rounded-md p-2 text-primary-100 hover:bg-primary-700"
        >
          <CloseIcon />
        </button>
      </header>

      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4 text-sm text-neutral-800">
        {messages.length === 0 && (
          <>
            <p className="text-neutral-600">
              {tr(
                "Hi, I'm {name}. I can look things up in the inventory and explain how the system works. I can't change anything.",
                { name: info.data.name },
              )}
            </p>
            <div className="flex flex-col gap-2">
              {info.data.starters.map((starter) => (
                <button
                  key={starter}
                  type="button"
                  onClick={() => send(starter)}
                  dir="auto"
                  className="rounded-lg border border-neutral-200 bg-neutral-50 px-3 py-2 text-start text-sm text-neutral-800 hover:border-secondary-600 hover:bg-white"
                >
                  {starter}
                </button>
              ))}
            </div>
          </>
        )}
        {messages.map((message, index) =>
          message.role === 'user' ? (
            <div key={index} className="flex justify-end">
              <div
                dir="auto"
                className="max-w-[85%] rounded-2xl rounded-ee-sm bg-primary-800 px-3 py-2 whitespace-pre-wrap text-white"
              >
                {message.content}
              </div>
            </div>
          ) : (
            <div
              key={index}
              className="rounded-2xl rounded-es-sm border-s-2 border-secondary-600 bg-neutral-100 px-3 py-2"
            >
              <Answer text={message.content} sources={message.sources ?? []} />
            </div>
          ),
        )}
        {busy && draft && (
          <div className="rounded-2xl rounded-es-sm border-s-2 border-secondary-600 bg-neutral-100 px-3 py-2">
            <Answer text={draft} sources={[]} />
          </div>
        )}
        {busy && status && (
          <p className="flex items-center gap-2 text-xs text-neutral-500" role="status">
            <span className="size-2 animate-pulse rounded-full bg-secondary-600" />
            {status}
          </p>
        )}
        {error && (
          <p className="rounded-lg bg-danger-50 px-3 py-2 text-xs text-danger-700" role="alert">
            {error}
          </p>
        )}
        <div ref={end} />
      </div>

      <form
        className="flex shrink-0 items-end gap-2 border-t border-neutral-200 p-3"
        onSubmit={(event) => {
          event.preventDefault()
          send(input)
        }}
      >
        <label className="sr-only" htmlFor="assistant-question">
          {tr('Your question')}
        </label>
        <textarea
          id="assistant-question"
          ref={box}
          rows={1}
          value={input}
          maxLength={4000}
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={onKeyDown}
          placeholder={tr('Ask {name}…', { name: info.data.name })}
          dir="auto"
          className="max-h-32 min-h-11 flex-1 resize-none rounded-lg border border-neutral-300 px-3 py-2.5 text-base text-neutral-900 placeholder:text-neutral-400 focus:border-secondary-600 focus:outline-2 focus:outline-secondary-600/30 sm:text-sm"
        />
        <button
          type="submit"
          disabled={!input.trim() || busy}
          className={`h-11 shrink-0 rounded-lg bg-primary-800 px-4 text-sm font-medium text-white hover:bg-primary-900 disabled:bg-neutral-300 ${busy ? 'hidden' : ''}`}
        >
          {tr('Send')}
        </button>
        {busy && (
          <button
            type="button"
            onClick={() => stream.current?.abort()}
            className="h-11 shrink-0 rounded-lg border border-neutral-300 bg-white px-4 text-sm font-medium text-neutral-800 hover:bg-neutral-50"
          >
            {tr('Stop')}
          </button>
        )}
      </form>
      <p className="shrink-0 px-3 pb-2 text-center text-[11px] text-neutral-500">
        {tr('Answers come from an AI model on this server. Check anything important.')}
      </p>
    </aside>
  )
}
