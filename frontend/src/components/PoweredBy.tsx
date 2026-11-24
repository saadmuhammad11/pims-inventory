import tmcLogo from '@/assets/tmc-logo.png'
import tmcLogoWhite from '@/assets/tmc-logo-white.png'
import { useTr } from '@/lib/i18n/tr'

/**
 * "Powered by TMC" mark. The logos are TMC's own artwork, bundled with the app
 * (nothing is loaded from the internet) - never redraw them. `onDark` picks the
 * white-wordmark version for dark backgrounds such as the sidebar.
 */
export function PoweredBy({
  className = '',
  onDark = false,
}: {
  className?: string
  onDark?: boolean
}) {
  const { tr } = useTr()
  return (
    <footer
      className={`flex items-center justify-center gap-2 text-xs print:hidden ${
        onDark ? 'text-primary-200' : 'text-neutral-500'
      } ${className}`}
    >
      <span>{tr('Powered by')}</span>
      <img
        src={onDark ? tmcLogoWhite : tmcLogo}
        alt="TMC"
        width={50}
        height={20}
        className="h-5 w-auto"
      />
    </footer>
  )
}
