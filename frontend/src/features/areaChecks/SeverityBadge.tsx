import type { Severity } from '@/features/areaChecks/api'

// Status colours only - never a brand colour (see CLAUDE.md).
const STYLES: Record<Severity, string> = {
  critical: 'bg-danger-100 text-danger-800',
  high: 'bg-attention-100 text-attention-800',
  medium: 'bg-warning-100 text-warning-800',
  low: 'bg-neutral-200 text-neutral-700',
}

const LABELS: Record<Severity, string> = {
  critical: 'Critical',
  high: 'High',
  medium: 'Medium',
  low: 'Low',
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  return (
    <span
      className={`inline-flex shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${STYLES[severity]}`}
    >
      {LABELS[severity]}
    </span>
  )
}
