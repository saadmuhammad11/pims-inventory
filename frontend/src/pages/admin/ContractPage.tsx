import { useState } from 'react'
import { Link, useParams } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, Modal, TextField } from '@/components/ui'
import {
  CONTRACT_TYPE_LABELS,
  useContract,
  useContractItems,
  useUpdateContract,
} from '@/features/contracts/api'
import { useItems } from '@/features/items/api'
import { formatDate, formatMoney } from '@/features/items/format'
import { TD, TH, Tile } from '@/features/reports/planningUi'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'
import { ContractForm, ContractStatusPill } from '@/pages/admin/ContractsPage'

function AddItems({ contractId, onClose }: { contractId: number; onClose: () => void }) {
  const { tr } = useTr()
  const [q, setQ] = useState('')
  const found = useItems({ q: q.trim() || undefined }, 0)
  const { add } = useContractItems(contractId)
  return (
    <Modal title={tr('Add items to the contract')} onClose={onClose}>
      <div className="space-y-3">
        <TextField
          label={tr('Search by name, asset id or serial number')}
          value={q}
          autoFocus
          onChange={(e) => setQ(e.target.value)}
        />
        <ErrorNote>{add.isError && errorMessage(add.error)}</ErrorNote>
        <ul className="max-h-80 divide-y divide-neutral-100 overflow-y-auto rounded-lg border border-neutral-200">
          {q.trim() &&
            found.data?.items.map((item) => (
              <li key={item.id} className="flex items-center justify-between gap-2 p-2 text-sm">
                <span>
                  <span className="font-medium">{item.name}</span>{' '}
                  <span dir="ltr" className="font-mono text-xs text-neutral-500">
                    {item.asset_id}
                  </span>
                </span>
                <Button
                  variant="secondary"
                  disabled={add.isPending}
                  onClick={() => add.mutate([item.id])}
                >
                  {tr('Add')}
                </Button>
              </li>
            ))}
        </ul>
        <div className="flex justify-end">
          <Button variant="secondary" onClick={onClose}>
            {tr('Done')}
          </Button>
        </div>
      </div>
    </Modal>
  )
}

