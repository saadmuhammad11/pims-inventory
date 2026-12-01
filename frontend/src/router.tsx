import { type ComponentType, lazy, Suspense } from 'react'
import { createBrowserRouter } from 'react-router'

import { PageLoading } from '@/components/PageLoading'
import { RequireAuth } from '@/components/RequireAuth'
import { AppLayout } from '@/layouts/AppLayout'
import { AccountPage } from '@/pages/AccountPage'
import { MyHistoryPage } from '@/pages/areaChecks/MyHistoryPage'
import { SubmitCheckPage } from '@/pages/areaChecks/SubmitCheckPage'
import { InventoryPage } from '@/pages/InventoryPage'
import { ItemDetailPage } from '@/pages/items/ItemDetailPage'
import { LoginPage } from '@/pages/LoginPage'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { NotificationsPage } from '@/pages/NotificationsPage'
import { ScanPage } from '@/pages/scan/ScanPage'

/**
 * A screen whose code is fetched the first time it is opened, so a ward phone
 * does not download the administration screens to take a photo. What stays in
 * the main file: sign-in, the shell, the staff area-check screens (camera and
 * history), Scan (its bundled barcode reader is loaded separately, only on a
 * phone without the browser's own), the inventory list and an item's page.
 */
function page<Name extends string>(load: () => Promise<Record<Name, ComponentType>>, name: Name) {
  return lazy(async () => ({ default: (await load())[name] as ComponentType }))
}

const ActivityLogPage = page(() => import('@/pages/admin/ActivityLogPage'), 'ActivityLogPage')
const AddItemPage = page(() => import('@/pages/items/AddItemPage'), 'AddItemPage')
const AlertsPage = page(() => import('@/pages/AlertsPage'), 'AlertsPage')
const ApprovalsPage = page(() => import('@/pages/admin/ApprovalsPage'), 'ApprovalsPage')
const AreaCheckSettingsPage = page(
  () => import('@/pages/areaChecks/AreaCheckSettingsPage'),
  'AreaCheckSettingsPage',
)
const CategoriesPage = page(() => import('@/pages/admin/CategoriesPage'), 'CategoriesPage')
const ListsPage = page(() => import('@/pages/admin/ListsPage'), 'ListsPage')
const CategoryFieldsPage = page(
  () => import('@/pages/admin/CategoryFieldsPage'),
  'CategoryFieldsPage',
)
const CompliancePage = page(() => import('@/pages/areaChecks/CompliancePage'), 'CompliancePage')
const DashboardPage = page(() => import('@/pages/DashboardPage'), 'DashboardPage')
const EditItemPage = page(() => import('@/pages/items/EditItemPage'), 'EditItemPage')
const DepartmentsPage = page(() => import('@/pages/admin/DepartmentsPage'), 'DepartmentsPage')
const ImportPage = page(() => import('@/pages/admin/ImportPage'), 'ImportPage')
const ImportWizardPage = page(() => import('@/pages/admin/ImportWizardPage'), 'ImportWizardPage')
const IssueDetailPage = page(() => import('@/pages/areaChecks/IssueDetailPage'), 'IssueDetailPage')
const IssuesPage = page(() => import('@/pages/areaChecks/IssuesPage'), 'IssuesPage')
const MaintenancePage = page(() => import('@/pages/MaintenancePage'), 'MaintenancePage')
const PlannedMaintenancePage = page(
  () => import('@/pages/PlannedMaintenancePage'),
  'PlannedMaintenancePage',
)
const MyIssuesPage = page(() => import('@/pages/areaChecks/IssuesPage'), 'MyIssuesPage')
const ReportsPage = page(() => import('@/pages/admin/ReportsPage'), 'ReportsPage')
const DowntimePage = page(() => import('@/pages/admin/DowntimePage'), 'DowntimePage')
const ContractsPage = page(() => import('@/pages/admin/ContractsPage'), 'ContractsPage')
const TicketsPage = page(() => import('@/pages/TicketsPage'), 'TicketsPage')
const TicketPage = page(() => import('@/pages/TicketPage'), 'TicketPage')
const ConditionRatingsPage = page(
  () => import('@/pages/ConditionRatingsPage'),
  'ConditionRatingsPage',
)
const StoresPage = page(() => import('@/pages/StoresPage'), 'StoresPage')
const ContractPage = page(() => import('@/pages/admin/ContractPage'), 'ContractPage')
const ReplacementPlanPage = page(
  () => import('@/pages/admin/ReplacementPlanPage'),
  'ReplacementPlanPage',
)
const ReviewQueuePage = page(() => import('@/pages/areaChecks/ReviewQueuePage'), 'ReviewQueuePage')
const SetupPage = page(() => import('@/pages/SetupPage'), 'SetupPage')
const UsersPage = page(() => import('@/pages/admin/UsersPage'), 'UsersPage')
const VerificationPage = page(() => import('@/pages/scan/VerificationPage'), 'VerificationPage')
const VerificationsPage = page(
  () => import('@/pages/scan/VerificationsPage'),
  'VerificationsPage',
)

