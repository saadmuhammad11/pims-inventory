import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useSyncExternalStore } from 'react'

import type { CurrentUser, Permission } from '@/features/auth/types'
import { abandonDevice, releaseDevice } from '@/features/notifications/api'
import { api, type TokenPair } from '@/lib/api/client'
import {
  clearTokens,
  getAccessToken,
  getRefreshToken,
  setTokens,
  subscribe,
} from '@/lib/auth/tokenStore'

const ME_KEY = ['auth', 'me'] as const

/**
 * The signed-in user. "Signed in" means the token store holds tokens; the
 * API client clears them when the session ends, which re-renders every caller.
 */
export function useAuth() {
  const queryClient = useQueryClient()
  const isAuthenticated = useSyncExternalStore(subscribe, () => getAccessToken() !== null)

  const me = useQuery({
    queryKey: ME_KEY,
    queryFn: () => api.get<CurrentUser>('/auth/me'),
    enabled: isAuthenticated,
    staleTime: 5 * 60_000,
  })
  const user = isAuthenticated ? (me.data ?? null) : null

  // The session ended without `logout` (idle too long, the refresh refused):
  // on a shared ward phone the next person must not see this user's cached
  // data or get their notifications. Every caller of this hook runs this; both
  // steps are safe to repeat, and after `logout` (which releases the device
  // while its token still works) abandonDevice finds nothing left to do.
  const lastUserId = useRef<number | null>(null)
  useEffect(() => {
    if (user) {
      lastUserId.current = user.id
      return
    }
    if (isAuthenticated || lastUserId.current === null) return
    const endedId = lastUserId.current
    lastUserId.current = null
    queryClient.clear()
    void abandonDevice(endedId)
  }, [isAuthenticated, user, queryClient])

  const login = useCallback(
    async (username: string, password: string) => {
      const tokens = await api.post<TokenPair>('/auth/login', { username, password })
      queryClient.clear() // never show one user's cached data to the next
      setTokens(tokens.access_token, tokens.refresh_token)
    },
    [queryClient],
  )

  const logout = useCallback(async () => {
    // While the token still works: stop push to this device for this user, so
    // the next person to use it does not get their notifications. Best effort,
    // and never allowed to hold the sign-out up.
    const userId = queryClient.getQueryData<CurrentUser>(ME_KEY)?.id
    if (userId !== undefined) {
      await Promise.race([
        releaseDevice(userId).catch(() => undefined),
        new Promise((resolve) => setTimeout(resolve, 2000)),
      ])
    }
    const refreshToken = getRefreshToken()
    clearTokens()
    queryClient.clear()
    if (refreshToken) {
      // Best effort: the local sign-out has already happened.
      await api.post('/auth/logout', { refresh_token: refreshToken }).catch(() => undefined)
    }
  }, [queryClient])

  const changePassword = useCallback(async (currentPassword: string, newPassword: string) => {
    const tokens = await api.post<TokenPair>('/auth/change-password', {
      current_password: currentPassword,
      new_password: newPassword,
    })
    setTokens(tokens.access_token, tokens.refresh_token)
    // "Must change the password" is settled now: read it again.
    await queryClient.invalidateQueries({ queryKey: ME_KEY })
  }, [queryClient])

  const can = useCallback(
    (permission: Permission) => user?.permissions.includes(permission) ?? false,
    [user],
  )

  return {
    isAuthenticated,
    /** null while loading or signed out */
    user,
    isLoading: isAuthenticated && me.isPending,
    isError: isAuthenticated && me.isError,
    retry: me.refetch,
    can,
    login,
    logout,
    changePassword,
  }
}
