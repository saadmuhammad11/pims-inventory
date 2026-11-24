import { type FormEvent, useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, TextField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { errorMessage } from '@/lib/api/client'
import { useTr } from '@/lib/i18n/tr'

export function AccountPage() {
  const { tr } = useTr()
  return (
    <>
      <PageHeader
        title={tr('Change password')}
        description={tr('Changing your password signs you out on your other devices.')}
      />
      <ChangePasswordForm />
    </>
  )
}

/** Current password, new one twice. Used on the Account page and by the gate below. */
export function ChangePasswordForm() {
  const { changePassword } = useAuth()
  const { tr, language } = useTr()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setDone(false)
    if (next !== confirm) {
      setError(tr('The new passwords do not match.'))
      return
    }
    setError(null)
    setSubmitting(true)
    try {
      await changePassword(current, next)
      setCurrent('')
      setNext('')
      setConfirm('')
      setDone(true)
    } catch (e) {
      setError(errorMessage(e, undefined, language))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <>
      <form
        onSubmit={onSubmit}
        className="max-w-md space-y-4 rounded-xl border border-neutral-200 bg-white p-5"
      >
        <TextField
          label={tr('Current password')}
          type="password"
          autoComplete="current-password"
          required
          value={current}
          onChange={(e) => setCurrent(e.target.value)}
        />
        <TextField
          label={tr('New password')}
          type="password"
          autoComplete="new-password"
          required
          minLength={8}
          hint={tr('At least 8 characters.')}
          value={next}
          onChange={(e) => setNext(e.target.value)}
        />
        <TextField
          label={tr('Confirm new password')}
          type="password"
          autoComplete="new-password"
          required
          minLength={8}
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
        />
        <ErrorNote>{error}</ErrorNote>
        {done && (
          <p role="status" className="rounded-lg bg-success-50 px-3 py-2 text-sm text-success-800">
            {tr('Password changed.')}
          </p>
        )}
        <Button type="submit" disabled={submitting}>
          {submitting ? tr('Saving…') : tr('Change password')}
        </Button>
      </form>
    </>
  )
}

/**
 * What someone sees after signing in with a default or weak password in
 * production: only this, outside the app shell (whose every request the API
 * would refuse), until a new password is chosen.
 */
export function ForcedPasswordChange() {
  const { tr, language, dir } = useTr()
  const { logout } = useAuth()
  return (
    <div lang={language} dir={dir} className="min-h-dvh bg-neutral-50 px-4 py-10">
      <div className="mx-auto max-w-md space-y-5">
        <PageHeader
          title={tr('Choose a new password')}
          description={tr(
            'You signed in with a default or weak password. Choose a new one to continue.',
          )}
        />
        <ChangePasswordForm />
        <button
          type="button"
          onClick={() => void logout()}
          className="text-sm font-medium text-primary-700 underline"
        >
          {tr('Sign out')}
        </button>
      </div>
    </div>
  )
}
