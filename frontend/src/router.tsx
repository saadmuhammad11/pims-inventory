import { createBrowserRouter } from 'react-router'

import { RequireAuth } from '@/components/RequireAuth'
import { AppLayout } from '@/layouts/AppLayout'
import { AccountPage } from '@/pages/AccountPage'
import { AlertsPage } from '@/pages/AlertsPage'
import { ApprovalsPage } from '@/pages/admin/ApprovalsPage'
import { CategoriesPage } from '@/pages/admin/CategoriesPage'
import { CategoryFieldsPage } from '@/pages/admin/CategoryFieldsPage'
import { DepartmentsPage } from '@/pages/admin/DepartmentsPage'
import { ImportPage } from '@/pages/admin/ImportPage'
import { ImportWizardPage } from '@/pages/admin/ImportWizardPage'
import { ActivityLogPage } from '@/pages/admin/ActivityLogPage'
import { MaintenancePage } from '@/pages/MaintenancePage'
import { ReportsPage } from '@/pages/admin/ReportsPage'
import { UsersPage } from '@/pages/admin/UsersPage'
import { AreaCheckSettingsPage } from '@/pages/areaChecks/AreaCheckSettingsPage'
import { CompliancePage } from '@/pages/areaChecks/CompliancePage'
import { IssueDetailPage } from '@/pages/areaChecks/IssueDetailPage'
import { IssuesPage, MyIssuesPage } from '@/pages/areaChecks/IssuesPage'
import { ReviewQueuePage } from '@/pages/areaChecks/ReviewQueuePage'
import { MyHistoryPage } from '@/pages/areaChecks/MyHistoryPage'
import { SubmitCheckPage } from '@/pages/areaChecks/SubmitCheckPage'
import { DashboardPage } from '@/pages/DashboardPage'
import { InventoryPage } from '@/pages/InventoryPage'
import { AddItemPage } from '@/pages/items/AddItemPage'
import { ItemDetailPage } from '@/pages/items/ItemDetailPage'
import { LoginPage } from '@/pages/LoginPage'
import { NotFoundPage } from '@/pages/NotFoundPage'
import { NotificationsPage } from '@/pages/NotificationsPage'
import { SetupPage } from '@/pages/SetupPage'

export const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  // Public: a device has to get the certificate before it can sign in comfortably.
  { path: '/setup', element: <SetupPage /> },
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
        path: 'inventory/:id',
        element: (
          <RequireAuth permission="inventory:view">
            <ItemDetailPage />
          </RequireAuth>
        ),
      },
      { path: 'account', element: <AccountPage /> },
      { path: 'notifications', element: <NotificationsPage /> },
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
