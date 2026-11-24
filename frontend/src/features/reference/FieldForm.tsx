import { type FormEvent, type ReactNode, useState } from 'react'

import { ErrorNote, SelectField, TextAreaField, TextField } from '@/components/ui'
import { CustomFieldInput } from '@/features/items/CustomFieldInput'
import { FormActions } from '@/features/reference/adminUi'
import {
  type CategoryField,
  type FieldType,
  useCreateField,
  useFieldUsage,
  useUpdateField,
} from '@/features/reference/api'
import { FIELD_KEY_PATTERN, keyFromLabel, parseOptions } from '@/features/reference/fieldKey'
import { errorMessages } from '@/lib/api/client'
import { msg, useTr } from '@/lib/i18n/tr'

/** English; show with `tr(FIELD_TYPE_LABELS[type])`. */
export const FIELD_TYPE_LABELS: Record<FieldType, string> = {
  text: msg('Text'),
  number: msg('Number'),
  date: msg('Date'),
  select: msg('Choice from a list'),
  boolean: msg('Yes / No'),
}

export function Check({
  label,
  hint,
  checked,
  onChange,
}: {
  label: ReactNode
  hint?: string
  checked: boolean
  onChange: (checked: boolean) => void
}) {
  return (
    <label className="flex items-start gap-3 py-1 text-sm text-neutral-700">
      <input
        type="checkbox"
        className="mt-0.5 size-5 shrink-0 rounded border-neutral-300 accent-secondary-600"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>
        <span className="font-medium">{label}</span>
        {hint && <span className="block text-xs text-neutral-500">{hint}</span>}
      </span>
    </label>
  )
}

