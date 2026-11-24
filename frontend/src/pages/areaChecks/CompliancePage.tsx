import { useState } from 'react'
import { Link } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, SelectField, TextField } from '@/components/ui'
import { domainLabel } from '@/features/areaChecks/api'
import {
  type Period,
  type Tally,
  daysAgo,
  periodQuery,
  rate,
  useAreaHealth,
  useCompliance,
} from '@/features/areaChecks/reports'
import { percent, useAccuracy } from '@/features/areaChecks/review'
import { SeverityBadge } from '@/features/areaChecks/SeverityBadge'
import { useAuth } from '@/features/auth/useAuth'
import { EmptyState, LINK } from '@/features/reference/adminUi'
import { locationLabel, useDepartments } from '@/features/reference/api'
import { useDownload } from '@/features/reports/api'
import { errorMessage } from '@/lib/api/client'
import { msg, useTr } from '@/lib/i18n/tr'

const TABS = [
  { id: 'compliance', label: msg('Compliance') },
  { id: 'health', label: msg('Area health') },
  { id: 'accuracy', label: msg('AI accuracy') },
] as const
type TabId = (typeof TABS)[number]['id']

/** Green at 90%+, amber at 70%+, red below: status colours, with the number beside. */
function rateStyle(value: number | null): string {
  if (value === null) return 'bg-neutral-300'
  if (value >= 0.9) return 'bg-success-500'
  if (value >= 0.7) return 'bg-warning-500'
  return 'bg-danger-500'
}

function RateBar({ value }: { value: number | null }) {
  return (
    <div className="flex items-center gap-2">
      <div className="h-2 w-20 overflow-hidden rounded-full bg-neutral-200" aria-hidden="true">
        <div
          className={`h-full ${rateStyle(value)}`}
          style={{ width: `${Math.round((value ?? 0) * 100)}%` }}
        />
      </div>
      <span dir="ltr" className="w-10 text-end text-sm font-medium tabular-nums">
        {rate(value)}
      </span>
    </div>
  )
}

