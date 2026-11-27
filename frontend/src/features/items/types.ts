// Mirrors the OpenAPI schemas ItemSummary, ItemDetail, ItemSaved, PhotoRead.
import type { Department } from '@/features/auth/types'
import type { ConditionAssessment } from '@/features/conditionRatings/api'
import type { Location } from '@/features/reference/api'

export type ItemStatus = 'in_use' | 'in_store' | 'under_repair' | 'condemned' | 'disposed'
export type PhotoKind = 'product' | 'label' | 'other'
export type CustomValue = string | number | boolean

export interface Photo {
  id: number
  item_id: number | null
  kind: PhotoKind
  is_primary: boolean
}

export interface ItemSummary {
  id: number
  asset_id: string
  name: string
  category: { id: number; name: string; code: string }
  department: Department
  location: Location | null
  status: ItemStatus
  condition_rating: number | null
  manufacturer: string | null
  model: string | null
  serial_number: string | null
  warranty_expiry: string | null
  primary_photo_id: number | null
  is_locked: boolean
  /** Came from a bulk import; with no primary photo it still needs photographing. */
  is_imported: boolean
  /** Repaired often enough recently that replacement should be considered. */
  is_replacement_candidate: boolean
  created_at: string
}

export interface ItemDetail extends ItemSummary {
  description: string | null
  manufacture_date: string | null
  purchase_date: string | null
  purchase_cost: string | null
  supplier: string | null
  po_invoice_number: string | null
  funding_source: string | null
  custodian_user: { id: number; full_name: string } | null
  custodian_name: string | null
  custom_fields: Record<string, CustomValue>
  /** What AI suggested per field, and whether the user changed it before saving. */
  ai_filled_fields: Record<string, { value: CustomValue; confidence: number; user_changed: boolean }>
  notes: string | null
  created_by: { id: number; full_name: string }
  updated_at: string
  locked_at: string | null
  deleted_at: string | null
  photos: Photo[]
  repair_count: number
  open_repair_count: number
  total_repair_cost: string
  recent_repair_count: number
  /** Status changes / transfers waiting for an administrator. */
  pending_requests: ChangeRequest[]
  can_edit: boolean
  /** Who rated the condition (experts only), whether a rating is awaited,
   * and whether this user may rate it. */
  condition_assessment?: ConditionAssessment | null
}

// --- lifecycle (mirrors schemas/lifecycle.py) -----------------------------------

interface Person {
  id: number
  full_name: string
}

export interface ChangeRequest {
  id: number
  item: { id: number; asset_id: string; name: string }
  request_type: 'status_change' | 'transfer'
  /** approved = already applied to the item; pending = waiting for an administrator. */
  status: 'pending' | 'approved' | 'rejected' | 'cancelled'
  reason: string
  requested_by: Person
  requested_at: string
  from_status: ItemStatus | null
  target_status: ItemStatus | null
  from_department: Department | null
  from_location: Location | null
  to_department: Department | null
  to_location: Location | null
  decided_by: Person | null
  decided_at: string | null
  decision_remarks: string | null
}

export interface Repair {
  id: number
  item_id: number
  repair_date: string
  issue: string
  action_taken: string | null
  technician: string | null
  /** The company responsible, and the days it was called and came (YYYY-MM-DD). */
  vendor: string | null
  vendor_called_on: string | null
  vendor_attended_on: string | null
  cost: string | null
  downtime_days: number | null
  is_open: boolean
  logged_by: Person
  created_at: string
  closed_at: string | null
  closed_by: Person | null
}

export interface TransferEntry {
  id: number
  from_department: Department
  from_location: Location | null
  to_department: Department
  to_location: Location | null
  reason: string | null
  transferred_by: Person
  transferred_at: string
  requested_by: Person | null
}

export interface StatusEntry {
  id: number
  old_status: ItemStatus | null
  new_status: ItemStatus
  reason: string | null
  changed_by: Person
  changed_at: string
  requested_by: Person | null
}

export interface AuditEntry {
  id: number
  action: 'create' | 'update' | 'delete'
  user: Person | null
  created_at: string
  changes: { field: string; before: unknown; after: unknown }[]
}

export interface ItemSaved extends ItemDetail {
  duplicate_warnings: ItemSummary[]
}

export interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export type SheetLayout = 'a4_21' | 'a4_24' | 'a4_14'
