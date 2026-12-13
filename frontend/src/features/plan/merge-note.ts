// The note on a draft that will be merged into the confirmed plan (#85).

import { t } from '@/lib/i18n'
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
  const intro = t('plan.mergeNote.intro', {
    period: formatLongPeriod(
      fromToday(merged.firstDay, todayDay),
      merged.lastDay
    )
  })
  if (overwritten.length === 0 && removed.length === 0) {
    return `${intro} ${t('plan.mergeNote.nothingChanged')}`
  }
  if (removed.length === 0) {
    return `${intro} ${t('plan.mergeNote.overwritten', {
      overwritten: range(overwritten)
    })}`
  }
  if (overwritten.length === 0) {
    return `${intro} ${t('plan.mergeNote.removed', {
      removed: range(removed)
    })}`
  }
  return `${intro} ${t('plan.mergeNote.overwrittenAndRemoved', {
    overwritten: range(overwritten),
    removed: range(removed)
  })}`
}
