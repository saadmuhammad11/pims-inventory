import pimsLogo from '@/assets/pims-logo.png'

/**
 * The official PIMS emblem, bundled with the app. It is a round mark on white,
 * so it sits on a white disc to look right on the green sidebar too.
 */
export function PimsLogo({ className = 'size-10' }: { className?: string }) {
  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-white ${className}`}
    >
      <img src={pimsLogo} alt="PIMS" className="size-full object-contain" />
    </span>
  )
}
