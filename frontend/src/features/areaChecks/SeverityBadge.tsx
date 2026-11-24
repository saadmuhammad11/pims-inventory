import type { Severity } from '@/features/areaChecks/api'
import { msg, useTr } from '@/lib/i18n/tr'

// Status colours only - never a brand colour (see CLAUDE.md).
const STYLES: Record<Severity, string> = {
  critical: 'bg-danger-100 text-danger-800',
  high: 'bg-attention-100 text-attention-800',
  medium: 'bg-warning-100 text-warning-800',
  low: 'bg-neutral-200 text-neutral-700',
}

const LABELS: Record<Severity, string> = {
  critical: msg('Critical'),
  high: msg('High'),
  medium: msg('Medium'),
  low: msg('Low'),
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  const { tr } = useTr()
  return (
    <span
      className={`inline-flex shrink-0 rounded-full px-2 py-0.5 text-xs font-medium ${STYLES[severity]}`}
    >
      {tr(LABELS[severity])}
    </span>
  )
}
