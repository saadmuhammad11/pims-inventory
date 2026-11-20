import { type FormEvent, useState } from 'react'
import { Link, Navigate, useLocation } from 'react-router'

import { PoweredBy } from '@/components/PoweredBy'
import { Button, ErrorNote, TextField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { errorMessage } from '@/lib/api/client'
import { PimsLogo } from '@/components/PimsLogo'

export function LoginPage() {
  const { isAuthenticated, login } = useAuth()
  const location = useLocation()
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
      setError(errorMessage(e))
      setSubmitting(false)
    }
  }

  return (
    <div className="flex min-h-full items-center justify-center bg-neutral-100 px-4 py-10">
      <div className="w-full max-w-sm">
        <div className="mb-6 text-center">
          <PimsLogo className="mx-auto mb-3 size-24 shadow-sm" />
          <h1 className="text-xl font-semibold text-primary-800">PIMS Asset Management System</h1>
          <p className="mt-1 text-sm text-neutral-600">Pakistan Institute of Medical Sciences</p>
        </div>

        <form
          onSubmit={onSubmit}
          className="space-y-4 rounded-2xl border border-neutral-200 bg-white p-6 shadow-sm"
        >
          <TextField
            label="Username"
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
            label="Password"
            name="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          <ErrorNote>{error}</ErrorNote>
          <Button type="submit" className="w-full" disabled={submitting}>
            {submitting ? 'Signing in…' : 'Sign in'}
          </Button>
        </form>

        <p className="mt-4 text-center text-xs text-neutral-500">
          Forgot your password? Ask an administrator to reset it.
        </p>
        <p className="mt-2 text-center text-xs text-neutral-500">
          Browser warning about the connection, or no notifications?{' '}
          <Link to="/setup" className="font-medium text-primary-600 hover:underline">
            Set up this device
          </Link>
        </p>
        <PoweredBy className="mt-8" />
      </div>
    </div>
  )
}
