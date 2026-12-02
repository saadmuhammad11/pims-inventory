import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'

import { LanguageToggle } from '@/components/LanguageToggle'
import { NotificationBell } from '@/components/NotificationBell'
import { MenuIcon } from '@/components/icons'
import { useAuth } from '@/features/auth/useAuth'
import { PimsLogo } from '@/components/PimsLogo'
import { useShellText } from '@/lib/i18n/staffText'

interface TopBarProps {
  onMenuClick: () => void
}

function initials(name: string): string {
  return name
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? '')
    .join('')
}

/** The role as people read it (the API value `manager` is shown as HOD). */
const ROLE_TEXT = { staff: 'roleStaff', manager: 'roleManager', admin: 'roleAdmin' } as const

function UserMenu({ isStaff }: { isStaff: boolean }) {
  const { user, logout } = useAuth()
  const { t, language, dir } = useShellText(isStaff)
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onPointerDown = (event: PointerEvent) => {
      if (!ref.current?.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', onPointerDown)
    return () => document.removeEventListener('pointerdown', onPointerDown)
  }, [open])

  if (!user) return null

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-haspopup="menu"
        aria-expanded={open}
        className="flex items-center gap-3 rounded-lg p-1.5 hover:bg-neutral-100"
      >
        <span className="hidden text-right sm:block">
          <span className="block text-sm font-medium text-neutral-900">{user.full_name}</span>
          <span className="block text-xs text-neutral-500">
            {t[ROLE_TEXT[user.role]]}
            {user.department && ` · ${user.department.name}`}
          </span>
        </span>
        <span className="flex size-9 items-center justify-center rounded-full bg-secondary-600 text-sm font-semibold text-white">
          {initials(user.full_name)}
        </span>
      </button>

      {open && (
        <div
          role="menu"
          lang={language}
          dir={dir}
          className="absolute right-0 z-20 mt-2 w-56 rounded-xl border border-neutral-200 bg-white py-1 shadow-lg"
        >
          <div className="border-b border-neutral-100 px-4 py-2 sm:hidden">
            <div className="text-sm font-medium text-neutral-900">{user.full_name}</div>
            <div className="text-xs text-neutral-500">{t[ROLE_TEXT[user.role]]}</div>
          </div>
          <Link
            to="/notifications"
            role="menuitem"
            onClick={() => setOpen(false)}
            className="block px-4 py-2.5 text-sm text-neutral-700 hover:bg-neutral-50"
          >
            {t.menuNotifications}
          </Link>
          <Link
            to="/account"
            role="menuitem"
            onClick={() => setOpen(false)}
            className="block px-4 py-2.5 text-sm text-neutral-700 hover:bg-neutral-50"
          >
            {t.menuPassword}
          </Link>
          <button
            type="button"
            role="menuitem"
            onClick={() => void logout()}
            className="block w-full px-4 py-2.5 text-start text-sm text-neutral-700 hover:bg-neutral-50"
          >
            {t.menuSignOut}
          </button>
        </div>
      )}
    </div>
  )
}

export function TopBar({ onMenuClick }: TopBarProps) {
  const { can } = useAuth()
  // The language switch is here for every role, in reach on every page.
  // Staff and managers start in Urdu, administrators in English.
  const isStaff = can('area_checks:submit') && !can('area_checks:review')
  const { t, language } = useShellText(isStaff)
  return (
    <header className="flex h-16 shrink-0 items-center gap-3 border-b border-neutral-200 bg-white px-4 sm:px-6">
      <button
        type="button"
        onClick={onMenuClick}
        className="-ml-2 rounded-md p-2 text-neutral-600 hover:bg-neutral-100 lg:hidden"
        aria-label="Open menu"
      >
        <MenuIcon />
      </button>
      <span className="flex items-center gap-2 text-sm font-semibold text-neutral-900 lg:hidden">
        <PimsLogo className="size-7" />
        {/* On a phone the language switch needs the room. */}
        <span className="hidden sm:inline">PAMS</span>
      </span>
      <div className="ml-auto flex items-center gap-1 sm:gap-3">
        <LanguageToggle language={language} label={t.language} compact />
        <NotificationBell />
        <UserMenu isStaff={isStaff} />
      </div>
    </header>
  )
}
