// Small shared form/UI primitives.
import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from 'react'
import { useEffect, useId } from 'react'

import { CloseIcon } from '@/components/icons'
import { useTr } from '@/lib/i18n/tr'

const CONTROL =
  'block w-full rounded-lg border border-neutral-300 bg-white px-3 py-2.5 text-base text-neutral-900 placeholder:text-neutral-400 focus:border-secondary-600 focus:outline-2 focus:outline-secondary-600/30 disabled:bg-neutral-100 sm:text-sm'

interface FieldProps {
  label: string
  hint?: string
  /** Shown after the label, e.g. an "AI" badge. */
  labelExtra?: ReactNode
  /** Amber outline: "please double-check this value". */
  highlight?: boolean
}

const HIGHLIGHT = ' border-warning-500 bg-warning-50 ring-1 ring-warning-500'
const control = (highlight?: boolean) => CONTROL + (highlight ? HIGHLIGHT : '')

function FieldLabel({ id, label, labelExtra }: { id: string } & FieldProps) {
  return (
    <label htmlFor={id} className="mb-1 flex items-center gap-2 text-sm font-medium text-neutral-700">
      {label}
      {labelExtra}
    </label>
  )
}

export function TextField({
  label,
  hint,
  labelExtra,
  highlight,
  ...props
}: FieldProps & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId()
  return (
    <div>
      <FieldLabel id={id} label={label} labelExtra={labelExtra} />
      <input id={id} className={control(highlight)} {...props} />
      {hint && <p className="mt-1 text-xs text-neutral-500">{hint}</p>}
    </div>
  )
}

export function TextAreaField({
  label,
  hint,
  labelExtra,
  highlight,
  ...props
}: FieldProps & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const id = useId()
  return (
    <div>
      <FieldLabel id={id} label={label} labelExtra={labelExtra} />
      <textarea id={id} rows={3} className={control(highlight)} {...props} />
      {hint && <p className="mt-1 text-xs text-neutral-500">{hint}</p>}
    </div>
  )
}

export function SelectField({
  label,
  hint,
  labelExtra,
  highlight,
  children,
  ...props
}: FieldProps & SelectHTMLAttributes<HTMLSelectElement>) {
  const id = useId()
  return (
    <div>
      <FieldLabel id={id} label={label} labelExtra={labelExtra} />
      <select id={id} className={control(highlight)} {...props}>
        {children}
      </select>
      {hint && <p className="mt-1 text-xs text-neutral-500">{hint}</p>}
    </div>
  )
}

type ButtonVariant = 'primary' | 'secondary' | 'danger'

const BUTTON_VARIANTS: Record<ButtonVariant, string> = {
  primary: 'bg-primary-800 text-white hover:bg-primary-900',
  secondary: 'border border-neutral-300 bg-white text-neutral-700 hover:bg-neutral-50',
  danger: 'bg-danger-600 text-white hover:bg-danger-700',
}

export function Button({
  variant = 'primary',
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant }) {
  return (
    <button
      type="button"
      className={`inline-flex items-center justify-center rounded-lg px-4 py-2.5 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${BUTTON_VARIANTS[variant]} ${className}`}
      {...props}
    />
  )
}

export function ErrorNote({ children }: { children: ReactNode }) {
  if (!children) return null
  return (
    <p role="alert" className="rounded-lg bg-danger-50 px-3 py-2 text-sm text-danger-700">
      {children}
    </p>
  )
}

interface ModalProps {
  title: string
  onClose: () => void
  children: ReactNode
}

/** Full-width sheet on phones, centred dialog on larger screens. */
export function Modal({ title, onClose, children }: ModalProps) {
  const titleId = useId()
  const { tr } = useTr()

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && onClose()
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-4">
      <div className="absolute inset-0 bg-neutral-900/50" onClick={onClose} aria-hidden="true" />
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="relative max-h-[90vh] w-full overflow-y-auto rounded-t-2xl bg-white p-5 shadow-xl sm:max-w-md sm:rounded-2xl"
      >
        <div className="mb-4 flex items-center justify-between">
          <h2 id={titleId} className="text-lg font-semibold text-neutral-900">
            {title}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="-me-2 rounded-md p-2 text-neutral-500 hover:bg-neutral-100"
            aria-label={tr('Close')}
          >
            <CloseIcon />
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}

/**
 * Says so when a list shows only part of what there is (the API returns one
 * capped page): otherwise the missing rows would simply not be there.
 */
export function PartialList({ page }: { page?: { items: unknown[]; total: number } }) {
  const { tr } = useTr()
  if (!page || page.total <= page.items.length) return null
  return (
    <p role="status" className="mb-3 rounded-lg bg-info-50 px-3 py-2 text-sm text-info-700">
      {tr('Showing the first {shown} of {total}. Narrow the search or the filters to see the rest.', {
        shown: page.items.length,
        total: page.total,
      })}
    </p>
  )
}
