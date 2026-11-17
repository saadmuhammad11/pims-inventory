import type { ReactNode } from 'react'
import { NavLink } from 'react-router'

import {
  ApprovalIcon,
  BellIcon,
  BuildingIcon,
  CategoryIcon,
  CloseIcon,
  DashboardIcon,
  InventoryIcon,
  PlusIcon,
  ReportIcon,
  UploadIcon,
  UsersIcon,
} from '@/components/icons'
import type { Permission } from '@/features/auth/types'
import { useAlertSummary } from '@/features/alerts/api'
import { useAuth } from '@/features/auth/useAuth'
import { useChangeRequests } from '@/features/lifecycle/api'

interface NavItem {
  to: string
  label: string
  icon: ReactNode
  end?: boolean
  /** Hidden unless the user holds this permission. */
  permission?: Permission
  /** Shows a count next to the label. */
  badge?: 'approvals' | 'alerts'
}

interface NavSection {
  title?: string
  items: NavItem[]
}

const NAV: NavSection[] = [
  {
    items: [
      { to: '/', label: 'Dashboard', icon: <DashboardIcon />, end: true },
      {
        to: '/inventory',
        label: 'Inventory',
        icon: <InventoryIcon />,
        end: true,
        permission: 'inventory:view',
      },
      { to: '/inventory/new', label: 'Add item', icon: <PlusIcon />, permission: 'items:create' },
    ],
  },
  {
    title: 'Administration',
    items: [
      {
        to: '/admin/approvals',
        label: 'Approvals',
        icon: <ApprovalIcon />,
        permission: 'status:approve',
        badge: 'approvals',
      },
      {
        to: '/alerts',
        label: 'Alerts',
        icon: <BellIcon />,
        permission: 'alerts:manage',
        badge: 'alerts',
      },
      {
        to: '/admin/reports',
        label: 'Reports',
        icon: <ReportIcon />,
        permission: 'exports:create',
      },
      {
        to: '/admin/import',
        label: 'Import',
        icon: <UploadIcon />,
        permission: 'items:import',
      },
      { to: '/admin/users', label: 'Users', icon: <UsersIcon />, permission: 'users:manage' },
      {
        to: '/admin/categories',
        label: 'Categories & fields',
        icon: <CategoryIcon />,
        permission: 'reference:manage',
      },
      {
        to: '/admin/departments',
        label: 'Departments & locations',
        icon: <BuildingIcon />,
        permission: 'reference:manage',
      },
    ],
  },
]

interface SidebarProps {
  open: boolean
  onClose: () => void
}

/** Fixed column on desktop (lg+), slide-in drawer on phones and tablets. */
export function Sidebar({ open, onClose }: SidebarProps) {
  const { can } = useAuth()
  // Number of requests waiting for this administrator.
  const approvals = useChangeRequests('pending', can('status:approve')).data?.total ?? 0

  // Alerts nobody has acknowledged yet (the same number as the bell).
  const alerts = useAlertSummary(can('alerts:manage')).data?.open ?? 0
  const badges = { approvals, alerts }

  const sections = NAV.map((section) => ({
    ...section,
    items: section.items.filter((item) => !item.permission || can(item.permission)),
  })).filter((section) => section.items.length > 0)

  return (
    <>
      {open && (
        <div
          className="fixed inset-0 z-30 bg-slate-900/50 lg:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-emerald-900 text-emerald-50 transition-transform duration-200 lg:static lg:translate-x-0 ${
          open ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-16 items-center justify-between px-5">
          <div>
            <div className="text-lg font-semibold tracking-tight">PIMS Inventory</div>
            <div className="text-xs text-emerald-200/80">Pakistan Institute of Medical Sciences</div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="-mr-2 rounded-md p-2 text-emerald-100 hover:bg-emerald-800 lg:hidden"
            aria-label="Close menu"
          >
            <CloseIcon />
          </button>
        </div>

        <nav className="flex-1 space-y-6 overflow-y-auto px-3 py-4" aria-label="Main">
          {sections.map((section) => (
            <div key={section.title ?? 'main'} className="space-y-1">
              {section.title && (
                <div className="px-3 pb-1 text-xs font-semibold tracking-wider text-emerald-300/80 uppercase">
                  {section.title}
                </div>
              )}
              {section.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  onClick={onClose}
                  className={({ isActive }) =>
                    `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                      isActive
                        ? 'bg-emerald-800 text-white'
                        : 'text-emerald-100 hover:bg-emerald-800/60 hover:text-white'
                    }`
                  }
                >
                  {item.icon}
                  {item.label}
                  {item.badge && badges[item.badge] > 0 && (
                    <span className="ml-auto rounded-full bg-amber-400 px-2 py-0.5 text-xs font-semibold text-amber-950">
                      {badges[item.badge]}
                    </span>
                  )}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
      </aside>
    </>
  )
}
