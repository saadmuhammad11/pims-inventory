import pimsLogo from '@/assets/pims-logo.png'

/** The system is PAMS; this is what the letters stand for (shown under it).
 * Kept in English in both languages: it spells out the abbreviation. */
export const SYSTEM_NAME = 'PIMS Asset Management System'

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
