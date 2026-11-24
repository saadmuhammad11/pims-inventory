import { useState } from 'react'

import { CustomFieldInput } from '@/features/items/CustomFieldInput'
import type { CategoryField } from '@/features/reference/api'
import { useTr } from '@/lib/i18n/tr'

type Width = 'phone' | 'wide'

/**
 * The category's part of the Add Item form, drawn with the same component the
 * real form uses (CustomFieldInput), so what the admin sees is what staff get.
 * The inputs work, but nothing typed here is saved.
 */
export function FormPreview({
  categoryName,
  fields,
}: {
  categoryName: string
  /** In display order; deactivated fields are left out, as they are in the form. */
  fields: CategoryField[]
}) {
  const [width, setWidth] = useState<Width>('phone')
  const [values, setValues] = useState<Record<string, string | boolean>>({})
  const shown = fields.filter((field) => field.is_active)
  const { tr } = useTr()

  return (
    <section
      aria-label={tr('Form preview')}
      className="rounded-xl border border-neutral-200 bg-neutral-100 p-4"
    >
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-neutral-900">{tr('Add Item form preview')}</h2>
        <div className="inline-flex rounded-lg border border-neutral-300 bg-white p-0.5" role="group">
          {(['phone', 'wide'] as const).map((option) => (
            <button
              key={option}
              type="button"
              aria-pressed={width === option}
              onClick={() => setWidth(option)}
              className={`rounded-md px-3 py-1.5 text-xs font-medium capitalize ${
                width === option ? 'bg-neutral-900 text-white' : 'text-neutral-600 hover:bg-neutral-100'
              }`}
            >
              {option === 'phone' ? tr('Phone') : tr('Computer')}
            </button>
          ))}
        </div>
      </div>

      <div className={`mx-auto space-y-3 ${width === 'phone' ? 'max-w-[22.5rem]' : ''}`}>
        <div className="rounded-xl border border-dashed border-neutral-300 px-4 py-3 text-xs text-neutral-500">
          {tr(
            'Photos and the standard details (name, manufacturer, model, serial number, description) come first for every category.',
          )}
        </div>

        <div className="rounded-xl border border-neutral-200 bg-white p-4 sm:p-5">
          <h3 className="mb-3 text-sm font-semibold text-neutral-900">
            {tr('{category} details', { category: categoryName })}
          </h3>
          {shown.length === 0 ? (
            <p className="text-sm text-neutral-500">
              {tr('No extra fields. Staff will be asked only for the standard details.')}
            </p>
          ) : (
            <div className={`grid gap-4 ${width === 'wide' ? 'grid-cols-2' : ''}`}>
              {shown.map((field) => (
                <CustomFieldInput
                  key={field.id}
                  field={field}
                  value={values[field.key]}
                  onChange={(value) => setValues((current) => ({ ...current, [field.key]: value }))}
                />
              ))}
            </div>
          )}
        </div>

        <div className="rounded-xl border border-dashed border-neutral-300 px-4 py-3 text-xs text-neutral-500">
          {tr('Then: department and location, status and condition, purchase and warranty.')}
        </div>
      </div>
      <p className="mt-3 text-center text-xs text-neutral-500">
        {tr('Try it out - nothing typed here is saved.')}
      </p>
    </section>
  )
}
