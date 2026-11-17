// Small pieces shared by the reference-data admin screens.
import type { FormEvent, ReactNode } from 'react'

import { Button, ErrorNote, Modal } from '@/components/ui'
import { errorMessage } from '@/lib/api/client'

export const LINK =
  'text-sm font-medium text-primary-600 hover:underline disabled:text-neutral-400 disabled:no-underline'

export function ActiveBadge({ active, off = 'Deactivated' }: { active: boolean; off?: string }) {
  return (
    <span
      className={`inline-flex shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${
        active ? 'bg-success-50 text-success-700' : 'bg-neutral-200 text-neutral-600'
      }`}
    >
      {active ? 'Active' : off}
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
  return (
    <div className="flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end">
      <Button variant="secondary" onClick={onCancel}>
        Cancel
      </Button>
      <Button type="submit" variant={danger ? 'danger' : 'primary'} disabled={pending || disabled}>
        {pending ? 'Saving…' : submitLabel}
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
