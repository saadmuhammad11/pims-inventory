import { Link, useSearchParams } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { ErrorNote, PartialList, SelectField } from '@/components/ui'
import { DOMAINS, SEVERITIES } from '@/features/areaChecks/api'
import {
  ISSUE_STATUS_LABELS,
  type Issue,
  type IssueStatus,
  useIssues,
  useMyIssues,
} from '@/features/areaChecks/review'
import { SeverityBadge } from '@/features/areaChecks/SeverityBadge'
import { EmptyState } from '@/features/reference/adminUi'
import { locationLabel, useDepartments } from '@/features/reference/api'
import { errorMessage } from '@/lib/api/client'
import { msg, useTr } from '@/lib/i18n/tr'

const STATUS_STYLE: Record<IssueStatus, string> = {
  open: 'bg-warning-100 text-warning-800',
  assigned: 'bg-info-50 text-info-700',
  in_progress: 'bg-info-50 text-info-700',
  resolved: 'bg-success-50 text-success-700',
  closed: 'bg-neutral-200 text-neutral-600',
}

export function IssueStatusBadge({ status }: { status: IssueStatus }) {
  const { tr } = useTr()
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLE[status]}`}>
      {tr(ISSUE_STATUS_LABELS[status])}
    </span>
  )
}

export const shortDate = (iso: string, locale?: string) =>
  new Date(iso).toLocaleDateString(locale, { day: 'numeric', month: 'short', year: 'numeric' })

export function IssueList({ issues }: { issues: Issue[] }) {
  const { tr, locale } = useTr()
  return (
    <ul className="space-y-3">
      {issues.map((issue) => (
        <li key={issue.id}>
          <Link
            to={`/area-checks/issues/${issue.id}`}
            className="block rounded-xl border border-neutral-200 bg-white p-4 hover:border-secondary-600"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span dir="ltr" className="font-mono text-xs text-neutral-500">
                #{issue.id}
              </span>
              <span className="font-medium text-neutral-900">{issue.checklist_item.title}</span>
              <SeverityBadge severity={issue.severity} />
              <IssueStatusBadge status={issue.status} />
              {issue.is_overdue && (
                <span className="rounded-full bg-danger-100 px-2 py-0.5 text-xs font-medium text-danger-800">
                  {tr('Overdue')}
                </span>
              )}
            </div>
            <p className="mt-1 text-sm text-neutral-700">{issue.description}</p>
            <p className="mt-2 text-xs text-neutral-500">
              {locationLabel(issue.location)} ·{' '}
              {tr('due {date}', { date: shortDate(issue.due_date, locale) })} ·{' '}
              {issue.assignee
                ? tr('assigned to {name}', { name: issue.assignee.full_name })
                : tr('not assigned')}{' '}
              ·{' '}
              {issue.evidence_count === 1
                ? tr('1 photo')
                : tr('{count} photos', { count: issue.evidence_count })}
            </p>
          </Link>
        </li>
      ))}
    </ul>
  )
}

const STATUS_FILTERS = [
  { value: '', label: msg('Everything not closed') },
  { value: 'open', label: msg('Open') },
  { value: 'assigned', label: msg('Assigned') },
  { value: 'in_progress', label: msg('In progress') },
  { value: 'resolved', label: msg('Resolved - to check') },
  { value: 'closed', label: msg('Closed') },
  { value: 'overdue', label: msg('Overdue') },
]

export function IssuesPage() {
  const { tr } = useTr()
  const [params, setParams] = useSearchParams()
  const status = params.get('overdue') === 'true' ? 'overdue' : (params.get('status') ?? '')
  const filters = {
    status: status && status !== 'overdue' ? status : undefined,
    overdue: status === 'overdue',
    active: status === '',
    severity: params.get('severity') ?? undefined,
    department_id: params.get('department_id') ?? undefined,
    domain: params.get('domain') ?? undefined,
  }
  const { data, isPending, isError, error } = useIssues(filters)
  const { data: departments = [] } = useDepartments()

  function set(key: string, value: string) {
    const next = new URLSearchParams(params)
    // "Overdue" is one of the status choices: only choosing another status ends it.
    if (key === 'status') next.delete('overdue')
    if (key === 'status' && value === 'overdue') {
      next.delete('status')
      next.set('overdue', 'true')
    } else if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  return (
    <>
      <PageHeader
        title={tr('Issues')}
        description={tr('Confirmed problems, tracked until they are closed.')}
      />
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <SelectField
          label={tr('Status')}
          value={status}
          onChange={(e) => set('status', e.target.value)}
        >
          {STATUS_FILTERS.map((s) => (
            <option key={s.value} value={s.value}>
              {tr(s.label)}
            </option>
          ))}
        </SelectField>
        <SelectField
          label={tr('Severity')}
          value={filters.severity ?? ''}
          onChange={(e) => set('severity', e.target.value)}
        >
          <option value="">{tr('Any')}</option>
          {SEVERITIES.map((s) => (
            <option key={s.value} value={s.value}>
              {tr(s.label)}
            </option>
          ))}
        </SelectField>
        <SelectField
          label={tr('Department')}
          value={filters.department_id ?? ''}
          onChange={(e) => set('department_id', e.target.value)}
        >
          <option value="">{tr('Any')}</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </SelectField>
        <SelectField
          label={tr('Group')}
          value={filters.domain ?? ''}
          onChange={(e) => set('domain', e.target.value)}
        >
          <option value="">{tr('Any')}</option>
          {DOMAINS.map((d) => (
            <option key={d.value} value={d.value}>
              {tr(d.label)}
            </option>
          ))}
        </SelectField>
      </div>
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {data?.items.length === 0 && <EmptyState>{tr('No issues match.')}</EmptyState>}
      <PartialList page={data} />
      {data && <IssueList issues={data.items} />}
    </>
  )
}

export function MyIssuesPage() {
  const { tr } = useTr()
  const { data, isPending, isError, error } = useMyIssues()
  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader
        title={tr('My issues')}
        description={tr('Problems that have been assigned to you to fix.')}
      />
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">{tr('Loading…')}</p>}
      {data?.items.length === 0 && <EmptyState>{tr('Nothing is assigned to you.')}</EmptyState>}
      <PartialList page={data} />
      {data && <IssueList issues={data.items} />}
    </div>
  )
}
