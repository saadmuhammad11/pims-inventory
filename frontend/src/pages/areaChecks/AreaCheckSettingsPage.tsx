import { useState } from 'react'
import { useSearchParams } from 'react-router'

import { PageHeader } from '@/components/PageHeader'
import { msg, useTr } from '@/lib/i18n/tr'
import { AreaTypesTab } from '@/pages/areaChecks/settings/AreaTypesTab'
import { ChecklistTab } from '@/pages/areaChecks/settings/ChecklistTab'
import { PeopleTab } from '@/pages/areaChecks/settings/PeopleTab'
import { TestTab } from '@/pages/areaChecks/settings/TestTab'
import { TimingTab } from '@/pages/areaChecks/settings/TimingTab'

const TABS = [
  { id: 'checklist', label: msg('Checklist') },
  { id: 'areas', label: msg('Area types') },
  { id: 'timing', label: msg('Shifts & timing') },
  { id: 'people', label: msg('People') },
  { id: 'test', label: msg('Test a check') },
] as const

type TabId = (typeof TABS)[number]['id']

export function AreaCheckSettingsPage() {
  const { tr } = useTr()
  const [params] = useSearchParams()
  const wanted = params.get('tab')
  const [tab, setTab] = useState<TabId>(
    TABS.some((t) => t.id === wanted) ? (wanted as TabId) : 'checklist',
  )

  return (
    <>
      <PageHeader
        title={tr('Checklist settings')}
        description={tr('What is checked in each photo, where, when, and who is asked.')}
      />
      <div
        role="tablist"
        aria-label={tr('Settings')}
        className="mb-6 flex gap-1 overflow-x-auto border-b border-neutral-200"
      >
        {TABS.map(({ id, label }) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={`-mb-px shrink-0 border-b-2 px-4 py-2.5 text-sm font-medium ${
              tab === id
                ? 'border-secondary-600 text-primary-800'
                : 'border-transparent text-neutral-600 hover:text-neutral-900'
            }`}
          >
            {tr(label)}
          </button>
        ))}
      </div>
      {tab === 'checklist' && <ChecklistTab />}
      {tab === 'areas' && <AreaTypesTab />}
      {tab === 'timing' && <TimingTab />}
      {tab === 'people' && <PeopleTab />}
      {tab === 'test' && <TestTab />}
    </>
  )
}
