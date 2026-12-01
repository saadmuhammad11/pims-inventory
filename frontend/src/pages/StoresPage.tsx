import { type FormEvent, useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, SelectField, TextAreaField, TextField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { ActiveBadge, ConfirmDialog, EmptyState, FormActions, LINK, fill } from '@/features/reference/adminUi'
import { useDepartments } from '@/features/reference/api'
import {
  PRICE_CONTROL_LABEL,
  type PriceControl,
  type StoreMaterial,
  useCreateStoreMaterial,
  useStoreMaterials,
  useStoreSummary,
  useUpdateStoreMaterial,
} from '@/features/stores/api'
import { errorMessages } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

const PAGE_SIZE = 50

type Dialog =
  | { kind: 'create' }
  | { kind: 'edit' | 'toggle'; material: StoreMaterial }

function MaterialForm({
  material,
  defaultDepartmentId,
  onClose,
}: {
  material?: StoreMaterial
  defaultDepartmentId: number | null
  onClose: () => void
}) {
  const { user, can } = useAuth()
  const { tr } = useTr()
  const create = useCreateStoreMaterial()
  const update = useUpdateStoreMaterial()
  const mutation = material ? update : create
  const allStores = can('inventory:view_all')
  const { data: departments } = useDepartments()
  const [departmentId, setDepartmentId] = useState(
    String(defaultDepartmentId ?? (allStores ? '' : (user?.department?.id ?? ''))),
  )
  const [name, setName] = useState(material?.name ?? '')
  const [code, setCode] = useState(material?.code ?? '')
  const [materialType, setMaterialType] = useState(material?.material_type ?? '')
  const [materialGroup, setMaterialGroup] = useState(material?.material_group ?? '')
  const [unit, setUnit] = useState(material?.unit ?? '')
  const [priceControl, setPriceControl] = useState<string>(material?.price_control ?? '')
  const [notes, setNotes] = useState(material?.notes ?? '')

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const body = {
      name,
      code: code.trim() || null,
      material_type: materialType.trim() || null,
      material_group: materialGroup.trim() || null,
      unit: unit.trim() || null,
      price_control: (priceControl || null) as PriceControl | null,
      notes: notes.trim() || null,
    }
    if (material) update.mutate({ id: material.id, ...body }, { onSuccess: onClose })
    else create.mutate({ department_id: Number(departmentId), ...body }, { onSuccess: onClose })
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      {!material && allStores && (
        <SelectField
          label={tr('Store *')}
          required
          value={departmentId}
          onChange={(e) => setDepartmentId(e.target.value)}
        >
          <option value="">{tr('Choose a store')}</option>
          {departments?.map((department) => (
            <option key={department.id} value={department.id}>
              {department.name}
            </option>
          ))}
        </SelectField>
      )}
      <TextField
        label={tr('Name *')}
        required
        maxLength={300}
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <TextField
        label={tr('Code')}
        maxLength={100}
        hint={tr('The store’s own or SAP material code, if any.')}
        value={code}
        onChange={(e) => setCode(e.target.value)}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          label={tr('Material group')}
          maxLength={100}
          value={materialGroup}
          onChange={(e) => setMaterialGroup(e.target.value)}
        />
        <TextField
          label={tr('Material type')}
          maxLength={100}
          hint={tr('e.g. Trading Goods, Spare Part')}
          value={materialType}
          onChange={(e) => setMaterialType(e.target.value)}
        />
        <TextField
          label={tr('Unit')}
          maxLength={100}
          hint={tr('e.g. pcs, box, kg')}
          value={unit}
          onChange={(e) => setUnit(e.target.value)}
        />
        <SelectField
          label={tr('Price control')}
          value={priceControl}
          onChange={(e) => setPriceControl(e.target.value)}
        >
          <option value="">{tr('Not set')}</option>
          <option value="moving_average">{tr(PRICE_CONTROL_LABEL.moving_average)}</option>
          <option value="standard">{tr(PRICE_CONTROL_LABEL.standard)}</option>
        </SelectField>
      </div>
      <TextAreaField
        label={tr('Notes')}
        maxLength={2000}
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
      />
      <ErrorNote>
        {mutation.isError && errorMessages(mutation.error).join(' ')}
      </ErrorNote>
      <FormActions
        onCancel={onClose}
        submitLabel={material ? tr('Save changes') : tr('Add material')}
        pending={mutation.isPending}
      />
    </form>
  )
}