/** Add a field to a category, or edit one (pass `field`). */
export function FieldForm({
  categoryId,
  field,
  onClose,
}: {
  categoryId: number
  field?: CategoryField
  onClose: () => void
}) {
  const create = useCreateField(categoryId)
  const update = useUpdateField()
  const mutation = field ? update : create
  const usage = useFieldUsage(field?.id ?? null)
  const { tr } = useTr()

  const [label, setLabel] = useState(field?.label ?? '')
  // Follows the label until the admin types a key of their own.
  const [customKey, setCustomKey] = useState<string | null>(null)
  const [type, setType] = useState<FieldType>(field?.field_type ?? 'text')
  const [optionsText, setOptionsText] = useState((field?.options ?? []).join('\n'))
  const [required, setRequired] = useState(field?.is_required ?? false)
  const [aiExtractable, setAiExtractable] = useState(field?.ai_extractable ?? false)
  const [helpText, setHelpText] = useState(field?.help_text ?? '')
  const [confirmed, setConfirmed] = useState(false)
  const [previewValue, setPreviewValue] = useState<string | boolean | undefined>(undefined)

  const options = type === 'select' ? parseOptions(optionsText) : null
  const key = field?.key ?? customKey ?? keyFromLabel(label)

  // The safety rule: changing the type, or taking away choices, when items
  // already hold values. The server enforces it; this explains it up front.
  const typeChanged = field !== undefined && type !== field.field_type
  const removedOptions =
    field?.field_type === 'select' && type === 'select'
      ? (field.options ?? []).filter((option) => !options?.includes(option))
      : []
  const risky = typeChanged || removedOptions.length > 0
  const affected = usage.data?.items_with_value ?? 0
  const needsConfirmation = risky && affected > 0
  // Until the count is known, a risky change cannot be submitted.
  const blocked = risky && (usage.isPending || (needsConfirmation && !confirmed))

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const body = {
      label,
      field_type: type,
      options,
      is_required: required,
      ai_extractable: aiExtractable,
      help_text: helpText.trim() || null,
    }
    if (field) {
      update.mutate(
        { id: field.id, ...body, ...(needsConfirmation ? { confirm_conversion: true } : {}) },
        { onSuccess: onClose },
      )
    } else {
      // Without a custom key the server generates one (and keeps it unique).
      create.mutate({ ...body, ...(customKey ? { key: customKey } : {}) }, { onSuccess: onClose })
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <TextField
        label={tr('Label *')}
        required
        maxLength={120}
        placeholder={tr('e.g. Screen size (inches)')}
        value={label}
        onChange={(e) => setLabel(e.target.value)}
      />
      <TextField
        label={tr('Key')}
        disabled={field !== undefined}
        pattern={FIELD_KEY_PATTERN}
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
        hint={
          field
            ? tr('The name this value is stored under. It can never change.')
            : tr(
                'Made from the label. The name the value is stored under - permanent once the field is created.',
              )
        }
        value={key}
        onChange={(e) => setCustomKey(e.target.value || null)}
      />
      <SelectField
        label={tr('Type')}
        value={type}
        onChange={(e) => {
          setType(e.target.value as FieldType)
          setConfirmed(false)
          setPreviewValue(undefined)
        }}
      >
        {(Object.keys(FIELD_TYPE_LABELS) as FieldType[]).map((option) => (
          <option key={option} value={option}>
            {tr(FIELD_TYPE_LABELS[option])}
          </option>
        ))}
      </SelectField>
      {type === 'select' && (
        <TextAreaField
          label={tr('Choices *')}
          required
          rows={4}
          hint={tr('One per line.')}
          placeholder={'Petrol\nDiesel\nCNG'}
          value={optionsText}
          onChange={(e) => {
            setOptionsText(e.target.value)
            setConfirmed(false)
          }}
        />
      )}
      <TextField
        label={tr('Help text')}
        maxLength={500}
        hint={tr('Shown under the input, and given to the AI as guidance.')}
        placeholder={tr('e.g. Diagonal, in inches')}
        value={helpText}
        onChange={(e) => setHelpText(e.target.value)}
      />
      <div>
        <Check label={tr('Required')} checked={required} onChange={setRequired} />
        <Check
          label={tr('AI may fill this in from photos')}
          hint={tr('Staff still check every value before saving.')}
          checked={aiExtractable}
          onChange={setAiExtractable}
        />
      </div>

      {risky && usage.isError && (
        <ErrorNote>
          {tr('Could not check how many items use this field. Close and try again.')}
        </ErrorNote>
      )}
      {needsConfirmation && (
        <div className="space-y-2 rounded-lg border border-warning-300 bg-warning-50 p-3 text-sm text-warning-900">
          <p className="font-semibold">
            {affected === 1
              ? tr('1 item already has a value for this field.')
              : tr('{count} items already have a value for this field.', { count: affected })}
          </p>
          <p>
            {typeChanged
              ? tr('Their values will be converted from {from} to {to}.', {
                  from: tr(FIELD_TYPE_LABELS[field.field_type]),
                  to: tr(FIELD_TYPE_LABELS[type]),
                })
              : tr('Removing {choices} is only possible if no item uses it.', {
                  choices: removedOptions.map((o) => `“${o}”`).join(', '),
                })}{' '}
            {tr('If even one value does not fit, nothing is changed and you will be told which.')}
          </p>
          {usage.data && usage.data.values.length > 0 && (
            <p className="break-words">
              {tr('Most common now:')}{' '}
              {usage.data.values
                .slice(0, 5)
                .map(({ value, items }) => `${String(value)} (${items})`)
                .join(', ')}
            </p>
          )}
          <Check
            label={
              affected === 1
                ? tr('Yes, update the 1 item')
                : tr('Yes, update the {count} items', { count: affected })
            }
            checked={confirmed}
            onChange={setConfirmed}
          />
        </div>
      )}

      <div className="rounded-lg bg-neutral-100 p-3">
        <div className="mb-2 text-xs font-semibold tracking-wide text-neutral-500 uppercase">
          {tr('Preview')}
        </div>
        <CustomFieldInput
          field={{
            id: field?.id ?? 0,
            key,
            label: label.trim() || tr('Label'),
            field_type: type,
            options,
            is_required: required,
            ai_extractable: aiExtractable,
            help_text: helpText.trim() || null,
            display_order: 0,
            is_active: true,
          }}
          value={previewValue}
          onChange={setPreviewValue}
        />
      </div>

      {mutation.isError && (
        <ErrorNote>
          {errorMessages(mutation.error).map((message) => (
            <span key={message} className="block">
              {message}
            </span>
          ))}
        </ErrorNote>
      )}
      <FormActions
        onCancel={onClose}
        submitLabel={field ? tr('Save changes') : tr('Add field')}
        pending={mutation.isPending}
        disabled={blocked}
      />
    </form>
  )
}
