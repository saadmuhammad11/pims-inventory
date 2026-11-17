import { useState } from 'react'

import { CustomFieldInput } from '@/features/items/CustomFieldInput'
import type { CategoryField } from '@/features/reference/api'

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

  return (
    <section aria-label="Form preview" className="rounded-xl border border-slate-200 bg-slate-100 p-4">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-slate-900">Add Item form preview</h2>
        <div className="inline-flex rounded-lg border border-slate-300 bg-white p-0.5" role="group">
          {(['phone', 'wide'] as const).map((option) => (
            <button
              key={option}
              type="button"
              aria-pressed={width === option}
              onClick={() => setWidth(option)}
              className={`rounded-md px-3 py-1.5 text-xs font-medium capitalize ${
                width === option ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100'
              }`}
            >
              {option === 'phone' ? 'Phone' : 'Computer'}
            </button>
          ))}
        </div>
      </div>

      <div className={`mx-auto space-y-3 ${width === 'phone' ? 'max-w-[22.5rem]' : ''}`}>
        <div className="rounded-xl border border-dashed border-slate-300 px-4 py-3 text-xs text-slate-500">
          Photos and the standard details (name, manufacturer, model, serial number, description)
          come first for every category.
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5">
          <h3 className="mb-3 text-sm font-semibold text-slate-900">{categoryName} details</h3>
          {shown.length === 0 ? (
            <p className="text-sm text-slate-500">
              No extra fields. Staff will be asked only for the standard details.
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

        <div className="rounded-xl border border-dashed border-slate-300 px-4 py-3 text-xs text-slate-500">
          Then: department and location, status and condition, purchase and warranty.
        </div>
      </div>
      <p className="mt-3 text-center text-xs text-slate-500">
        Try it out - nothing typed here is saved.
      </p>
    </section>
  )
}