export function StoresPage() {
  const { can } = useAuth()
  const { tr } = useTr()
  const summary = useStoreSummary()
  const [departmentId, setDepartmentId] = useState<number | null>(null)
  const [group, setGroup] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [showRetired, setShowRetired] = useState(false)
  const [page, setPage] = useState(0)
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const toggle = useUpdateStoreMaterial()
  const close = () => setDialog(null)

  const stores = summary.data ?? []
  const onlyStore = stores.length === 1 ? stores[0] : null
  const store = stores.find((s) => s.department_id === departmentId) ?? onlyStore
  const groups = store ? Object.keys(store.groups) : []
  const materials = useStoreMaterials({
    department_id: store?.department_id ?? null,
    q: search,
    material_group: group && group !== 'Not grouped' ? group : null,
    ungrouped: group === 'Not grouped',
    include_inactive: showRetired,
    limit: PAGE_SIZE,
    offset: page * PAGE_SIZE,
  })
  const rows = materials.data?.items ?? []
  const pages = materials.data ? Math.ceil(materials.data.total / PAGE_SIZE) : 0
  const reset = () => setPage(0)

  return (
    <>
      <PageHeader
        title={tr('Store catalogue')}
        description={tr(
          'The materials each store keeps - consumables, spare parts, stationery. These are not assets: they have no asset ID or sticker.',
        )}
      />

      {stores.length > 1 && (
        <div className="mb-4 sm:w-80">
          <SelectField
            label={tr('Store')}
            value={departmentId ?? ''}
            onChange={(e) => {
              setDepartmentId(e.target.value ? Number(e.target.value) : null)
              setGroup(null)
              reset()
            }}
          >
            <option value="">{tr('All stores')}</option>
            {stores.map((s) => (
              <option key={s.department_id} value={s.department_id}>
                {tr('{store} ({count})', { store: s.department_name, count: s.materials })}
              </option>
            ))}
          </SelectField>
        </div>
      )}
      {onlyStore && <p className="mb-4 text-sm font-medium text-neutral-800">{onlyStore.department_name}</p>}

      {groups.length > 1 && (
        <div className="mb-4 flex flex-wrap gap-2" role="tablist" aria-label={tr('Material group')}>
          {[null, ...groups].map((name) => (
            <button
              key={name ?? 'all'}
              type="button"
              role="tab"
              aria-selected={group === name}
              onClick={() => {
                setGroup(name)
                reset()
              }}
              className={`rounded-full px-3 py-1.5 text-sm font-medium ${
                group === name
                  ? 'bg-secondary-600 text-white'
                  : 'bg-neutral-100 text-neutral-700 hover:bg-neutral-200'
              }`}
            >
              {name === null ? tr('All groups') : name === 'Not grouped' ? tr('Not grouped') : name}
              {name !== null && store && <span className="ms-1 opacity-75">{store.groups[name]}</span>}
            </button>
          ))}
        </div>
      )}

      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <div className="sm:w-72">
            <TextField
              label={tr('Search')}
              type="search"
              placeholder={tr('Name or code')}
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
                reset()
              }}
            />
          </div>
          <label className="flex items-center gap-2 pb-2.5 text-sm text-neutral-700">
            <input
              type="checkbox"
              checked={showRetired}
              onChange={(e) => {
                setShowRetired(e.target.checked)
                reset()
              }}
              className="size-4 accent-secondary-600"
            />
            {tr('Show retired')}
          </label>
        </div>
        {can('stores:manage') && (
          <Button className="w-full sm:w-auto" onClick={() => setDialog({ kind: 'create' })}>
            {tr('Add material')}
          </Button>
        )}
      </div>

      {(summary.isError || materials.isError) && (
        <ErrorNote>{errorMessages(summary.error ?? materials.error).join(' ')}</ErrorNote>
      )}
      {materials.isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {materials.data && rows.length === 0 && (
        <EmptyState>{tr('No materials found.')}</EmptyState>
      )}
      {materials.data && materials.data.total > 0 && (
        <p className="mb-2 text-xs text-neutral-500">
          {tr('{total} materials', { total: materials.data.total })}
        </p>
      )}

      {rows.length > 0 && (
        <>
          {/* Phones: one card per material. */}
          <ul className="space-y-2 md:hidden">
            {rows.map((m) => (
              <li
                key={m.id}
                className={`rounded-xl border border-neutral-200 p-3 ${m.is_active ? 'bg-white' : 'bg-neutral-100/70'}`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0 font-medium break-words text-neutral-900">{m.name}</div>
                  <ActiveBadge active={m.is_active} off="Retired" />
                </div>
                <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-neutral-600">
                  {m.code && <span className="font-mono">{m.code}</span>}
                  {m.material_group && <span>{m.material_group}</span>}
                  {m.material_type && <span>{m.material_type}</span>}
                  {m.unit && <span>{tr('Unit: {unit}', { unit: m.unit })}</span>}
                  {m.price_control && <span>{tr(PRICE_CONTROL_LABEL[m.price_control])}</span>}
                  {!store && <span>{m.department_name}</span>}
                </div>
                {m.can_edit && <RowActions material={m} onOpen={setDialog} />}
              </li>
            ))}
          </ul>

          {/* Wider screens: a table. */}
          <div className="hidden overflow-x-auto rounded-xl border border-neutral-200 bg-white md:block">
            <table className="w-full text-start text-sm">
              <thead className="bg-neutral-50 text-xs text-neutral-600">
                <tr>
                  <th className="px-3 py-2 text-start font-medium">{tr('Name')}</th>
                  {!store && <th className="px-3 py-2 text-start font-medium">{tr('Store')}</th>}
                  <th className="px-3 py-2 text-start font-medium">{tr('Group')}</th>
                  <th className="px-3 py-2 text-start font-medium">{tr('Type')}</th>
                  <th className="px-3 py-2 text-start font-medium">{tr('Unit')}</th>
                  <th className="px-3 py-2 text-start font-medium">{tr('Price control')}</th>
                  <th className="px-3 py-2 text-start font-medium">{tr('Status')}</th>
                  <th className="px-3 py-2" />
                </tr>
              </thead>
              <tbody className="divide-y divide-neutral-100">
                {rows.map((m) => (
                  <tr key={m.id} className={m.is_active ? '' : 'bg-neutral-50 text-neutral-500'}>
                    <td className="max-w-md px-3 py-2 break-words text-neutral-900">
                      {m.name}
                      {m.code && <span className="ms-2 font-mono text-xs text-neutral-500">{m.code}</span>}
                    </td>
                    {!store && <td className="px-3 py-2">{m.department_name}</td>}
                    <td className="px-3 py-2">{m.material_group ?? '-'}</td>
                    <td className="px-3 py-2">{m.material_type ?? '-'}</td>
                    <td className="px-3 py-2">{m.unit ?? '-'}</td>
                    <td className="px-3 py-2">
                      {m.price_control ? tr(PRICE_CONTROL_LABEL[m.price_control]) : '-'}
                    </td>
                    <td className="px-3 py-2">
                      <ActiveBadge active={m.is_active} off="Retired" />
                    </td>
                    <td className="px-3 py-2 text-end whitespace-nowrap">
                      {m.can_edit && <RowActions material={m} onOpen={setDialog} />}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {pages > 1 && (
        <div className="mt-4 flex items-center justify-between text-sm text-neutral-600">
          <Button variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>
            {tr('Previous')}
          </Button>
          <span>{tr('Page {page} of {pages}', { page: page + 1, pages })}</span>
          <Button variant="secondary" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>
            {tr('Next')}
          </Button>
        </div>
      )}

      {dialog?.kind === 'create' && (
        <Modal title={tr('Add material')} onClose={close}>
          <MaterialForm defaultDepartmentId={store?.department_id ?? null} onClose={close} />
        </Modal>
      )}
      {dialog?.kind === 'edit' && (
        <Modal title={tr('Edit material')} onClose={close}>
          <MaterialForm material={dialog.material} defaultDepartmentId={null} onClose={close} />
        </Modal>
      )}
      {dialog?.kind === 'toggle' && (
        <ConfirmDialog
          title={dialog.material.is_active ? tr('Retire material') : tr('Bring back material')}
          submitLabel={dialog.material.is_active ? tr('Retire') : tr('Bring back')}
          danger={dialog.material.is_active}
          mutation={toggle}
          onClose={close}
          onConfirm={() =>
            toggle.mutate(
              { id: dialog.material.id, is_active: !dialog.material.is_active },
              { onSuccess: close },
            )
          }
        >
          <p>
            {fill(
              dialog.material.is_active
                ? tr('{name} will be hidden from the catalogue. Nothing is deleted.')
                : tr('{name} will be listed in the catalogue again.'),
              { name: <strong>{dialog.material.name}</strong> },
            )}
          </p>
        </ConfirmDialog>
      )}
    </>
  )
}

function RowActions({
  material,
  onOpen,
}: {
  material: StoreMaterial
  onOpen: (dialog: Dialog) => void
}) {
  const { tr } = useTr()
  return (
    <span className="mt-2 inline-flex gap-4 md:mt-0">
      <button type="button" className={LINK} onClick={() => onOpen({ kind: 'edit', material })}>
        {tr('Edit')}
      </button>
      <button type="button" className={LINK} onClick={() => onOpen({ kind: 'toggle', material })}>
        {material.is_active ? tr('Retire') : tr('Bring back')}
      </button>
    </span>
  )
}
