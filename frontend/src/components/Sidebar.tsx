import type { ReactNode } from 'react'
import { NavLink } from 'react-router'

import {
  ApprovalIcon,
  BellIcon,
  BuildingIcon,
  CameraIcon,
  CategoryIcon,
  ChecklistIcon,
  CloseIcon,
  DashboardIcon,
  InventoryIcon,
  PlusIcon,
  ReportIcon,
  UploadIcon,
  HistoryIcon,
  UsersIcon,
  WrenchIcon,
} from '@/components/icons'
import type { Permission } from '@/features/auth/types'
import { useAlertSummary } from '@/features/alerts/api'
import { useMyIssues, useReviewSummary } from '@/features/areaChecks/review'
import { useAuth } from '@/features/auth/useAuth'
import { useChangeRequests } from '@/features/lifecycle/api'
import { useMaintenanceSummary } from '@/features/maintenance/api'
import { PimsLogo } from '@/components/PimsLogo'
import { PoweredBy } from '@/components/PoweredBy'

interface NavItem {
  to: string
  label: string
  icon: ReactNode
  end?: boolean
  /** Hidden unless the user holds this permission. */
  permission?: Permission
  /** Hidden when the user holds this one (a wider version of the page exists). */
  unless?: Permission
  /** Shows a count next to the label. */
  badge?: 'approvals' | 'alerts' | 'maintenance' | 'review' | 'myIssues'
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
      {
        to: '/maintenance',
        label: 'Maintenance records',
        icon: <WrenchIcon />,
        permission: 'inventory:view',
        badge: 'maintenance',
      },
    ],
  },
  {
    title: 'Area Checks',
    items: [
      // Administrators review checks; they are not asked to send them.
      {
        to: '/area-checks/submit',
        label: 'Submit check',
        icon: <CameraIcon />,
        permission: 'area_checks:submit',
        unless: 'area_checks:review',
      },
      {
        to: '/area-checks/history',
        label: 'My history',
        icon: <HistoryIcon />,
        permission: 'area_checks:submit',
        unless: 'area_checks:review',
      },
      {
        to: '/area-checks/my-issues',
        label: 'My issues',
        icon: <WrenchIcon />,
        permission: 'area_checks:submit',
        unless: 'area_checks:review',
        badge: 'myIssues',
      },
      {
        to: '/area-checks/review',
        label: 'Review queue',
        icon: <ApprovalIcon />,
        permission: 'area_checks:review',
        badge: 'review',
      },
      {
        to: '/area-checks/issues',
        label: 'Issues',
        icon: <WrenchIcon />,
        permission: 'area_checks:review',
      },
      {
        to: '/area-checks/compliance',
        label: 'Compliance',
        icon: <ReportIcon />,
        permission: 'area_checks:review',
      },
      {
        to: '/area-checks/settings',
        label: 'Checklist settings',
        icon: <ChecklistIcon />,
        permission: 'area_checks:manage',
      },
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
      {
        to: '/admin/activity',
        label: 'Activity log',
        icon: <HistoryIcon />,
        permission: 'audit:view',
      },
      { to: '/admin/users', label: 'Users', icon: <UsersIcon />, permission: 'users:manage' },
      {
        to: '/admin/users',
        label: 'My team',
        icon: <UsersIcon />,
        permission: 'users:manage_department',
        unless: 'users:manage',
      },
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
  // Maintenance already past its deadline, for what this user may see.
  const maintenance = useMaintenanceSummary(can('inventory:view')).data?.overdue ?? 0
  // Flags waiting for a decision; issues assigned to this person.
  const review = useReviewSummary(can('area_checks:review')).data?.pending ?? 0
  const myIssues =
    useMyIssues(can('area_checks:submit') && !can('area_checks:review')).data?.total ?? 0
  const badges = { approvals, alerts, maintenance, review, myIssues }

  const sections = NAV.map((section) => ({
    ...section,
    // A department manager's section is about their department, not the hospital.
    title:
      section.title === 'Administration' && !can('inventory:view_all')
        ? 'My department'
        : section.title,
    items: section.items.filter(
      (item) => (!item.permission || can(item.permission)) && !(item.unless && can(item.unless)),
    ),
  })).filter((section) => section.items.length > 0)

  return (
    <>
      {open && (
        <div
          className="fixed inset-0 z-30 bg-neutral-900/50 lg:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-primary-800 text-white transition-transform duration-200 lg:static lg:translate-x-0 ${
          open ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-16 items-center justify-between px-5">
          <div className="flex min-w-0 items-center gap-3">
            <PimsLogo className="size-10" />
            <div className="min-w-0">
              <div className="text-base font-semibold tracking-tight">PIMS Inventory</div>
              <div className="text-[11px] leading-tight text-primary-200">
                Pakistan Institute of Medical Sciences
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="-mr-2 rounded-md p-2 text-primary-100 hover:bg-primary-700 lg:hidden"
            aria-label="Close menu"
          >
            <CloseIcon />
          </button>
        </div>

        <nav className="flex-1 space-y-6 overflow-y-auto px-3 py-4" aria-label="Main">
          {sections.map((section) => (
            <div key={section.title ?? 'main'} className="space-y-1">
              {section.title && (
                <div className="px-3 pb-1 text-xs font-semibold tracking-wider text-accent/80 uppercase">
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
                        ? 'bg-secondary-600 text-white'
                        : 'text-primary-100 hover:bg-primary-700/60 hover:text-white'
                    }`
                  }
                >
                  {item.icon}
                  {item.label}
                  {item.badge && badges[item.badge] > 0 && (
                    <span className="ml-auto rounded-full bg-warning-400 px-2 py-0.5 text-xs font-semibold text-warning-950">
                      {badges[item.badge]}
                    </span>
                  )}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <PoweredBy onDark className="shrink-0 border-t border-primary-700 py-3" />
      </aside>
    </>
  )
}
