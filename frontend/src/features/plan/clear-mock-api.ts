// The in-memory stand-in for POST /api/v1/plans/current/clear (#139), only
// used with VITE_MOCK_API=true. TODO(#138): remove once the endpoint exists.
import type { Plan } from './api'

/**
 * The plans after clearing: the confirmed plan keeps its days before today
 * (and is gone if it has none), and the draft is deleted. The freed packs
 * return to the freezer by themselves, as the mock assigns packs on read.
 */
export function clearedPlans(
  active: Plan | null,
  todayDay: string
): {
  active: Plan | null
  draft: null
} {
  const kept = (active?.days ?? []).filter((day) => day.date < todayDay)
  return {
    active:
      active && kept.length > 0
        ? {
            ...active,
            lastDay: kept[kept.length - 1].date,
            days: kept
          }
        : null,
    draft: null
  }
}
