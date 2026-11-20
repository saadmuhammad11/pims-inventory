import { useState } from 'react'
import { Outlet } from 'react-router'

import { Assistant } from '@/components/Assistant'
import { NotificationPrompt } from '@/components/NotificationPrompt'
import { PoweredBy } from '@/components/PoweredBy'
import { Sidebar } from '@/components/Sidebar'
import { TopBar } from '@/components/TopBar'

export function AppLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false)

  return (
    <div className="flex h-full bg-neutral-100 text-neutral-900">
      <Sidebar open={sidebarOpen} onClose={() => setSidebarOpen(false)} />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar onMenuClick={() => setSidebarOpen(true)} />
        {/* A container, with its padding published as --page-pad, so a page can
            run one block edge to edge (see .page-bleed in index.css). */}
        <main className="@container flex-1 overflow-y-auto p-4 [--page-pad:1rem] sm:p-6 sm:[--page-pad:1.5rem] lg:p-8 lg:[--page-pad:2rem]">
          {/* Room at the bottom so the assistant's button never covers the last row. */}
          <div className="mx-auto max-w-6xl pb-16">
            <NotificationPrompt />
            <Outlet />
          </div>
        </main>
        {/* The sidebar carries the mark; where it is a closed drawer (phones), show it here. */}
        <PoweredBy className="shrink-0 border-t border-neutral-200 bg-white py-1.5 lg:hidden" />
      </div>
      <Assistant />
    </div>
  )
}
