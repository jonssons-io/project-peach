import { describe, expect, it } from 'vitest'
import type { Plan, PlanDay } from './api'
import { daysOf, formatLongPeriod } from './dates'
import { mergeNote } from './merge-note'

function days(firstDay: string, lastDay: string): PlanDay[] {
  return daysOf(firstDay, lastDay).map((date) => ({
    date,
    dinner: null,
    noSuitableOption: null,
    brokenRules: []
  }))
}

function plan(firstDay: string, lastDay: string): Plan {
  return {
    id: 'merged',
    firstDay,
    lastDay,
    status: 'active',
    days: days(firstDay, lastDay)
  }
}

const TODAY = '2026-12-12'

const intro = (period: string) =>
  `När denna plan bekräftas så läggs det ihop med tidigare plan. Den nya planen sträcker sig ${period}.`

describe('formatLongPeriod', () => {
  it('names one day, a period, or a period across years', () => {
    expect(formatLongPeriod('2026-12-18', '2026-12-18')).toBe('den 18 december')
    expect(formatLongPeriod('2026-12-18', '2026-12-19')).toBe(
      'från 18 december till 19 december'
    )
    expect(formatLongPeriod('2026-12-13', '2027-01-09')).toBe(
      'från 13 december 2026 till 9 januari 2027'
    )
  })
})

describe('mergeNote', () => {
  it('says nothing is overwritten or removed', () => {
    expect(mergeNote(plan('2026-12-13', '2027-01-09'), [], [], TODAY)).toBe(
      `${intro('från 13 december 2026 till 9 januari 2027')} Inga datum i din tidigare plan skrivs över eller tas bort.`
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
      `${intro('från 13 december till 26 december')} Planeringen från 18 december till 19 december i din tidigare plan skrivs över.`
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
      `${intro('från 13 december till 19 december')} Planeringen från 18 december till 19 december i din tidigare plan skrivs över, och planeringen från 20 december till 26 december tas bort.`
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
      `${intro('från 13 december till 15 december')} Planeringen den 20 december i din tidigare plan tas bort.`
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
      `${intro('från 12 december till 31 december')} Planeringen från 24 december till 25 december i din tidigare plan skrivs över.`
    )
  })
})