function TallyTable({ title, rows, lead }: { title: string; rows: Tally[]; lead: string }) {
  const { tr } = useTr()
  if (rows.length === 0) return null
  return (
    <section className="rounded-xl border border-neutral-200 bg-white">
      <h2 className="px-4 pt-4 font-semibold text-neutral-900">{title}</h2>
      <div className="overflow-x-auto p-4 pt-2">
        <table className="w-full text-start text-sm">
          <thead className="text-xs text-neutral-500">
            <tr>
              <th className="py-2 pe-3 text-start font-medium">{lead}</th>
              <th className="px-3 py-2 text-end font-medium">{tr('Asked')}</th>
              <th className="px-3 py-2 text-end font-medium">{tr('Sent')}</th>
              <th className="px-3 py-2 text-end font-medium">{tr('Missed')}</th>
              <th className="py-2 ps-3 text-start font-medium">{tr('Rate')}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-neutral-100">
            {rows.map((row) => (
              <tr key={`${row.key ?? row.label}`}>
                <td className="py-2 pe-3">
                  <span className="font-medium text-neutral-900">{row.label}</span>
                  {row.department && (
                    <span className="block text-xs text-neutral-500">{row.department}</span>
                  )}
                </td>
                <td className="px-3 py-2 text-end tabular-nums">{row.asked}</td>
                <td className="px-3 py-2 text-end tabular-nums">{row.submitted}</td>
                <td className="px-3 py-2 text-end tabular-nums">{row.missed}</td>
                <td className="py-2 ps-3">
                  <RateBar value={row.rate} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function Trend({ days }: { days: Tally[] }) {
  const { tr } = useTr()
  if (days.length < 2) return null
  return (
    <section className="rounded-xl border border-neutral-200 bg-white p-4">
      <h2 className="font-semibold text-neutral-900">{tr('Submission rate by day')}</h2>
      <div
        className="mt-3 flex h-32 items-end gap-1"
        role="img"
        aria-label={tr('Submission rate by day')}
      >
        {days.map((day) => (
          <div
            key={day.label}
            className="flex h-full min-w-0 flex-1 flex-col justify-end"
            title={tr('{day}: {rate} ({sent} of {asked})', {
              day: day.label,
              rate: rate(day.rate),
              sent: day.submitted,
              asked: day.asked,
            })}
          >
            <div
              className={`rounded-t ${rateStyle(day.rate)}`}
              style={{ height: `${Math.max(2, Math.round((day.rate ?? 0) * 100))}%` }}
            />
          </div>
        ))}
      </div>
      <div className="mt-1 flex justify-between text-xs text-neutral-500">
        <span>{days[0].label}</span>
        <span>{days[days.length - 1].label}</span>
      </div>
    </section>
  )
}

function ComplianceTab() {
  const { tr } = useTr()
  const { can } = useAuth()
  const { data: departments = [] } = useDepartments()
  const [period, setPeriod] = useState<Period>({ from: daysAgo(29), to: daysAgo(0), department_id: '' })
  const { data, isPending, isError, error } = useCompliance(period)
  const { download, busy, error: downloadError } = useDownload()
  const query = periodQuery(period)

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <TextField
          label={tr('From')}
          type="date"
          value={period.from}
          max={period.to}
          onChange={(e) => setPeriod({ ...period, from: e.target.value })}
        />
        <TextField
          label={tr('To')}
          type="date"
          value={period.to}
          min={period.from}
          onChange={(e) => setPeriod({ ...period, to: e.target.value })}
        />
        <SelectField
          label={tr('Department')}
          value={period.department_id}
          onChange={(e) => setPeriod({ ...period, department_id: e.target.value })}
        >
          <option value="">{tr('Every department')}</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </SelectField>
        {can('exports:create') && (
          <div className="flex items-end gap-2">
            <Button
              variant="secondary"
              className="flex-1"
              disabled={busy !== null}
              onClick={() =>
                download('area-check-compliance', `/area-checks/compliance/export?${query}`, 'xlsx')
              }
            >
              Excel
            </Button>
            <Button
              variant="secondary"
              className="flex-1"
              disabled={busy !== null}
              onClick={() =>
                download('area-check-compliance', `/area-checks/compliance/report?${query}`, 'pdf')
              }
            >
              PDF
            </Button>
          </div>
        )}
      </div>
      <ErrorNote>{downloadError}</ErrorNote>
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}

      {data && data.total.asked === 0 && (
        <EmptyState>{tr('No area checks were due in this period.')}</EmptyState>
      )}
      {data && data.total.asked > 0 && (
        <>
          <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            {[
              { label: tr('Submission rate'), value: rate(data.total.rate) },
              { label: tr('Checks asked for'), value: data.total.asked },
              { label: tr('Sent'), value: data.total.submitted },
              { label: tr('Missed'), value: data.total.missed },
            ].map((figure) => (
              <div key={figure.label} className="rounded-xl border border-neutral-200 bg-white p-4">
                <dt className="text-xs text-neutral-500">{figure.label}</dt>
                <dd className="text-2xl font-semibold text-neutral-900 tabular-nums">
                  {figure.value}
                </dd>
              </div>
            ))}
          </dl>
          <Trend days={data.trend} />
          <div className="grid gap-4 lg:grid-cols-2">
            <TallyTable title={tr('By shift')} lead={tr('Shift')} rows={data.by_shift} />
            <TallyTable
              title={tr('By department')}
              lead={tr('Department')}
              rows={data.by_department}
            />
          </div>
          <TallyTable
            title={tr('By person (lowest rate first)')}
            lead={tr('Person')}
            rows={data.by_person}
          />
          <section className="rounded-xl border border-neutral-200 bg-white p-4">
            <h2 className="font-semibold text-neutral-900">
              {tr('Missed checks ({count})', { count: data.missed.length })}
            </h2>
            {data.missed.length === 0 ? (
              <p className="mt-2 text-sm text-neutral-600">{tr('None in this period.')}</p>
            ) : (
              <ul className="mt-2 divide-y divide-neutral-100 text-sm">
                {data.missed.slice(0, 100).map((missed, index) => (
                  <li key={index} className="flex flex-wrap gap-x-4 py-2">
                    <span className="w-24 text-neutral-500 tabular-nums">{missed.day}</span>
                    <span className="w-20 text-neutral-700">{missed.shift_name}</span>
                    <span className="flex-1 font-medium text-neutral-900">{missed.full_name}</span>
                    <span className="text-neutral-500">{missed.department ?? ''}</span>
                  </li>
                ))}
              </ul>
            )}
            {data.missed.length > 100 && (
              <p className="mt-2 text-xs text-neutral-500">
                {tr('The first 100 are shown. The Excel export lists all of them.')}
              </p>
            )}
          </section>
        </>
      )}
      <p className="text-xs text-neutral-500">
        {tr(
          'Only rounds whose window has closed are counted. People who were excused, on leave or not on that shift were not asked and are not counted.',
        )}
      </p>
    </div>
  )
}

const SEVERITY_ORDER = ['critical', 'high', 'medium', 'low'] as const

function HealthTab() {
  const { tr, locale } = useTr()
  const { data: departments = [] } = useDepartments()
  const [departmentId, setDepartmentId] = useState('')
  const { data, isPending, isError, error } = useAreaHealth(departmentId)
  const when = (iso: string | null) =>
    iso
      ? new Date(iso).toLocaleString(locale, {
          day: 'numeric',
          month: 'short',
          hour: '2-digit',
          minute: '2-digit',
        })
      : tr('Never')

  return (
    <div className="space-y-4">
      <div className="sm:w-72">
        <SelectField
          label={tr('Department')}
          value={departmentId}
          onChange={(e) => setDepartmentId(e.target.value)}
        >
          <option value="">{tr('Every department')}</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </SelectField>
      </div>
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {data?.length === 0 && <EmptyState>{tr('No locations.')}</EmptyState>}
      <ul className="grid gap-3 lg:grid-cols-2">
        {data?.map((row) => (
          <li key={row.location.id} className="rounded-xl border border-neutral-200 bg-white p-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="font-semibold text-neutral-900">{locationLabel(row.location)}</h3>
              <span className="text-xs text-neutral-500">{row.department_name}</span>
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-sm">
              {row.open_total === 0 ? (
                <span className="rounded-full bg-success-50 px-2 py-0.5 text-xs font-medium text-success-700">
                  {tr('No open issues')}
                </span>
              ) : (
                <>
                  {SEVERITY_ORDER.filter((s) => row.open_issues[s]).map((severity) => (
                    <span key={severity} className="flex items-center gap-1">
                      <span className="font-semibold tabular-nums">{row.open_issues[severity]}</span>
                      <SeverityBadge severity={severity} />
                    </span>
                  ))}
                  <Link
                    className={LINK}
                    to={`/area-checks/issues?department_id=${row.location.department_id}`}
                  >
                    {tr('See issues')}
                  </Link>
                </>
              )}
              {row.overdue > 0 && (
                <span className="rounded-full bg-danger-100 px-2 py-0.5 text-xs font-medium text-danger-800">
                  {tr('{count} overdue', { count: row.overdue })}
                </span>
              )}
            </div>
            {row.recurring.length > 0 && (
              <div className="mt-2 text-sm text-neutral-700">
                <span className="text-xs font-medium text-neutral-500">
                  {tr('Keeps coming back:')}{' '}
                </span>
                {row.recurring.map((r) => `${r.title} (${r.times}×)`).join(' · ')}
              </div>
            )}
            <p className="mt-2 text-xs text-neutral-500">
              {tr('Last checked: {when}', { when: when(row.last_check_at) })}
              {!row.location.area_type && ` · ${tr('no area type set')}`}
            </p>
          </li>
        ))}
      </ul>
    </div>
  )
}

function AccuracyTab() {
  const { tr } = useTr()
  const [model, setModel] = useState('')
  const { data, isPending, isError, error } = useAccuracy(model)
  return (
    <div className="space-y-4">
      <p className="text-sm text-neutral-600">
        {tr(
          'Of the flags the model raised, how many an administrator confirmed as real. A low figure means the item’s wording needs tuning, or the model is not good at it. This does not show what the model missed.',
        )}
      </p>
      {data && data.models.length > 1 && (
        <div className="sm:w-72">
          <SelectField label={tr('Model')} value={model} onChange={(e) => setModel(e.target.value)}>
            <option value="">{tr('Every model')}</option>
            {data.models.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </SelectField>
        </div>
      )}
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {data?.items.length === 0 && <EmptyState>{tr('Nothing has been flagged yet.')}</EmptyState>}
      {data && data.items.length > 0 && (
        <section className="overflow-x-auto rounded-xl border border-neutral-200 bg-white p-4">
          <p className="mb-2 text-sm text-neutral-700">
            {tr('Overall: {percent} of {decided} decided flags were real ({flagged} flagged).', {
              percent: data.precision === null ? '-' : percent(data.precision),
              decided: data.confirmed + data.rejected,
              flagged: data.flagged,
            })}
          </p>
          <table className="w-full text-start text-sm">
            <thead className="text-xs text-neutral-500">
              <tr>
                <th className="py-2 pe-3 text-start font-medium">{tr('Checklist item')}</th>
                <th className="px-3 py-2 text-end font-medium">{tr('Flagged')}</th>
                <th className="px-3 py-2 text-end font-medium">{tr('Real')}</th>
                <th className="px-3 py-2 text-end font-medium">{tr('False')}</th>
                <th className="px-3 py-2 text-end font-medium">{tr('Waiting')}</th>
                <th className="py-2 ps-3 text-start font-medium">{tr('Precision')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {data.items.map((item) => (
                <tr key={item.checklist_item_id}>
                  <td className="py-2 pe-3">
                    <span dir="ltr" className="font-mono text-xs text-neutral-500">
                      {item.code}
                    </span>{' '}
                    <span className="font-medium text-neutral-900">{item.title}</span>
                    <span className="block text-xs text-neutral-500">
                      {tr(domainLabel(item.domain))}
                      {item.low_confidence > 0 &&
                        ` · ${tr('{count} low-confidence ({rejected} false)', {
                          count: item.low_confidence,
                          rejected: item.low_confidence_rejected,
                        })}`}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-end tabular-nums">{item.flagged}</td>
                  <td className="px-3 py-2 text-end tabular-nums">{item.confirmed}</td>
                  <td className="px-3 py-2 text-end tabular-nums">{item.rejected}</td>
                  <td className="px-3 py-2 text-end tabular-nums">{item.pending}</td>
                  <td className="py-2 ps-3">
                    <RateBar value={item.precision} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  )
}

export function CompliancePage() {
  const { tr } = useTr()
  const [tab, setTab] = useState<TabId>('compliance')
  return (
    <>
      <PageHeader
        title={tr('Compliance')}
        description={tr(
          'Who is sending their checks, the state of each area, and how well the model is doing.',
        )}
      />
      <div role="tablist" className="mb-6 flex gap-1 overflow-x-auto border-b border-neutral-200">
        {TABS.map(({ id, label }) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={`-mb-px shrink-0 border-b-2 px-4 py-2.5 text-sm font-medium ${
              tab === id
                ? 'border-secondary-600 text-primary-800'
                : 'border-transparent text-neutral-600 hover:text-neutral-900'
            }`}
          >
            {tr(label)}
          </button>
        ))}
      </div>
      {tab === 'compliance' && <ComplianceTab />}
      {tab === 'health' && <HealthTab />}
      {tab === 'accuracy' && <AccuracyTab />}
    </>
  )
}
