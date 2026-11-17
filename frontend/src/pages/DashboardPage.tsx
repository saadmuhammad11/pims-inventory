import { AdminDashboard } from '@/pages/dashboard/AdminDashboard'

/** One dashboard for every role; the API limits it to what the user may see. */
export function DashboardPage() {
  return <AdminDashboard />
}
