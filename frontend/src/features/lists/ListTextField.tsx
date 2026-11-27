import { type InputHTMLAttributes, type ReactNode, useId } from 'react'

import { TextField } from '@/components/ui'
import { type ListKind, useListValues } from '@/features/lists/api'

/**
 * A text box that offers a managed list (the browser's own suggestion list,
 * so it works the same by touch and keyboard). Anything else may still be
 * typed - the "Other" choice; the server saves a value it knows in the
 * list's spelling.
 */
export function ListTextField({
  kind,
  categoryId,
  label,
  hint,
  labelExtra,
  highlight,
  ...props
}: {
  kind: ListKind
  categoryId?: number | null
  label: string
  hint?: string
  labelExtra?: ReactNode
  highlight?: boolean
} & InputHTMLAttributes<HTMLInputElement>) {
  const listId = useId()
  const { data } = useListValues(kind, categoryId)
  return (
    <>
      <TextField
        label={label}
        hint={hint}
        labelExtra={labelExtra}
        highlight={highlight}
        list={listId}
        autoComplete="off"
        {...props}
      />
      <datalist id={listId}>
        {data?.map((entry) => (
          <option key={entry.id} value={entry.value} />
        ))}
      </datalist>
    </>
  )
}
