import { Link, useSearchParams } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { ErrorNote, SelectField } from '@/components/ui'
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

const STATUS_STYLE: Record<IssueStatus, string> = {
  open: 'bg-warning-100 text-warning-800',
  assigned: 'bg-info-50 text-info-700',
  in_progress: 'bg-info-50 text-info-700',
  resolved: 'bg-success-50 text-success-700',
  closed: 'bg-neutral-200 text-neutral-600',
}

export function IssueStatusBadge({ status }: { status: IssueStatus }) {
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_STYLE[status]}`}>
      {ISSUE_STATUS_LABELS[status]}
    </span>
  )
}

export const shortDate = (iso: string) =>
  new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })

export function IssueList({ issues }: { issues: Issue[] }) {
  return (
    <ul className="space-y-3">
      {issues.map((issue) => (
        <li key={issue.id}>
          <Link
            to={`/area-checks/issues/${issue.id}`}
            className="block rounded-xl border border-neutral-200 bg-white p-4 hover:border-secondary-600"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs text-neutral-500">#{issue.id}</span>
              <span className="font-medium text-neutral-900">{issue.checklist_item.title}</span>
              <SeverityBadge severity={issue.severity} />
              <IssueStatusBadge status={issue.status} />
              {issue.is_overdue && (
                <span className="rounded-full bg-danger-100 px-2 py-0.5 text-xs font-medium text-danger-800">
                  Overdue
                </span>
              )}
            </div>
            <p className="mt-1 text-sm text-neutral-700">{issue.description}</p>
            <p className="mt-2 text-xs text-neutral-500">
              {locationLabel(issue.location)} · due {shortDate(issue.due_date)} ·{' '}
              {issue.assignee ? `assigned to ${issue.assignee.full_name}` : 'not assigned'} ·{' '}
              {issue.evidence_count} photo{issue.evidence_count === 1 ? '' : 's'}
            </p>
          </Link>
        </li>
      ))}
    </ul>
  )
}

const STATUS_FILTERS = [
  { value: '', label: 'Everything not closed' },
  { value: 'open', label: 'Open' },
  { value: 'assigned', label: 'Assigned' },
  { value: 'in_progress', label: 'In progress' },
  { value: 'resolved', label: 'Resolved - to check' },
  { value: 'closed', label: 'Closed' },
  { value: 'overdue', label: 'Overdue' },
]

export function IssuesPage() {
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
    next.delete('overdue')
    if (key === 'status' && value === 'overdue') {
      next.delete('status')
      next.set('overdue', 'true')
    } else if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }

  return (
    <>
      <PageHeader title="Issues" description="Confirmed problems, tracked until they are closed." />
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <SelectField label="Status" value={status} onChange={(e) => set('status', e.target.value)}>
          {STATUS_FILTERS.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Severity"
          value={filters.severity ?? ''}
          onChange={(e) => set('severity', e.target.value)}
        >
          <option value="">Any</option>
          {SEVERITIES.map((s) => (
            <option key={s.value} value={s.value}>
              {s.label}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Department"
          value={filters.department_id ?? ''}
          onChange={(e) => set('department_id', e.target.value)}
        >
          <option value="">Any</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Group"
          value={filters.domain ?? ''}
          onChange={(e) => set('domain', e.target.value)}
        >
          <option value="">Any</option>
          {DOMAINS.map((d) => (
            <option key={d.value} value={d.value}>
              {d.label}
            </option>
          ))}
        </SelectField>
      </div>
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">Loading…</p>}
      {data?.items.length === 0 && <EmptyState>No issues match.</EmptyState>}
      {data && <IssueList issues={data.items} />}
    </>
  )
}

export function MyIssuesPage() {
  const { data, isPending, isError, error } = useMyIssues()
  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader title="My issues" description="Problems that have been assigned to you to fix." />
      {isError && <ErrorNote>{errorMessage(error)}</ErrorNote>}
      {isPending && <p className="text-sm text-neutral-500">Loading…</p>}
      {data?.items.length === 0 && <EmptyState>Nothing is assigned to you.</EmptyState>}
      {data && <IssueList issues={data.items} />}
    </div>
  )
}
