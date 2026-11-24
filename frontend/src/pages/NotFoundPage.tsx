import { Link } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { useTr } from '@/lib/i18n/tr'

export function NotFoundPage() {
  const { tr } = useTr()
  return (
    <>
      <PageHeader title={tr('Page not found')} description={tr("This page doesn't exist.")} />
      <Link to="/" className="text-sm font-medium text-primary-600 hover:underline">
        {tr('Back to dashboard')}
      </Link>
    </>
  )
}
