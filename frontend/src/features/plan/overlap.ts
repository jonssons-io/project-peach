// Starting a new plan early (#85). A household has one confirmed plan, and
// confirming a new plan merges it into that one. The new plan's days replace
// the confirmed plan's days in its period. The confirmed days after it are
// kept by default ("keep later dinners"), or removed when the household
// unticks that. Days between the two plans, when there is a gap, join the
// plan with no dinner. Example: with 1–31 Dec confirmed, confirming 13–20 Dec
// gives one plan 1–31 Dec, with 13–20 Dec new and 21–31 Dec kept or removed.
// Days before today never change (#84): a draft confirmed later than it was
// started loses its days before today, and the confirmed plan keeps its own
// there. The backend does the same, so these helpers show what it will do.
import type { Plan, PlanDay, PlanPeriod } from './api'
import { addDays, daysOf, today } from './dates'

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

export function overlapOf(
  period: PlanPeriod,
  confirmed: Plan | null,
  todayDay: string = today()
): Overlap {
  const days = confirmed?.days ?? []
  // The draft's days before today aren't merged, so they replace nothing.
  const firstDay = period.firstDay < todayDay ? todayDay : period.firstDay
  return {
    overwritten: days.filter(
      (day) => day.date >= firstDay && day.date <= period.lastDay
    ),
    later: days.filter((day) => day.date > period.lastDay)
  }
}

/**
 * The dinners added by hand (#136) that confirming a plan for `period`
 * replaces: days from today on with a dinner, inside the period, that aren't
 * days of the confirmed plan. `planned` is what the calendar's endpoint
 * lists; the confirmed plan's own days are dropped from it.
 */
export function handAddedIn(
  planned: PlanDay[],
  period: PlanPeriod,
  confirmed: Plan | null,
  todayDay: string = today()
): PlanDay[] {
  const firstDay = period.firstDay < todayDay ? todayDay : period.firstDay
  const own = new Set((confirmed?.days ?? []).map((day) => day.date))
  return planned.filter(
    (day) =>
      day.dinner !== null &&
      day.date >= firstDay &&
      day.date <= period.lastDay &&
      !own.has(day.date)
  )
}

/**
 * The confirmed days whose dinners confirming `period` replaces or removes,
 * in order.
 */
export function daysRemovedBy(
  period: PlanPeriod,
  confirmed: Plan | null,
  keepLater: boolean,
  todayDay: string = today()
): PlanDay[] {
  const { overwritten, later } = overlapOf(period, confirmed, todayDay)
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
    brokenRules: [],
    swapDates: []
  }
}

/**
 * The confirmed plan once `draft` is confirmed: one plan from the earliest
 * kept day to the last, with the draft's days in its period and empty days
 * in any gap. Keeps the confirmed plan's id; with none, the draft becomes
 * the confirmed plan. The draft's days before today are dropped, and the
 * confirmed plan keeps its own days there. The merged plan has no
 * `keepLaterDinners`, as an active plan.
 */
export function mergePlans(
  confirmed: Plan | null,
  draft: Plan,
  keepLater: boolean,
  todayDay: string = today()
): Plan {
  const draftDays = draft.days.filter((day) => day.date >= todayDay)
  const mergeFirstDay = draftDays[0]?.date ?? draft.firstDay
  const before = (confirmed?.days ?? []).filter(
    (day) => day.date < mergeFirstDay
  )
  const after = keepLater ? overlapOf(draft, confirmed).later : []
  const kept = new Map(
    [
      ...before,
      ...draftDays,
      ...after
    ].map((day) => [
      day.date,
      day
    ])
  )
  const firstDay = before[0]?.date ?? mergeFirstDay
  const lastDay = after.at(-1)?.date ?? draft.lastDay
  return {
    ...draft,
    id: confirmed?.id ?? draft.id,
    status: 'active',
    keepLaterDinners: null,
    keepHandAddedDinners: null,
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
