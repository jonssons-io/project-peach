import { describe, expect, it } from 'vitest'
import {
  addDays,
  formatPeriod,
  isDay,
  isoWeek,
  periodLength,
  today,
  weekdayShort,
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
    expect(weekdayShort('2026-12-14')).toBe('Mån')
    expect(weekdayShort('2026-12-20')).toBe('Sön')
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
    expect(formatPeriod('2026-12-14', '2026-12-27')).toBe('14–27 dec')
    expect(formatPeriod('2026-11-30', '2026-12-13')).toBe('30 nov – 13 dec')
    expect(formatPeriod('2026-12-28', '2027-01-10')).toBe(
      '28 dec 2026 – 10 jan 2027'
    )
  })
})
