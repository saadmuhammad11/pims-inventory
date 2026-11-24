import type { ReactNode } from 'react'

import { SelectField, TextField } from '@/components/ui'
import type { CategoryField } from '@/features/reference/api'
import { useTr } from '@/lib/i18n/tr'

interface CustomFieldInputProps {
  field: CategoryField
  value: string | boolean | undefined
  onChange: (value: string | boolean) => void
  labelExtra?: ReactNode
  highlight?: boolean
}

/** Renders one admin-defined category field according to its type. */
export function CustomFieldInput({
  field,
  value,
  onChange,
  labelExtra,
  highlight,
}: CustomFieldInputProps) {
  const { tr } = useTr()
  const label = field.is_required ? `${field.label} *` : field.label
  const text = typeof value === 'string' ? value : ''
  const hint = field.help_text ?? undefined

  switch (field.field_type) {
    case 'boolean':
      return (
        <div>
          <label className="flex min-h-11 items-center gap-3 text-sm font-medium text-neutral-700">
            <input
              type="checkbox"
              className="size-5 rounded border-neutral-300 accent-secondary-600"
              checked={value === true}
              onChange={(e) => onChange(e.target.checked)}
            />
            {field.label}
            {labelExtra}
          </label>
          {hint && <p className="text-xs text-neutral-500">{hint}</p>}
        </div>
      )
    case 'select':
      return (
        <SelectField
          label={label}
          labelExtra={labelExtra}
          hint={hint}
          highlight={highlight}
          value={text}
          onChange={(e) => onChange(e.target.value)}
        >
          <option value="">{tr('Select…')}</option>
          {field.options?.map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </SelectField>
      )
    case 'number':
      return (
        <TextField
          label={label}
          labelExtra={labelExtra}
          hint={hint}
          highlight={highlight}
          type="number"
          step="any"
          inputMode="decimal"
          value={text}
          onChange={(e) => onChange(e.target.value)}
        />
      )
    case 'date':
      return (
        <TextField
          label={label}
          labelExtra={labelExtra}
          hint={hint}
          highlight={highlight}
          type="date"
          value={text}
          onChange={(e) => onChange(e.target.value)}
        />
      )
    default:
      return (
        <TextField
          label={label}
          labelExtra={labelExtra}
          hint={hint}
          highlight={highlight}
          value={text}
          onChange={(e) => onChange(e.target.value)}
        />
      )
  }
}