export const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  // Public: a device has to get the certificate before it can sign in comfortably.
  {
    path: '/setup',
    element: (
      <Suspense fallback={<PageLoading />}>
        <SetupPage />
      </Suspense>
    ),
  },
  {
    // Everything inside the app shell requires a signed-in user.
    element: (
      <RequireAuth>
        <AppLayout />
      </RequireAuth>
    ),
    children: [
      { index: true, element: <DashboardPage /> },
      {
        path: 'inventory',
        element: (
          <RequireAuth permission="inventory:view">
            <InventoryPage />
          </RequireAuth>
        ),
      },
      {
        path: 'inventory/new',
        element: (
          <RequireAuth permission="items:create">
            <AddItemPage />
          </RequireAuth>
        ),
      },
      {
        path: 'inventory/:id/edit',
        element: (
          <RequireAuth permission="inventory:view">
            <EditItemPage />
          </RequireAuth>
        ),
      },
      {
        path: 'inventory/:id',
        element: (
          <RequireAuth permission="inventory:view">
            <ItemDetailPage />
          </RequireAuth>
        ),
      },
      {
        path: 'scan',
        element: (
          <RequireAuth permission="inventory:view">
            <ScanPage />
          </RequireAuth>
        ),
      },
      {
        path: 'verifications',
        element: (
          <RequireAuth permission="verifications:manage">
            <VerificationsPage />
          </RequireAuth>
        ),
      },
      {
        path: 'verifications/:id',
        element: (
          <RequireAuth permission="verifications:manage">
            <VerificationPage />
          </RequireAuth>
        ),
      },
      { path: 'account', element: <AccountPage /> },
      { path: 'notifications', element: <NotificationsPage /> },
      {
        path: 'tickets',
        element: (
          <RequireAuth permission="inventory:view">
            <TicketsPage />
          </RequireAuth>
        ),
      },
      {
        path: 'stores',
        element: (
          <RequireAuth permission="stores:view">
            <StoresPage />
          </RequireAuth>
        ),
      },
      {
        path: 'condition-ratings',
        element: (
          <RequireAuth permission="inventory:view">
            <ConditionRatingsPage />
          </RequireAuth>
        ),
      },
      {
        path: 'tickets/:id',
        element: (
          <RequireAuth permission="inventory:view">
            <TicketPage />
          </RequireAuth>
        ),
      },
      {
        path: 'maintenance/planned',
        element: (
          <RequireAuth permission="inventory:view">
            <PlannedMaintenancePage />
          </RequireAuth>
        ),
      },
      {
        path: 'maintenance',
        element: (
          <RequireAuth permission="inventory:view">
            <MaintenancePage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/approvals',
        element: (
          <RequireAuth permission="status:approve">
            <ApprovalsPage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/users',
        element: (
          <RequireAuth permission={['users:manage', 'users:manage_department']}>
            <UsersPage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/categories',
        element: (
          <RequireAuth permission="reference:manage">
            <CategoriesPage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/categories/:id',
        element: (
          <RequireAuth permission="reference:manage">
            <CategoryFieldsPage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/lists',
        element: (
          <RequireAuth permission="reference:manage">
            <ListsPage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/departments',
        element: (
          <RequireAuth permission="reference:manage">
            <DepartmentsPage />
          </RequireAuth>
        ),
      },
      {
        path: 'alerts',
        element: (
          <RequireAuth permission="alerts:manage">
            <AlertsPage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/reports',
        element: (
          <RequireAuth permission="exports:create">
            <ReportsPage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/contracts',
        element: (
          <RequireAuth permission="contracts:manage">
            <ContractsPage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/contracts/:id',
        element: (
          <RequireAuth permission="contracts:manage">
            <ContractPage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/downtime',
        element: (
          <RequireAuth permission="reports:view">
            <DowntimePage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/replacement-plan',
        element: (
          <RequireAuth permission="reports:view">
            <ReplacementPlanPage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/activity',
        element: (
          <RequireAuth permission="audit:view">
            <ActivityLogPage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/import',
        element: (
          <RequireAuth permission="items:import">
            <ImportPage />
          </RequireAuth>
        ),
      },
      {
        path: 'admin/import/:id',
        element: (
          <RequireAuth permission="items:import">
            <ImportWizardPage />
          </RequireAuth>
        ),
      },
      {
        path: 'area-checks/submit',
        element: (
          <RequireAuth permission="area_checks:submit">
            <SubmitCheckPage />
          </RequireAuth>
        ),
      },
      {
        path: 'area-checks/history',
        element: (
          <RequireAuth permission="area_checks:submit">
            <MyHistoryPage />
          </RequireAuth>
        ),
      },
      {
        path: 'area-checks/my-issues',
        element: (
          <RequireAuth permission="area_checks:submit">
            <MyIssuesPage />
          </RequireAuth>
        ),
      },
      {
        path: 'area-checks/review',
        element: (
          <RequireAuth permission="area_checks:review">
            <ReviewQueuePage />
          </RequireAuth>
        ),
      },
      {
        path: 'area-checks/issues',
        element: (
          <RequireAuth permission="area_checks:review">
            <IssuesPage />
          </RequireAuth>
        ),
      },
      {
        path: 'area-checks/issues/:id',
        element: (
          <RequireAuth permission="area_checks:submit">
            <IssueDetailPage />
          </RequireAuth>
        ),
      },
      {
        path: 'area-checks/compliance',
        element: (
          <RequireAuth permission="area_checks:review">
            <CompliancePage />
          </RequireAuth>
        ),
      },
      {
        path: 'area-checks/settings',
        element: (
          <RequireAuth permission="area_checks:manage">
            <AreaCheckSettingsPage />
          </RequireAuth>
        ),
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])
