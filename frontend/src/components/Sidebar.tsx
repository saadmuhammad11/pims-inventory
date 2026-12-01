import { type ReactNode, useEffect } from 'react'
import { NavLink } from 'react-router'

import {
  ApprovalIcon,
  BellIcon,
  BuildingIcon,
  CameraIcon,
  CategoryIcon,
  ListIcon,
  ChecklistIcon,
  CloseIcon,
  DashboardIcon,
  InventoryIcon,
  PlusIcon,
  ScanIcon,
  StockTakeIcon,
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
import { isRater, useRatingSummary } from '@/features/conditionRatings/api'
import { useChangeRequests } from '@/features/lifecycle/api'
import { useMaintenanceSummary } from '@/features/maintenance/api'
import { usePmSummary } from '@/features/pm/api'
import { useTicketSummary } from '@/features/tickets/api'
import { PimsLogo, SYSTEM_NAME } from '@/components/PimsLogo'
import { PoweredBy } from '@/components/PoweredBy'
import { type StaffText, useShellText } from '@/lib/i18n/staffText'

interface NavItem {
  to: string
  label: string
  /** The label staff and managers see, in their language (see staffText). */
  text?: keyof StaffText
  icon: ReactNode
  end?: boolean
  /** Hidden unless the user holds this permission. */
  permission?: Permission
  /** Hidden when the user holds this one (a wider version of the page exists). */
  unless?: Permission
  /** Shows a count next to the label. */
  badge?:
    | 'approvals'
    | 'alerts'
    | 'maintenance'
    | 'pm'
    | 'tickets'
    | 'review'
    | 'myIssues'
    | 'conditionRatings'
  /** Only for people who rate condition: administrators and category experts. */
  ratersOnly?: boolean
}

interface NavSection {
  title?: string
  text?: keyof StaffText
  items: NavItem[]
}

const NAV: NavSection[] = [
  {
    items: [
      { to: '/', label: 'Dashboard', text: 'navDashboard', icon: <DashboardIcon />, end: true },
      {
        to: '/scan',
        label: 'Scan',
        text: 'navScan',
        icon: <ScanIcon />,
        permission: 'inventory:view',
      },
      {
        to: '/verifications',
        label: 'Stock-take',
        text: 'navStockTake',
        icon: <StockTakeIcon />,
        permission: 'verifications:manage',
      },
      {
        to: '/inventory',
        label: 'Inventory',
        text: 'navInventory',
        icon: <InventoryIcon />,
        end: true,
        permission: 'inventory:view',
      },
      {
        to: '/inventory/new',
        label: 'Add item',
        text: 'navAddItem',
        icon: <PlusIcon />,
        permission: 'items:create',
      },
      {
        to: '/maintenance',
        end: true,
        label: 'Maintenance records',
        text: 'navMaintenance',
        icon: <WrenchIcon />,
        permission: 'inventory:view',
        badge: 'maintenance',
      },
      {
        to: '/tickets',
        label: 'Fault tickets',
        text: 'navTickets',
        icon: <WrenchIcon />,
        permission: 'inventory:view',
        badge: 'tickets',
      },
      {
        to: '/condition-ratings',
        label: 'Condition ratings',
        text: 'navConditionRatings',
        icon: <ChecklistIcon />,
        permission: 'inventory:view',
        ratersOnly: true,
        badge: 'conditionRatings',
      },
      {
        to: '/stores',
        label: 'Store catalogue',
        text: 'navStores',
        icon: <ListIcon />,
        permission: 'stores:view',
      },
      {
        to: '/maintenance/planned',
        label: 'Planned maintenance',
        text: 'navPlannedMaintenance',
        icon: <ChecklistIcon />,
        permission: 'inventory:view',
        badge: 'pm',
      },
    ],
  },
  {
    title: 'Area Checks',
    text: 'navAreaChecks',
    items: [
      // Administrators review checks; they are not asked to send them.
      {
        to: '/area-checks/submit',
        label: 'Submit check',
        text: 'navSubmitCheck',
        icon: <CameraIcon />,
        permission: 'area_checks:submit',
        unless: 'area_checks:review',
      },
      {
        to: '/area-checks/history',
        label: 'My history',
        text: 'navMyHistory',
        icon: <HistoryIcon />,
        permission: 'area_checks:submit',
        unless: 'area_checks:review',
      },
      {
        to: '/area-checks/my-issues',
        label: 'My issues',
        text: 'navMyIssues',
        icon: <WrenchIcon />,
        permission: 'area_checks:submit',
        unless: 'area_checks:review',
        badge: 'myIssues',
      },
      {
        to: '/area-checks/review',
        label: 'Review queue',
        text: 'navReviewQueue',
        icon: <ApprovalIcon />,
        permission: 'area_checks:review',
        badge: 'review',
      },
      {
        to: '/area-checks/issues',
        label: 'Issues',
        text: 'navIssues',
        icon: <WrenchIcon />,
        permission: 'area_checks:review',
      },
      {
        to: '/area-checks/compliance',
        label: 'Compliance',
        text: 'navCompliance',
        icon: <ReportIcon />,
        permission: 'area_checks:review',
      },
      {
        to: '/area-checks/settings',
        label: 'Checklist settings',
        text: 'navChecklistSettings',
        icon: <ChecklistIcon />,
        permission: 'area_checks:manage',
      },
    ],
  },
  {
    title: 'Administration',
    text: 'navAdministration',
    items: [
      {
        to: '/admin/approvals',
        label: 'Approvals',
        text: 'navApprovals',
        icon: <ApprovalIcon />,
        permission: 'status:approve',
        badge: 'approvals',
      },
      {
        to: '/alerts',
        label: 'Alerts',
        text: 'navAlerts',
        icon: <BellIcon />,
        permission: 'alerts:manage',
        badge: 'alerts',
      },
      {
        to: '/admin/reports',
        label: 'Reports',
        text: 'navReports',
        icon: <ReportIcon />,
        permission: 'exports:create',
      },
      {
        to: '/admin/contracts',
        label: 'Service contracts',
        text: 'navContracts',
        icon: <ApprovalIcon />,
        permission: 'contracts:manage',
      },
      {
        to: '/admin/downtime',
        label: 'Equipment downtime',
        text: 'navDowntime',
        icon: <WrenchIcon />,
        permission: 'reports:view',
      },
      {
        to: '/admin/replacement-plan',
        label: 'Replacement plan',
        text: 'navReplacementPlan',
        icon: <InventoryIcon />,
        permission: 'reports:view',
      },
      {
        to: '/admin/import',
        label: 'Import',
        text: 'navImport',
        icon: <UploadIcon />,
        permission: 'items:import',
      },
      {
        to: '/admin/activity',
        label: 'Activity log',
        text: 'navActivityLog',
        icon: <HistoryIcon />,
        permission: 'audit:view',
      },
      {
        to: '/admin/users',
        label: 'Users',
        text: 'navUsers',
        icon: <UsersIcon />,
        permission: 'users:manage',
      },
      {
        to: '/admin/users',
        label: 'My team',
        text: 'navMyTeam',
        icon: <UsersIcon />,
        permission: 'users:manage_department',
        unless: 'users:manage',
      },
      {
        to: '/admin/categories',
        label: 'Categories & fields',
        text: 'navCategories',
        icon: <CategoryIcon />,
        permission: 'reference:manage',
      },
      {
        to: '/admin/lists',
        label: 'Lists',
        text: 'navLists',
        icon: <ListIcon />,
        permission: 'reference:manage',
      },
      {
        to: '/admin/departments',
        label: 'Departments & locations',
        text: 'navDepartments',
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
  const { can, user } = useAuth()
  const rater = isRater(user, can)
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
  const pm = usePmSummary(can('inventory:view')).data?.overdue ?? 0
  const ticketCounts = useTicketSummary(can('inventory:view')).data
  const tickets = (ticketCounts?.unassigned ?? 0) + (ticketCounts?.assigned_to_me ?? 0)
  const conditionRatings = useRatingSummary(rater).data?.pending ?? 0
  const badges = { approvals, alerts, maintenance, pm, tickets, review, myIssues, conditionRatings }

  // The menu in the language chosen in the top bar.
  const { t, language, dir } = useShellText(
    can('area_checks:submit') && !can('area_checks:review'),
  )
  const sections = NAV.map((section) => {
    // A department manager's section is about their department, not the hospital.
    const mine = section.title === 'Administration' && !can('inventory:view_all')
    return {
      key: section.title ?? 'main',
      title: mine ? t.navMyDepartment : section.text ? t[section.text] : section.title,
      items: section.items
        .filter(
          (item) =>
            (!item.permission || can(item.permission)) &&
            !(item.unless && can(item.unless)) &&
            (!item.ratersOnly || rater),
        )
        .map((item) => ({ ...item, label: item.text ? t[item.text] : item.label })),
    }
  }).filter((section) => section.items.length > 0)

  // Escape closes the drawer.
  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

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
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-primary-800 text-white transition-[transform,visibility] duration-200 lg:visible lg:static lg:translate-x-0 ${
          // Closed, the drawer is off screen: `invisible` also keeps the
          // keyboard and screen readers out of it.
          open ? 'visible translate-x-0' : 'invisible -translate-x-full'
        }`}
      >
        <div className="flex h-16 items-center justify-between px-5">
          <div className="flex min-w-0 items-center gap-3">
            <PimsLogo className="size-10" />
            <div className="min-w-0" title={t.hospitalName}>
              {/* The system's name, and what it stands for. */}
              <div className="text-xl leading-tight font-bold tracking-wide">PAMS</div>
              <div className="text-[11px] leading-tight text-primary-200" dir="ltr">
                {SYSTEM_NAME}
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="-mr-2 rounded-md p-2 text-primary-100 hover:bg-primary-700 lg:hidden"
            aria-label={t.navClose}
          >
            <CloseIcon />
          </button>
        </div>

        <nav
          className="flex-1 space-y-6 overflow-y-auto px-3 py-4"
          aria-label={t.navMain}
          lang={language}
          dir={dir}
        >
          {sections.map((section) => (
            <div key={section.key} className="space-y-1">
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
                    <span className="ms-auto rounded-full bg-warning-400 px-2 py-0.5 text-xs font-semibold text-warning-950">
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
