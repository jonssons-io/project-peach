// Calendar days as `YYYY-MM-DD` strings, the way the API sends them. The
// arithmetic runs in UTC so daylight saving never shifts a day.
import { t } from '@/lib/i18n'

const DAY_MS = 24 * 60 * 60 * 1000

function toUtc(day: string): number {
  const [year, month, date] = day.split('-').map(Number)
  return Date.UTC(year, month - 1, date)
}

function fromUtc(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10)
}

/** Today in the browser's own time zone. */
export function today(now: Date = new Date()): string {
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const date = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${date}`
}

export function addDays(day: string, days: number): string {
  return fromUtc(toUtc(day) + days * DAY_MS)
}

/** Days from `from` to `to`; negative when `to` is earlier. */
export function daysBetween(from: string, to: string): number {
  return Math.round((toUtc(to) - toUtc(from)) / DAY_MS)
}

/** How many days a period has, counting both ends. */
export function periodLength(firstDay: string, lastDay: string): number {
  return daysBetween(firstDay, lastDay) + 1
}

/** True for a real calendar day written as `YYYY-MM-DD`. */
export function isDay(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  return fromUtc(toUtc(value)) === value
}

/** 0 = Monday … 6 = Sunday. */
export function weekdayIndex(day: string): number {
  return (new Date(toUtc(day)).getUTCDay() + 6) % 7
}

/** The Monday of the day's week. */
export function startOfWeek(day: string): string {
  return addDays(day, -weekdayIndex(day))
}

/** The ISO week number, as Swedish calendars show it. */
export function isoWeek(day: string): number {
  const thursday = addDays(day, 3 - weekdayIndex(day))
  const firstOfYear = `${thursday.slice(0, 4)}-01-01`
  return Math.floor(daysBetween(firstOfYear, thursday) / 7) + 1
}

/** Every day from `firstDay` to `lastDay`, both included. */
export function daysOf(firstDay: string, lastDay: string): string[] {
  const length = periodLength(firstDay, lastDay)
  return Array.from(
    {
      length: Math.max(length, 0)
    },
    (_, i) => addDays(firstDay, i)
  )
}

/** The Monday-to-Sunday weeks that cover the period, seven days each. */
export function weeksOf(firstDay: string, lastDay: string): string[][] {
  const weeks: string[][] = []
  for (
    let monday = startOfWeek(firstDay);
    monday <= lastDay;
    monday = addDays(monday, 7)
  ) {
    weeks.push(daysOf(monday, addDays(monday, 6)))
  }
  return weeks
}

const WEEKDAY_KEYS = [
  'mon',
  'tue',
  'wed',
  'thu',
  'fri',
  'sat',
  'sun'
] as const

/** "Mån" */
export function weekdayShort(day: string): string {
  return t(`plan.dates.weekdayShort.${WEEKDAY_KEYS[weekdayIndex(day)]}`)
}

/** "mån", for the middle of a text. */
export function weekdayShortLower(day: string): string {
  return t(`plan.dates.weekdayShortLower.${WEEKDAY_KEYS[weekdayIndex(day)]}`)
}

/** "Mån" … "Sön", the headers of a week. */
export function weekdayHeaders(): string[] {
  return WEEKDAY_KEYS.map((key) => t(`plan.dates.weekdayShort.${key}`))
}

const MONTH_KEYS = [
  'jan',
  'feb',
  'mar',
  'apr',
  'may',
  'jun',
  'jul',
  'aug',
  'sep',
  'oct',
  'nov',
  'dec'
] as const

/** "14 dec" */
export function formatDay(day: string): string {
  const [, month, date] = day.split('-').map(Number)
  return t('plan.dates.day', {
    date,
    month: t(`plan.dates.monthShort.${MONTH_KEYS[month - 1]}`)
  })
}

/** "ons 16 dec" */
export function formatWeekdayAndDay(day: string): string {
  return t('plan.dates.weekdayAndDay', {
    weekday: weekdayShortLower(day),
    day: formatDay(day)
  })
}

/**
 * The later of a day and today. Texts about a plan count from today: what
 * happened before today doesn't matter to the household (#85).
 */
export function fromToday(day: string, todayDay: string): string {
  return day < todayDay ? todayDay : day
}

/** "14 december", or with the year "14 december 2026". */
export function formatLongDay(day: string, withYear = false): string {
  const [year, month, date] = day.split('-').map(Number)
  const monthName = t(`plan.dates.monthLong.${MONTH_KEYS[month - 1]}`)
  return withYear
    ? t('plan.dates.longDayWithYear', {
        date,
        month: monthName,
        year
      })
    : t('plan.dates.longDay', {
        date,
        month: monthName
      })
}

/**
 * "den 14 december", "från 14 december till 27 december" or, across years,
 * "från 28 december 2026 till 10 januari 2027".
 */
export function formatLongPeriod(firstDay: string, lastDay: string): string {
  if (firstDay === lastDay) {
    return t('plan.dates.longPeriodOneDay', {
      day: formatLongDay(firstDay)
    })
  }
  const withYear = firstDay.slice(0, 4) !== lastDay.slice(0, 4)
  return t('plan.dates.longPeriod', {
    firstDay: formatLongDay(firstDay, withYear),
    lastDay: formatLongDay(lastDay, withYear)
  })
}

/** "14–27 dec", "28 dec – 10 jan" or, across years, "28 dec 2026 – 10 jan 2027". */
export function formatPeriod(firstDay: string, lastDay: string): string {
  const sameYear = firstDay.slice(0, 4) === lastDay.slice(0, 4)
  if (!sameYear) {
    return t('plan.dates.periodAcrossYears', {
      firstDay: formatDay(firstDay),
      firstYear: firstDay.slice(0, 4),
      lastDay: formatDay(lastDay),
      lastYear: lastDay.slice(0, 4)
    })
  }
  if (firstDay.slice(0, 7) === lastDay.slice(0, 7)) {
    return t('plan.dates.periodSameMonth', {
      firstDate: Number(firstDay.slice(8)),
      lastDay: formatDay(lastDay)
    })
  }
  return t('plan.dates.period', {
    firstDay: formatDay(firstDay),
    lastDay: formatDay(lastDay)
  })
}

/** The longest period `GET /events` answers for. */
const MAX_EVENTS_DAYS = 366

/**
 * The period of a plan's events that is shown: from the start of today's
 * week, since the plan view starts there ("today is the starting point"),
 * not from the plan's first day. A merged plan has no length limit, and
 * `GET /events` is 422 for a period over 366 days (#84). The end is capped to
 * stay inside that limit.
 */
export function eventsPeriodOf(plan: { firstDay: string; lastDay: string }): {
  from: string
  to: string
} {
  const weekStart = startOfWeek(today())
  const from = plan.firstDay > weekStart ? plan.firstDay : weekStart
  const latest = addDays(from, MAX_EVENTS_DAYS - 1)
  // Days compare as strings, so this isn't Math.min.
  let to = plan.lastDay
  if (to > latest) to = latest
  return {
    from,
    to
  }
}

/** The month a day is in, as `YYYY-MM`. */
export function monthOf(day: string): string {
  return day.slice(0, 7)
}

/** The month `count` months after `month` (`YYYY-MM`); negative goes back. */
export function addMonths(month: string, count: number): string {
  const [year, index] = month.split('-').map(Number)
  const total = year * 12 + (index - 1) + count
  return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, '0')}`
}

/** The first and last day of a month (`YYYY-MM`). */
export function monthRange(month: string): {
  first: string
  last: string
} {
  const first = `${month}-01`
  return {
    first,
    last: addDays(`${addMonths(month, 1)}-01`, -1)
  }
}

/** "december 2026" */
export function formatMonth(month: string): string {
  const [year, index] = month.split('-').map(Number)
  return t('plan.dates.monthAndYear', {
    month: t(`plan.dates.monthLong.${MONTH_KEYS[index - 1]}`),
    year
  })
}
