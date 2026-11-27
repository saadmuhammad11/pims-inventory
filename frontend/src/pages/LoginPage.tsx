import { type FormEvent, useState } from 'react'
import { Link, Navigate, useLocation } from 'react-router'

import { LanguageToggle } from '@/components/LanguageToggle'
import { PoweredBy } from '@/components/PoweredBy'
import { Button, ErrorNote, TextField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { errorMessage } from '@/lib/api/client'
import { PimsLogo, SYSTEM_NAME } from '@/components/PimsLogo'
import { useTr } from '@/lib/i18n/tr'

export function LoginPage() {
  const { isAuthenticated, login } = useAuth()
  const location = useLocation()
  const { tr, language, dir } = useTr()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  if (isAuthenticated) {
    const from = (location.state as { from?: string } | null)?.from
    return <Navigate to={from ?? '/'} replace />
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      await login(username, password)
    } catch (e) {
      setError(errorMessage(e, undefined, language))
      setSubmitting(false)
    }
  }

  return (
    <div
      lang={language}
      dir={dir}
      className="flex min-h-full items-center justify-center bg-neutral-100 px-4 py-10"
    >
      <div className="w-full max-w-sm">
        <div className="mb-4 flex justify-center">
          <LanguageToggle language={language} label={tr('Language')} compact />
        </div>
        <div className="mb-6 text-center">
          <PimsLogo className="mx-auto mb-3 size-24 shadow-sm" />
          <h1 className="text-3xl font-bold tracking-wide text-primary-800">PAMS</h1>
          <p className="mt-1 text-base font-medium text-primary-800" dir="ltr">
            {SYSTEM_NAME}
          </p>
          <p className="mt-1 text-sm text-neutral-600">
            {tr('Pakistan Institute of Medical Sciences')}
          </p>
        </div>

        <form
          onSubmit={onSubmit}
          className="space-y-4 rounded-2xl border border-neutral-200 bg-white p-6 shadow-sm"
        >
          <TextField
            label={tr('Username')}
            name="username"
            autoComplete="username"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            required
            autoFocus
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
          <TextField
            label={tr('Password')}
            name="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <ErrorNote>{error}</ErrorNote>
          <Button type="submit" className="w-full" disabled={submitting}>
            {submitting ? tr('Signing in…') : tr('Sign in')}
          </Button>
        </form>

        <p className="mt-4 text-center text-xs text-neutral-500">
          {tr('Forgot your password? Ask an administrator to reset it.')}
        </p>
        <p className="mt-2 text-center text-xs text-neutral-500">
          {tr('Browser warning about the connection, or no notifications?')}{' '}
          <Link to="/setup" className="font-medium text-primary-600 hover:underline">
            {tr('Set up this device')}
          </Link>
        </p>
        <PoweredBy className="mt-8" />
      </div>
    </div>
  )
}
