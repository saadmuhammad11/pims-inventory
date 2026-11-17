// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'

import { clearTokens, getAccessToken, getRefreshToken, setTokens } from './tokenStore'

/** An access token shaped like the API's, for the given user id. */
const tokenFor = (userId: number) => `x.${btoa(JSON.stringify({ sub: String(userId) }))}.y`

/** sessionStorage is per tab: emptying it is what a new tab looks like. */
const openNewTab = () => sessionStorage.clear()
const switchToTab = (userId: number) => sessionStorage.setItem('pims.account', String(userId))

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
})

describe('token store', () => {
  it('keeps different users signed in in different tabs', () => {
    setTokens(tokenFor(1), 'refresh-admin') // tab A: admin
    openNewTab()
    setTokens(tokenFor(2), 'refresh-staff') // tab B: staff signs in
    expect(getAccessToken()).toBe(tokenFor(2))

    switchToTab(1) // back in tab A, even after a reload
    expect(getAccessToken()).toBe(tokenFor(1))
    expect(getRefreshToken()).toBe('refresh-admin')
  })

  it('signs out only the user of this tab', () => {
    setTokens(tokenFor(1), 'refresh-admin')
    openNewTab()
    setTokens(tokenFor(2), 'refresh-staff')
    clearTokens() // staff signs out in tab B
    expect(getAccessToken()).toBeNull()

    switchToTab(1)
    expect(getAccessToken()).toBe(tokenFor(1)) // admin is untouched
  })

  it('a new tab is signed out, whoever is signed in elsewhere', () => {
    setTokens(tokenFor(1), 'refresh-admin')
    openNewTab()
    expect(getAccessToken()).toBeNull()
    expect(getRefreshToken()).toBeNull()

    switchToTab(1) // the first tab is unaffected
    expect(getAccessToken()).toBe(tokenFor(1))
  })

  it('a tab that signed out stays signed out when another user signs in elsewhere', () => {
    setTokens(tokenFor(1), 'refresh-admin')
    clearTokens()
    localStorage.setItem('pims.session.2', JSON.stringify({ access: tokenFor(2), refresh: 'r' }))
    localStorage.setItem('pims.lastAccount', '2')
    expect(getAccessToken()).toBeNull()
  })

  it('tabs of the same user share refreshed tokens', () => {
    setTokens(tokenFor(1), 'refresh-1')
    openNewTab()
    setTokens(tokenFor(1), 'refresh-1') // the same user signs in in a second tab
    setTokens(tokenFor(1), 'refresh-2') // which then refreshes
    switchToTab(1)
    expect(getRefreshToken()).toBe('refresh-2') // the first tab sees the new one
  })

  it('carries over a session stored by the previous version', () => {
    localStorage.setItem('pims.accessToken', tokenFor(7))
    localStorage.setItem('pims.refreshToken', 'old-refresh')
    expect(getRefreshToken()).toBeNull() // this tab must sign in again
    expect(localStorage.getItem('pims.accessToken')).toBeNull()
    switchToTab(7)
    expect(getRefreshToken()).toBe('old-refresh') // kept for that user's tabs
  })
})
