// The note on a draft that will be merged into the confirmed plan (#85).
import type { Plan, PlanDay } from './api'
import { formatLongPeriod, fromToday } from './dates'

function range(days: PlanDay[]) {
  return formatLongPeriod(days[0].date, days[days.length - 1].date)
}

/**
 * Says what confirming the draft does: the merged plan's period from today
 * on, and which dates in the earlier plan are overwritten or removed, if any.
 */
export function mergeNote(
  merged: Plan,
  overwritten: PlanDay[],
  removed: PlanDay[],
  todayDay: string
): string {
  const intro = `När denna plan bekräftas så läggs det ihop med tidigare plan. Den nya planen sträcker sig ${formatLongPeriod(fromToday(merged.firstDay, todayDay), merged.lastDay)}.`
  if (overwritten.length === 0 && removed.length === 0) {
    return `${intro} Inga datum i din tidigare plan skrivs över eller tas bort.`
  }
  if (removed.length === 0) {
    return `${intro} Planeringen ${range(overwritten)} i din tidigare plan skrivs över.`
  }
  if (overwritten.length === 0) {
    return `${intro} Planeringen ${range(removed)} i din tidigare plan tas bort.`
  }
  return `${intro} Planeringen ${range(overwritten)} i din tidigare plan skrivs över, och planeringen ${range(removed)} tas bort.`
}
