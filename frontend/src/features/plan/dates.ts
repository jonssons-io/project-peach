// Calendar days as `YYYY-MM-DD` strings, the way the API sends them. The
// arithmetic runs in UTC so daylight saving never shifts a day.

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

const WEEKDAY_SHORT = [
  'Mån',
  'Tis',
  'Ons',
  'Tor',
  'Fre',
  'Lör',
  'Sön'
] as const

export function weekdayShort(day: string): string {
  return WEEKDAY_SHORT[weekdayIndex(day)]
}

export const WEEKDAY_HEADERS = WEEKDAY_SHORT

const MONTH_SHORT = [
  'jan',
  'feb',
  'mar',
  'apr',
  'maj',
  'jun',
  'jul',
  'aug',
  'sep',
  'okt',
  'nov',
  'dec'
] as const

/** "14 dec" */
export function formatDay(day: string): string {
  const [, month, date] = day.split('-').map(Number)
  return `${date} ${MONTH_SHORT[month - 1]}`
}

const MONTH_LONG = [
  'januari',
  'februari',
  'mars',
  'april',
  'maj',
  'juni',
  'juli',
  'augusti',
  'september',
  'oktober',
  'november',
  'december'
] as const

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
  const text = `${date} ${MONTH_LONG[month - 1]}`
  return withYear ? `${text} ${year}` : text
}

/**
 * "den 14 december", "från 14 december till 27 december" or, across years,
 * "från 28 december 2026 till 10 januari 2027".
 */
export function formatLongPeriod(firstDay: string, lastDay: string): string {
  if (firstDay === lastDay) return `den ${formatLongDay(firstDay)}`
  const withYear = firstDay.slice(0, 4) !== lastDay.slice(0, 4)
  return `från ${formatLongDay(firstDay, withYear)} till ${formatLongDay(lastDay, withYear)}`
}

/** "14–27 dec", "28 dec – 10 jan" or, across years, "28 dec 2026 – 10 jan 2027". */
export function formatPeriod(firstDay: string, lastDay: string): string {
  const sameYear = firstDay.slice(0, 4) === lastDay.slice(0, 4)
  if (!sameYear) {
    return `${formatDay(firstDay)} ${firstDay.slice(0, 4)} – ${formatDay(lastDay)} ${lastDay.slice(0, 4)}`
  }
  if (firstDay.slice(0, 7) === lastDay.slice(0, 7)) {
    return `${Number(firstDay.slice(8))}–${formatDay(lastDay)}`
  }
  return `${formatDay(firstDay)} – ${formatDay(lastDay)}`
}
