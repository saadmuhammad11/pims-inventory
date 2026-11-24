// Small pieces shared by the reference-data admin screens.
import { type FormEvent, Fragment, type ReactNode } from 'react'

import { Button, ErrorNote, Modal } from '@/components/ui'
import { errorMessage } from '@/lib/api/client'
import { msg, useTr } from '@/lib/i18n/tr'

export const LINK =
  'text-sm font-medium text-primary-600 hover:underline disabled:text-neutral-400 disabled:no-underline'

/**
 * Puts elements into a translated sentence that has `{name}`-style
 * placeholders: `fill(translated, { name: <strong>Ward 3</strong> })`. The
 * sentence is translated first, with its placeholders left in, so each
 * language keeps its own word order.
 */
export function fill(template: string, parts: Record<string, ReactNode>): ReactNode {
  return template
    .split(/(\{\w+\})/)
    .map((piece, index) => (
      <Fragment key={index}>
        {/^\{\w+\}$/.test(piece) && piece.slice(1, -1) in parts ? parts[piece.slice(1, -1)] : piece}
      </Fragment>
    ))
}

/** `off` is the English text for the switched-off state; it is translated here. */
export function ActiveBadge({ active, off = msg('Deactivated') }: { active: boolean; off?: string }) {
  const { tr } = useTr()
  return (
    <span
      className={`inline-flex shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${
        active ? 'bg-success-50 text-success-700' : 'bg-neutral-200 text-neutral-600'
      }`}
    >
      {active ? tr('Active') : tr(off)}
    </span>
  )
}

export function FormActions({
  onCancel,
  submitLabel,
  pending,
  danger,
  disabled,
}: {
  onCancel: () => void
  submitLabel: string
  pending: boolean
  danger?: boolean
  disabled?: boolean
}) {
  const { tr } = useTr()
  return (
    <div className="flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end">
      <Button variant="secondary" onClick={onCancel}>
        {tr('Cancel')}
      </Button>
      <Button type="submit" variant={danger ? 'danger' : 'primary'} disabled={pending || disabled}>
        {pending ? tr('Saving…') : submitLabel}
      </Button>
    </div>
  )
}

export function EmptyState({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-xl border border-dashed border-neutral-300 p-8 text-center text-sm text-neutral-600">
      {children}
    </p>
  )
}

/** "Are you sure?" for switching something off or back on. Nothing is deleted. */
export function ConfirmDialog({
  title,
  children,
  submitLabel,
  danger,
  mutation,
  onConfirm,
  onClose,
}: {
  title: string
  children: ReactNode
  submitLabel: string
  danger?: boolean
  mutation: { isPending: boolean; isError: boolean; error: unknown }
  onConfirm: () => void
  onClose: () => void
}) {
  function onSubmit(event: FormEvent) {
    event.preventDefault()
    onConfirm()
  }
  return (
    <Modal title={title} onClose={onClose}>
      <form onSubmit={onSubmit} className="space-y-4">
        <div className="space-y-2 text-sm text-neutral-600">{children}</div>
        <ErrorNote>{mutation.isError && errorMessage(mutation.error)}</ErrorNote>
        <FormActions
          onCancel={onClose}
          submitLabel={submitLabel}
          pending={mutation.isPending}
          danger={danger}
        />
      </form>
    </Modal>
  )
}