export function ContractPage() {
  const { tr, locale } = useTr()
  const id = Number(useParams().id)
  const contract = useContract(id)
  const update = useUpdateContract(id)
  const { remove } = useContractItems(id)
  const [editing, setEditing] = useState(false)
  const [adding, setAdding] = useState(false)
  const data = contract.data

  if (contract.isError) return <ErrorNote>{errorMessage(contract.error)}</ErrorNote>
  if (!data) return <p className="text-sm text-neutral-500">{tr('Loading…')}</p>
  const performance = data.performance
  const response = performance?.response

  return (
    <>
      <PageHeader
        title={data.vendor}
        description={`${tr(CONTRACT_TYPE_LABELS[data.contract_type])}${
          data.reference ? ` · ${data.reference}` : ''
        } · ${tr('{from} to {to}', {
          from: formatDate(data.start_date, locale),
          to: formatDate(data.end_date, locale),
        })}`}
      />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <ContractStatusPill status={data.status} />
        <Button variant="secondary" onClick={() => setEditing(true)}>
          {tr('Edit')}
        </Button>
        <Button
          variant="secondary"
          disabled={update.isPending}
          onClick={() => update.mutate({ is_active: !data.is_active })}
        >
          {data.is_active ? tr('Cancel contract') : tr('Reactivate')}
        </Button>
        <Link to="/admin/contracts" className="text-sm font-medium text-primary-600 hover:underline">
          {tr('All contracts')}
        </Link>
      </div>
      <dl className="mb-6 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <dt className="text-neutral-500">{tr('Cost')}</dt>
          <dd>{formatMoney(data.cost)}</dd>
        </div>
        <div>
          <dt className="text-neutral-500">{tr('Comes within')}</dt>
          <dd>
            {data.response_days === null ? '—' : tr('{days} days', { days: data.response_days })}
          </dd>
        </div>
        <div>
          <dt className="text-neutral-500">{tr('Uptime promised')}</dt>
          <dd>{data.uptime_percent === null ? '—' : `${Number(data.uptime_percent)}%`}</dd>
        </div>
        <div>
          <dt className="text-neutral-500">{tr('Planned maintenance')}</dt>
          <dd>{data.pm_included ? tr('Included') : tr('Not included')}</dd>
        </div>
        {data.notes && (
          <div className="sm:col-span-2 lg:col-span-4">
            <dt className="text-neutral-500">{tr('Notes')}</dt>
            <dd className="whitespace-pre-wrap">{data.notes}</dd>
          </div>
        )}
      </dl>

      {performance && response && (
        <section className="mb-6">
          <h2 className="mb-1 text-base font-semibold text-neutral-900">
            {tr('Promises kept?')}
          </h2>
          <p className="mb-3 text-sm text-neutral-600">
            {tr('{from} to {to}, from the repair records of the covered items.', {
              from: formatDate(performance.period_start, locale),
              to: formatDate(performance.period_end, locale),
            })}
          </p>
          <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Tile label={tr('Calls')} value={String(response.calls)} />
            <Tile
              label={tr('Came within the promise')}
              value={data.response_days === null ? '—' : String(response.within_promise)}
            />
            <Tile
              label={tr('Promise broken')}
              value={data.response_days === null ? '—' : String(response.breaches)}
              note={tr('Late, or not come yet and already past the promise')}
            />
            <Tile
              label={tr('Days to come (average / longest)')}
              value={
                response.response_days_average === null
                  ? '—'
                  : `${response.response_days_average.toFixed(1)} / ${response.response_days_longest}`
              }
            />
          </div>
          {performance.uptime.length > 0 && (
            <div className="overflow-x-auto rounded-xl border border-neutral-200 bg-white">
              <table className="min-w-full divide-y divide-neutral-200">
                <thead className="bg-neutral-50">
                  <tr>
                    <th className={TH}>{tr('Item')}</th>
                    <th className={`${TH} text-end`}>{tr('Days down')}</th>
                    <th className={`${TH} text-end`}>{tr('Availability')}</th>
                    <th className={TH}>{tr('Uptime promise')}</th>
                    <th className={TH} />
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-100">
                  {performance.uptime.map((row) => (
                    <tr key={row.item.id}>
                      <td className={TD}>
                        <Link
                          to={`/inventory/${row.item.id}`}
                          className="font-medium text-primary-700 hover:underline"
                        >
                          {row.item.name}
                        </Link>
                        <div dir="ltr" className="font-mono text-xs text-neutral-500">
                          {row.item.asset_id}
                        </div>
                      </td>
                      <td className={`${TD} text-end tabular-nums`}>{row.days_down}</td>
                      <td className={`${TD} text-end tabular-nums`}>
                        {row.availability_percent.toFixed(1)}%
                      </td>
                      <td className={TD}>
                        {row.meets_promise === null ? (
                          '—'
                        ) : row.meets_promise ? (
                          <span className="text-success-700">{tr('Kept')}</span>
                        ) : (
                          <span className="font-medium text-danger-700">{tr('Broken')}</span>
                        )}
                      </td>
                      <td className={`${TD} text-end`}>
                        <button
                          type="button"
                          className="text-xs font-medium text-danger-700 hover:underline"
                          disabled={remove.isPending}
                          onClick={() => remove.mutate(row.item.id)}
                        >
                          {tr('Take off')}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      <section>
        <div className="mb-2 flex items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-neutral-900">
            {tr('Items covered ({count})', { count: data.item_count })}
          </h2>
          <Button variant="secondary" onClick={() => setAdding(true)}>
            {tr('Add items')}
          </Button>
        </div>
        {!performance && (
          <ul className="divide-y divide-neutral-100 rounded-xl border border-neutral-200 bg-white">
            {data.items.map((item) => (
              <li key={item.id} className="flex items-center justify-between gap-2 p-3 text-sm">
                <Link to={`/inventory/${item.id}`} className="text-primary-700 hover:underline">
                  {item.name}
                </Link>
                <button
                  type="button"
                  className="text-xs font-medium text-danger-700 hover:underline"
                  onClick={() => remove.mutate(item.id)}
                >
                  {tr('Take off')}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {editing && (
        <Modal title={tr('Edit contract')} onClose={() => setEditing(false)}>
          <ContractForm contract={data} onClose={() => setEditing(false)} />
        </Modal>
      )}
      {adding && <AddItems contractId={id} onClose={() => setAdding(false)} />}
    </>
  )
}
