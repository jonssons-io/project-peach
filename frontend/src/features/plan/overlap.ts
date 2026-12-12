// Starting a new plan early (#85). A household has one confirmed plan, and
// confirming a new plan merges it into that one. The new plan's days replace
// the confirmed plan's days in its period. The confirmed days after it are
// kept by default ("keep later dinners"), or removed when the household
// unticks that. Days between the two plans, when there is a gap, join the
// plan with no dinner. Example: with 1–31 Dec confirmed, confirming 13–20 Dec
// gives one plan 1–31 Dec, with 13–20 Dec new and 21–31 Dec kept or removed.
import type { Plan, PlanDay, PlanPeriod } from './api'
import { addDays, daysOf } from './dates'

/** Whether two periods share at least one day. */
export function overlaps(a: PlanPeriod, b: PlanPeriod): boolean {
  return a.firstDay <= b.lastDay && b.firstDay <= a.lastDay
}

/** What confirming a new period does to the confirmed plan's days. */
export type Overlap = {
  /** Confirmed days in the new period, which the new plan replaces. */
  overwritten: PlanDay[]
  /** Confirmed days after the new period, kept or removed. */
  later: PlanDay[]
}

export function overlapOf(period: PlanPeriod, confirmed: Plan | null): Overlap {
  const days = confirmed?.days ?? []
  return {
    overwritten: days.filter(
      (day) => day.date >= period.firstDay && day.date <= period.lastDay
    ),
    later: days.filter((day) => day.date > period.lastDay)
  }
}

/**
 * The confirmed days whose dinners confirming `period` replaces or removes,
 * in order.
 */
export function daysRemovedBy(
  period: PlanPeriod,
  confirmed: Plan | null,
  keepLater: boolean
): PlanDay[] {
  const { overwritten, later } = overlapOf(period, confirmed)
  return keepLater
    ? overwritten
    : [
        ...overwritten,
        ...later
      ]
}

function emptyDay(date: string): PlanDay {
  return {
    date,
    dinner: null,
    noSuitableOption: null,
    brokenRules: []
  }
}

/**
 * The confirmed plan once `draft` is confirmed: one plan from the earliest
 * kept day to the last, with the draft's days in its period and empty days
 * in any gap. Keeps the confirmed plan's id; with none, the draft becomes
 * the confirmed plan.
 */
export function mergePlans(
  confirmed: Plan | null,
  draft: Plan,
  keepLater: boolean
): Plan {
  const before = (confirmed?.days ?? []).filter(
    (day) => day.date < draft.firstDay
  )
  const after = keepLater ? overlapOf(draft, confirmed).later : []
  const kept = new Map(
    [
      ...before,
      ...draft.days,
      ...after
    ].map((day) => [
      day.date,
      day
    ])
  )
  const firstDay = before[0]?.date ?? draft.firstDay
  const lastDay = after.at(-1)?.date ?? draft.lastDay
  return {
    ...draft,
    id: confirmed?.id ?? draft.id,
    status: 'active',
    firstDay,
    lastDay,
    days: daysOf(firstDay, lastDay).map(
      (date) => kept.get(date) ?? emptyDay(date)
    )
  }
}

/**
 * Where a new plan starts by default: the day after the confirmed plan
 * ends, so it doesn't overlap, or tomorrow when there is none.
 */
export function nextFirstDay(confirmed: Plan | null, todayDay: string): string {
  const tomorrow = addDays(todayDay, 1)
  return confirmed && confirmed.lastDay >= tomorrow
    ? addDays(confirmed.lastDay, 1)
    : tomorrow
}
