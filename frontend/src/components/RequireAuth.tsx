import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'

import type { Permission } from '@/features/auth/types'
import { useAuth } from '@/features/auth/useAuth'
import { useTr } from '@/lib/i18n/tr'
import { ForcedPasswordChange } from '@/pages/AccountPage'

function CenteredMessage({ children }: { children: ReactNode }) {
  return (
    <div className="flex h-full min-h-48 flex-col items-center justify-center gap-3 p-6 text-center text-sm text-neutral-600">
      {children}
    </div>
  )
}

interface RequireAuthProps {
  /** When set, the signed-in user must also hold this permission (any one of a list). */
  permission?: Permission | Permission[]
  children: ReactNode
}

/**
 * Route guard. This only decides what the UI shows - the API enforces the
 * same rules on every request and is the real security boundary.
 */
export function RequireAuth({ permission, children }: RequireAuthProps) {
  const { isAuthenticated, user, isError, retry, can } = useAuth()
  const location = useLocation()
  const { tr } = useTr()

  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  }
  if (isError) {
    return (
      <CenteredMessage>
        <p>{tr('Cannot reach the server.')}</p>
        <button
          type="button"
          onClick={() => retry()}
          className="rounded-lg bg-primary-800 px-4 py-2 font-medium text-white hover:bg-primary-900"
        >
          {tr('Try again')}
        </button>
      </CenteredMessage>
    )
  }
  if (!user) return <CenteredMessage>{tr('Loading…')}</CenteredMessage>
  // The outer guard (round the whole app): nothing but a new password first.
  if (user.must_change_password && !permission) return <ForcedPasswordChange />

  if (permission && ![permission].flat().some((needed) => can(needed))) {
    return (
      <CenteredMessage>
        <h1 className="text-lg font-semibold text-neutral-900">{tr('Not authorised')}</h1>
        <p>{tr('Your account does not have access to this page.')}</p>
      </CenteredMessage>
    )
  }
  return children
}
