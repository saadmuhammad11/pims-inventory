import { type FormEvent, useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { Button, ErrorNote, TextField } from '@/components/ui'
import { useAuth } from '@/features/auth/useAuth'
import { errorMessage } from '@/lib/api/client'

export function AccountPage() {
  const { changePassword } = useAuth()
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
      setError('The new passwords do not match.')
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
      setError(errorMessage(e))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <>
      <PageHeader
        title="Change password"
        description="Changing your password signs you out on your other devices."
      />
      <form
        onSubmit={onSubmit}
        className="max-w-md space-y-4 rounded-xl border border-neutral-200 bg-white p-5"
      >
        <TextField
          label="Current password"
          type="password"
          autoComplete="current-password"
          required
          value={current}
          onChange={(e) => setCurrent(e.target.value)}
        />
        <TextField
          label="New password"
          type="password"
          autoComplete="new-password"
          required
          minLength={8}
          hint="At least 8 characters."
          value={next}
          onChange={(e) => setNext(e.target.value)}
        />
        <TextField
          label="Confirm new password"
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
            Password changed.
          </p>
        )}
        <Button type="submit" disabled={submitting}>
          {submitting ? 'Saving…' : 'Change password'}
        </Button>
      </form>
    </>
  )
}
