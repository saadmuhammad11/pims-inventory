import { type FormEvent, useState } from 'react'

import { Button, ErrorNote, TextField } from '@/components/ui'
import { type TestRound, useStartTestRound, useTestRounds } from '@/features/areaChecks/api'
import { EmptyState } from '@/features/reference/adminUi'
import { useUsers } from '@/features/users/api'
import { errorMessage } from '@/lib/api/client'
import { msg, useTr } from '@/lib/i18n/tr'

const clock = (iso: string | null, locale: string) =>
  iso ? new Date(iso).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' }) : '-'

const STATUS = {
  pending: { label: msg('Not sent yet'), tone: 'bg-warning-50 text-warning-900' },
  submitted: { label: msg('Sent'), tone: 'bg-success-50 text-success-800' },
  missed: { label: msg('Missed'), tone: 'bg-danger-50 text-danger-800' },
} as const

function RoundCard({ round }: { round: TestRound }) {
  const { tr, locale } = useTr()
  return (
    <li className="rounded-xl border border-neutral-200 bg-white p-4">
      <p className="text-sm font-medium text-neutral-900">
        {tr('Started {opens} · reminder {reminder} · closes {closes}', {
          opens: clock(round.opens_at, locale),
          reminder: clock(round.reminder_at, locale),
          closes: clock(round.closes_at, locale),
        })}
        <span className="ms-2 text-xs font-normal text-neutral-500">
          {round.closed_at ? tr('Closed') : tr('Running')}
        </span>
      </p>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full text-start text-sm">
          <thead className="text-xs text-neutral-500">
            <tr>
              <th className="py-1 pe-3 text-start font-medium">{tr('Person')}</th>
              <th className="py-1 pe-3 text-start font-medium">{tr('Told')}</th>
              <th className="py-1 pe-3 text-start font-medium">{tr('Reminded')}</th>
              <th className="py-1 text-start font-medium">{tr('Check')}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-neutral-100">
            {round.people.map((person) => (
              <tr key={person.user_id}>
                <td className="py-1.5 pe-3 text-neutral-900">{person.full_name}</td>
                <td className="py-1.5 pe-3 tabular-nums">{clock(person.notified_at, locale)}</td>
                <td className="py-1.5 pe-3 tabular-nums">{clock(person.reminded_at, locale)}</td>
                <td className="py-1.5">
                  {person.status && (
                    <span
                      className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS[person.status].tone}`}
                    >
                      {tr(STATUS[person.status].label)}
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </li>
  )
}

/** Starts a check right now for chosen people, to try the flow end to end. */
export function TestTab() {
  const { tr } = useTr()
  const [search, setSearch] = useState('')
  const { data: users } = useUsers(search)
  const { data: rounds } = useTestRounds()
  const start = useStartTestRound()
  const [chosen, setChosen] = useState<number[]>([])
  const [windowMinutes, setWindowMinutes] = useState('10')
  const [reminderMinutes, setReminderMinutes] = useState('5')
  // Administrators review checks; they are not asked for one.
  const people = users?.items.filter((u) => u.role !== 'admin') ?? []

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    start.mutate({
      user_ids: chosen,
      window_minutes: Number(windowMinutes),
      reminder_minutes: Number(reminderMinutes),
    })
  }

  return (
    <div className="space-y-6">
      <form onSubmit={onSubmit} className="rounded-xl border border-neutral-200 bg-white p-4">
        <h2 className="font-semibold text-neutral-900">{tr('Send a test check now')}</h2>
        <p className="mt-1 text-sm text-neutral-600">
          {tr(
            'The people you choose are notified at once, reminded, and marked as missed when the time runs out - exactly as at a shift, without waiting for one. A test is not counted in the compliance report. A photo sent in answer to it is analysed like any other.',
          )}
        </p>

        <fieldset className="mt-4">
          <legend className="mb-1 text-sm font-medium text-neutral-700">
            {tr('Who to ask *')}{' '}
            <span className="font-normal text-neutral-500">
              {tr('({count} chosen)', { count: chosen.length })}
            </span>
          </legend>
          <div className="mb-2">
            <TextField
              label={tr('Search people')}
              type="search"
              placeholder={tr('Name or username')}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <div className="max-h-64 overflow-y-auto rounded-lg border border-neutral-200 p-2">
            {people.map((person) => {
              const excused = !person.is_active || person.area_check_exempt
              return (
                <label
                  key={person.id}
                  className="flex items-center gap-2 px-1 py-1.5 text-sm text-neutral-800"
                >
                  <input
                    type="checkbox"
                    className="size-4 accent-secondary-600"
                    checked={chosen.includes(person.id)}
                    onChange={(e) =>
                      setChosen(
                        e.target.checked
                          ? [...chosen, person.id]
                          : chosen.filter((id) => id !== person.id),
                      )
                    }
                  />
                  <span className="flex-1">{person.full_name}</span>
                  {excused && (
                    <span className="text-xs text-neutral-500">
                      {person.is_active
                        ? tr('Excused - will not be asked')
                        : tr('Deactivated - will not be asked')}
                    </span>
                  )}
                </label>
              )
            })}
            {!users && <p className="p-2 text-sm text-neutral-500">{tr('Loading…')}</p>}
            {users && people.length === 0 && (
              <p className="p-2 text-sm text-neutral-500">{tr('Nobody matches.')}</p>
            )}
          </div>
        </fieldset>

        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <TextField
            label={tr('Open for (minutes) *')}
            type="number"
            min={2}
            max={240}
            required
            value={windowMinutes}
            onChange={(e) => setWindowMinutes(e.target.value)}
          />
          <TextField
            label={tr('Remind after (minutes) *')}
            type="number"
            min={1}
            max={239}
            required
            hint={tr('Must be less than the time it is open for.')}
            value={reminderMinutes}
            onChange={(e) => setReminderMinutes(e.target.value)}
          />
        </div>

        <div className="mt-3">
          <ErrorNote>{start.isError && errorMessage(start.error)}</ErrorNote>
        </div>
        {start.data && start.data.skipped.length > 0 && (
          <p className="mt-3 rounded-lg bg-neutral-100 px-3 py-2 text-sm text-neutral-700">
            {tr('Not asked:')}{' '}
            {start.data.skipped.map((p) => `${p.full_name} (${p.skipped_reason})`).join(', ')}.
          </p>
        )}
        <Button className="mt-4" type="submit" disabled={chosen.length === 0 || start.isPending}>
          {start.isPending ? tr('Sending…') : tr('Send test check now')}
        </Button>
      </form>

      <section>
        <h2 className="mb-2 text-sm font-semibold tracking-wide text-neutral-500 uppercase">
          {tr('Recent tests')}
        </h2>
        {rounds?.length === 0 && <EmptyState>{tr('No test has been sent yet.')}</EmptyState>}
        <ul className="space-y-3">
          {rounds?.map((round) => (
            <RoundCard key={round.id} round={round} />
          ))}
        </ul>
      </section>
    </div>
  )
}
