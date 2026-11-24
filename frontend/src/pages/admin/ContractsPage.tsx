import { type FormEvent, useState } from 'react'
import { Link, useNavigate } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, SelectField, TextAreaField, TextField } from '@/components/ui'
import {
  CONTRACT_STATUS_LABELS,
  CONTRACT_STATUS_STYLE,
  CONTRACT_TYPE_LABELS,
  type Contract,
  type ContractInput,
  type ContractStatus,
  type ContractType,
  useContracts,
  useCreateContract,
  useUpdateContract,
} from '@/features/contracts/api'
import { formatDate, formatMoney } from '@/features/items/format'
import { Actions } from '@/features/lifecycle/dialogs'
import { Check } from '@/features/reference/FieldForm'
import { useParamState } from '@/features/reports/planningUi'
import { errorMessage } from '@/lib/api/client'
import { msg, useTr } from '@/lib/i18n/tr'

const FILTERS: [string, string][] = [
  ['', msg('All')],
  ['active', msg('Active')],
  ['expiring', msg('Ending soon')],
  ['expired', msg('Ended')],
  ['cancelled', msg('Cancelled')],
]

export function ContractStatusPill({ status }: { status: ContractStatus }) {
  const { tr } = useTr()
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${CONTRACT_STATUS_STYLE[status]}`}>
      {tr(CONTRACT_STATUS_LABELS[status])}
    </span>
  )
}

/** Add a contract (no `contract`) or edit one. */
export function ContractForm({ contract, onClose }: { contract?: Contract; onClose: () => void }) {
  const { tr, language } = useTr()
  const navigate = useNavigate()
  const create = useCreateContract()
  const update = useUpdateContract(contract?.id ?? 0)
  const mutation = contract ? update : create
  const [form, setForm] = useState({
    vendor: contract?.vendor ?? '',
    contract_type: (contract?.contract_type ?? 'amc') as ContractType,
    reference: contract?.reference ?? '',
    start_date: contract?.start_date ?? '',
    end_date: contract?.end_date ?? '',
    cost: contract?.cost ?? '',
    response_days: contract?.response_days?.toString() ?? '',
    uptime_percent: contract?.uptime_percent ?? '',
    pm_included: contract?.pm_included ?? false,
    notes: contract?.notes ?? '',
  })
  const set = (key: keyof typeof form) => (value: string | boolean) =>
    setForm({ ...form, [key]: value })

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    const body: ContractInput = {
      vendor: form.vendor,
      contract_type: form.contract_type,
      reference: form.reference.trim() || null,
      start_date: form.start_date,
      end_date: form.end_date,
      cost: form.cost || null,
      response_days: form.response_days ? Number(form.response_days) : null,
      uptime_percent: form.uptime_percent || null,
      pm_included: form.pm_included,
      notes: form.notes.trim() || null,
    }
    if (contract) update.mutate(body, { onSuccess: onClose })
    else
      create.mutate(
        { ...body, item_ids: [] },
        { onSuccess: (saved) => void navigate(`/admin/contracts/${saved.id}`) },
      )
  }

  return (
    <form onSubmit={onSubmit} className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField
          label={tr('Vendor company *')}
          required
          minLength={2}
          maxLength={200}
          value={form.vendor}
          onChange={(e) => set('vendor')(e.target.value)}
        />
        <SelectField
          label={tr('Type *')}
          value={form.contract_type}
          onChange={(e) => set('contract_type')(e.target.value)}
        >
          {(Object.keys(CONTRACT_TYPE_LABELS) as ContractType[]).map((type) => (
            <option key={type} value={type}>
              {tr(CONTRACT_TYPE_LABELS[type])}
            </option>
          ))}
        </SelectField>
        <TextField
          label={tr('Starts *')}
          type="date"
          required
          value={form.start_date}
          onChange={(e) => set('start_date')(e.target.value)}
        />
        <TextField
          label={tr('Ends *')}
          type="date"
          required
          min={form.start_date || undefined}
          value={form.end_date}
          onChange={(e) => set('end_date')(e.target.value)}
        />
        <TextField
          label={tr('Contract / PO number')}
          maxLength={200}
          value={form.reference}
          onChange={(e) => set('reference')(e.target.value)}
        />
        <TextField
          label={tr('Cost (PKR)')}
          type="number"
          min="0"
          step="0.01"
          inputMode="decimal"
          value={form.cost}
          onChange={(e) => set('cost')(e.target.value)}
        />
      </div>
      <fieldset className="space-y-3 rounded-lg border border-neutral-200 p-3">
        <legend className="px-1 text-sm font-medium text-neutral-800">
          {tr('What the vendor promises')}
        </legend>
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField
            label={tr('Comes within (days)')}
            type="number"
            min={0}
            max={365}
            inputMode="numeric"
            value={form.response_days}
            onChange={(e) => set('response_days')(e.target.value)}
            hint={tr('After being called.')}
          />
          <TextField
            label={tr('Uptime (%)')}
            type="number"
            min={0}
            max={100}
            step="0.01"
            inputMode="decimal"
            value={form.uptime_percent}
            onChange={(e) => set('uptime_percent')(e.target.value)}
            hint={tr('Share of the time each machine must be working.')}
          />
        </div>
        <Check
          label={tr('Planned maintenance visits included')}
          checked={form.pm_included}
          onChange={set('pm_included')}
        />
      </fieldset>
      <TextAreaField
        label={tr('Notes')}
        maxLength={2000}
        value={form.notes}
        onChange={(e) => set('notes')(e.target.value)}
      />
      <ErrorNote>{mutation.isError && errorMessage(mutation.error, undefined, language)}</ErrorNote>
      <Actions
        onClose={onClose}
        label={contract ? tr('Save changes') : tr('Add contract')}
        pending={mutation.isPending}
      />
    </form>
  )
}

export function ContractsPage() {
  const { tr, locale } = useTr()
  const [params, set] = useParamState()
  const [adding, setAdding] = useState(false)
  const status = params.get('status') ?? ''
  const contracts = useContracts({ status: status || undefined, q: params.get('q') || undefined })

  return (
    <>
      <PageHeader
        title={tr('Service contracts')}
        description={tr(
          'AMC, CMC and warranties: what each covers, what the vendor promised, and whether it kept its promise.',
        )}
      />
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="flex flex-wrap gap-2">
          {FILTERS.map(([value, label]) => (
            <button
              key={value}
              type="button"
              aria-pressed={status === value}
              onClick={() => set('status', value)}
              className={`rounded-full border px-3 py-1.5 text-sm ${
                status === value
                  ? 'border-secondary-600 bg-secondary-50 text-secondary-800'
                  : 'border-neutral-300 bg-white text-neutral-700'
              }`}
            >
              {tr(label)}
            </button>
          ))}
        </div>
        <Button onClick={() => setAdding(true)}>{tr('Add contract')}</Button>
      </div>
      <div className="mb-4 max-w-sm">
        <TextField
          label={tr('Search vendor')}
          value={params.get('q') ?? ''}
          onChange={(e) => set('q', e.target.value)}
        />
      </div>

      {contracts.isError && <ErrorNote>{errorMessage(contracts.error)}</ErrorNote>}
      {contracts.data?.items.length === 0 && (
        <p className="rounded-xl border border-dashed border-neutral-300 bg-white p-6 text-center text-sm text-neutral-600">
          {tr('No contracts here yet.')}
        </p>
      )}
      <ul className="space-y-2">
        {contracts.data?.items.map((contract) => (
          <li key={contract.id} className="rounded-xl border border-neutral-200 bg-white p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Link
                to={`/admin/contracts/${contract.id}`}
                className="font-medium text-primary-700 hover:underline"
              >
                {contract.vendor}
              </Link>
              <ContractStatusPill status={contract.status} />
            </div>
            <div className="mt-0.5 text-sm text-neutral-700">
              {tr(CONTRACT_TYPE_LABELS[contract.contract_type])}
              {contract.reference && ` · ${contract.reference}`} ·{' '}
              {tr('{from} to {to}', {
                from: formatDate(contract.start_date, locale),
                to: formatDate(contract.end_date, locale),
              })}
            </div>
            <div className="text-xs text-neutral-500">
              {contract.item_count === 1
                ? tr('1 item')
                : tr('{count} items', { count: contract.item_count })}
              {contract.cost !== null && ` · ${formatMoney(contract.cost)}`}
              {contract.response_days !== null &&
                ` · ${tr('comes within {days} days', { days: contract.response_days })}`}
              {contract.uptime_percent !== null &&
                ` · ${tr('{percent}% uptime', { percent: Number(contract.uptime_percent) })}`}
            </div>
          </li>
        ))}
      </ul>
      {adding && (
        <Modal title={tr('Add contract')} onClose={() => setAdding(false)}>
          <ContractForm onClose={() => setAdding(false)} />
        </Modal>
      )}
    </>
  )
}
