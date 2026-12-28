import { describe, expect, it } from 'vitest'
import { tk } from '@/test/tk'
import type { Plan, PlanDay } from './api'
import { daysOf, formatLongDay, formatLongPeriod } from './dates'
import { mergeNote } from './merge-note'

function days(firstDay: string, lastDay: string): PlanDay[] {
  return daysOf(firstDay, lastDay).map((date) => ({
    date,
    dinner: null,
    noSuitableOption: null,
    brokenRules: [],
    swapDates: []
  }))
}

function plan(firstDay: string, lastDay: string): Plan {
  return {
    id: 'merged',
    firstDay,
    lastDay,
    status: 'active',
    keepLaterDinners: null,
    keepHandAddedDinners: null,
    days: days(firstDay, lastDay)
  }
}

const TODAY = '2026-12-12'

const intro = (period: string) =>
  tk('plan.mergeNote.intro', {
    period
  })

describe('formatLongPeriod', () => {
  it('names one day, a period, or a period across years', () => {
    expect(formatLongPeriod('2026-12-18', '2026-12-18')).toBe(
      tk('plan.dates.longPeriodOneDay', {
        day: formatLongDay('2026-12-18')
      })
    )
    expect(formatLongPeriod('2026-12-18', '2026-12-19')).toBe(
      tk('plan.dates.longPeriod', {
        firstDay: formatLongDay('2026-12-18'),
        lastDay: formatLongDay('2026-12-19')
      })
    )
    expect(formatLongPeriod('2026-12-13', '2027-01-09')).toBe(
      tk('plan.dates.longPeriod', {
        firstDay: formatLongDay('2026-12-13', true),
        lastDay: formatLongDay('2027-01-09', true)
      })
    )
  })
})

describe('mergeNote', () => {
  it('says nothing is overwritten or removed', () => {
    expect(mergeNote(plan('2026-12-13', '2027-01-09'), [], [], TODAY)).toBe(
      `${intro(formatLongPeriod('2026-12-13', '2027-01-09'))} ${tk('plan.mergeNote.nothingChanged')}`
    )
  })

  it('names the overwritten dates', () => {
    expect(
      mergeNote(
        plan('2026-12-13', '2026-12-26'),
        days('2026-12-18', '2026-12-19'),
        [],
        TODAY
      )
    ).toBe(
      `${intro(formatLongPeriod('2026-12-13', '2026-12-26'))} ${tk(
        'plan.mergeNote.overwritten',
        {
          overwritten: formatLongPeriod('2026-12-18', '2026-12-19')
        }
      )}`
    )
  })

  it('names the overwritten and the removed dates', () => {
    expect(
      mergeNote(
        plan('2026-12-13', '2026-12-19'),
        days('2026-12-18', '2026-12-19'),
        days('2026-12-20', '2026-12-26'),
        TODAY
      )
    ).toBe(
      `${intro(formatLongPeriod('2026-12-13', '2026-12-19'))} ${tk(
        'plan.mergeNote.overwrittenAndRemoved',
        {
          overwritten: formatLongPeriod('2026-12-18', '2026-12-19'),
          removed: formatLongPeriod('2026-12-20', '2026-12-26')
        }
      )}`
    )
  })

  it('names the removed dates alone', () => {
    expect(
      mergeNote(
        plan('2026-12-13', '2026-12-15'),
        [],
        days('2026-12-20', '2026-12-20'),
        TODAY
      )
    ).toBe(
      `${intro(formatLongPeriod('2026-12-13', '2026-12-15'))} ${tk(
        'plan.mergeNote.removed',
        {
          removed: formatLongPeriod('2026-12-20', '2026-12-20')
        }
      )}`
    )
  })

  it('counts the merged plan from today, not its first day', () => {
    expect(
      mergeNote(
        plan('2026-01-01', '2026-12-31'),
        days('2026-12-24', '2026-12-25'),
        [],
        TODAY
      )
    ).toBe(
      `${intro(formatLongPeriod('2026-12-12', '2026-12-31'))} ${tk(
        'plan.mergeNote.overwritten',
        {
          overwritten: formatLongPeriod('2026-12-24', '2026-12-25')
        }
      )}`
    )
  })
})
