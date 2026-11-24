import { useTr } from '@/lib/i18n/tr'

/** Shown while the code of a screen that is loaded on demand arrives. */
export function PageLoading() {
  const { tr } = useTr()
  return (
    <p role="status" className="p-4 text-sm text-neutral-500">
      {tr('Loading…')}
    </p>
  )
}
