import { admin } from '@/lib/i18n/ur/admin'
import { areaChecks } from '@/lib/i18n/ur/areaChecks'
import { common } from '@/lib/i18n/ur/common'
import { conditionRatings } from '@/lib/i18n/ur/conditionRatings'
import { dashboard } from '@/lib/i18n/ur/dashboard'
import { items } from '@/lib/i18n/ur/items'
import { planning } from '@/lib/i18n/ur/planning'
import { stores } from '@/lib/i18n/ur/stores'
import { workflow } from '@/lib/i18n/ur/workflow'

/** Every English text the app translates -> its Urdu. One file per area;
 * where two areas translate the same text, the area listed later wins. */
export const UR: Record<string, string> = {
  ...common,
  ...items,
  ...workflow,
  ...dashboard,
  ...admin,
  ...areaChecks,
  ...planning,
  ...conditionRatings,
  ...stores,
}
