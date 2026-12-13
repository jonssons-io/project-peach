import { describe, expect, it } from 'vitest'
import { tk } from '@/test/tk'
import {
  addDays,
  formatDay,
  formatLongDay,
  formatPeriod,
  formatWeekdayAndDay,
  isDay,
  isoWeek,
  periodLength,
  today,
  weekdayHeaders,
  weekdayShort,
  weekdayShortLower,
  weeksOf
} from './dates'

describe('dates', () => {
  it('adds days across months, years and daylight saving', () => {
    expect(addDays('2026-12-30', 3)).toBe('2027-01-02')
    expect(addDays('2027-03-27', 2)).toBe('2027-03-29')
    expect(addDays('2027-01-01', -1)).toBe('2026-12-31')
  })

  it('counts both ends of a period', () => {
    expect(periodLength('2026-12-14', '2026-12-27')).toBe(14)
    expect(periodLength('2026-12-14', '2026-12-14')).toBe(1)
  })

  it('checks the day format', () => {
    expect(isDay('2026-12-14')).toBe(true)
    expect(isDay('2026-02-30')).toBe(false)
    expect(isDay('')).toBe(false)
  })

  it('uses today in local time', () => {
    expect(today(new Date(2026, 11, 8, 23, 30))).toBe('2026-12-08')
  })

  it('names weekdays from Monday', () => {
    expect(weekdayShort('2026-12-14')).toBe(tk('plan.dates.weekdayShort.mon'))
    expect(weekdayShort('2026-12-20')).toBe(tk('plan.dates.weekdayShort.sun'))
    expect(weekdayShortLower('2026-12-15')).toBe(
      tk('plan.dates.weekdayShortLower.tue')
    )
    expect(weekdayHeaders()).toEqual([
      tk('plan.dates.weekdayShort.mon'),
      tk('plan.dates.weekdayShort.tue'),
      tk('plan.dates.weekdayShort.wed'),
      tk('plan.dates.weekdayShort.thu'),
      tk('plan.dates.weekdayShort.fri'),
      tk('plan.dates.weekdayShort.sat'),
      tk('plan.dates.weekdayShort.sun')
    ])
  })

  it('numbers weeks the ISO way', () => {
    expect(isoWeek('2026-12-14')).toBe(51)
    expect(isoWeek('2027-01-01')).toBe(53)
    expect(isoWeek('2027-01-04')).toBe(1)
  })

  it('covers a period with whole Monday-to-Sunday weeks', () => {
    const weeks = weeksOf('2026-12-16', '2026-12-22')
    expect(weeks).toHaveLength(2)
    expect(weeks[0][0]).toBe('2026-12-14')
    expect(weeks[1][6]).toBe('2026-12-27')
  })

  it('formats periods compactly', () => {
    expect(formatDay('2026-12-27')).toBe(
      tk('plan.dates.day', {
        date: 27,
        month: tk('plan.dates.monthShort.dec')
      })
    )
    expect(formatWeekdayAndDay('2026-12-16')).toBe(
      tk('plan.dates.weekdayAndDay', {
        weekday: tk('plan.dates.weekdayShortLower.wed'),
        day: formatDay('2026-12-16')
      })
    )
    expect(formatPeriod('2026-12-14', '2026-12-27')).toBe(
      tk('plan.dates.periodSameMonth', {
        firstDate: 14,
        lastDay: formatDay('2026-12-27')
      })
    )
    expect(formatPeriod('2026-11-30', '2026-12-13')).toBe(
      tk('plan.dates.period', {
        firstDay: formatDay('2026-11-30'),
        lastDay: formatDay('2026-12-13')
      })
    )
    expect(formatPeriod('2026-12-28', '2027-01-10')).toBe(
      tk('plan.dates.periodAcrossYears', {
        firstDay: formatDay('2026-12-28'),
        firstYear: '2026',
        lastDay: formatDay('2027-01-10'),
        lastYear: '2027'
      })
    )
  })

  it('formats long days with the month’s name', () => {
    expect(formatLongDay('2026-12-18')).toBe(
      tk('plan.dates.longDay', {
        date: 18,
        month: tk('plan.dates.monthLong.dec')
      })
    )
    expect(formatLongDay('2027-01-09', true)).toBe(
      tk('plan.dates.longDayWithYear', {
        date: 9,
        month: tk('plan.dates.monthLong.jan'),
        year: 2027
      })
    )
  })
})
