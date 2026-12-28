import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'
import type { Plan, PlanStatus } from './api'
import { daysOf } from './dates'
import {
  daysRemovedBy,
  handAddedIn,
  mergePlans,
  nextFirstDay,
  overlapOf,
  overlaps
} from './overlap'

function plan(
  id: string,
  firstDay: string,
  lastDay: string,
  status: PlanStatus = 'active'
): Plan {
  return {
    id,
    firstDay,
    lastDay,
    status,
    keepLaterDinners: status === 'draft' ? true : null,
    keepHandAddedDinners: status === 'draft' ? true : null,
    days: daysOf(firstDay, lastDay).map((date) => ({
      date,
      dinner: {
        recipeId: `${id}-recipe`,
        recipeName: 'Recept',
        servings: 4,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        sides: [],
        extra: null
      },
      noSuitableOption: null,
      brokenRules: [],
      swapDates: []
    }))
  }
}

// The fixtures are dates around 13 December 2026.
beforeAll(() => {
  vi.useFakeTimers({
    toFake: [
      'Date'
    ]
  })
  vi.setSystemTime(new Date(2026, 11, 13, 12))
})
afterAll(() => {
  vi.useRealTimers()
})

const december = plan('december', '2026-12-01', '2026-12-31')

describe('overlaps', () => {
  it('is true only when the periods share a day', () => {
    expect(
      overlaps(december, {
        firstDay: '2026-12-31',
        lastDay: '2027-01-05'
      })
    ).toBe(true)
    expect(
      overlaps(december, {
        firstDay: '2027-01-01',
        lastDay: '2027-01-05'
      })
    ).toBe(false)
  })
})

describe('overlapOf', () => {
  it('splits the confirmed days into overwritten and later ones', () => {
    const { overwritten, later } = overlapOf(
      {
        firstDay: '2026-12-13',
        lastDay: '2026-12-20'
      },
      december
    )
    expect(overwritten.map((d) => d.date)).toEqual(
      daysOf('2026-12-13', '2026-12-20')
    )
    expect(later.map((d) => d.date)).toEqual(daysOf('2026-12-21', '2026-12-31'))
  })

  it('is empty without a confirmed plan', () => {
    expect(
      overlapOf(
        {
          firstDay: '2026-12-13',
          lastDay: '2026-12-20'
        },
        null
      )
    ).toEqual({
      overwritten: [],
      later: []
    })
  })
})

describe('daysRemovedBy', () => {
  const period = {
    firstDay: '2026-12-13',
    lastDay: '2026-12-20'
  }

  it('lists only the overwritten days when later dinners are kept', () => {
    expect(daysRemovedBy(period, december, true)).toHaveLength(8)
  })

  it('also lists the later days when they are not kept', () => {
    expect(daysRemovedBy(period, december, false)).toHaveLength(19)
  })
})

describe('mergePlans', () => {
  const draft = plan('draft', '2026-12-13', '2026-12-20', 'draft')

  it('puts the draft inside the confirmed plan and keeps later dinners', () => {
    const merged = mergePlans(december, draft, true)
    expect(merged).toMatchObject({
      id: 'december',
      status: 'active',
      keepLaterDinners: null,
      keepHandAddedDinners: null,
      firstDay: '2026-12-01',
      lastDay: '2026-12-31'
    })
    expect(merged.days).toHaveLength(31)
    expect(merged.days[11].dinner?.recipeId).toBe('december-recipe')
    expect(merged.days[12].dinner?.recipeId).toBe('draft-recipe')
    expect(merged.days[19].dinner?.recipeId).toBe('draft-recipe')
    expect(merged.days[20].dinner?.recipeId).toBe('december-recipe')
  })

  it('ends at the draft when later dinners are removed', () => {
    const merged = mergePlans(december, draft, false)
    expect(merged.lastDay).toBe('2026-12-20')
    expect(merged.days).toHaveLength(20)
  })

  it('joins a later plan with empty days in the gap', () => {
    const merged = mergePlans(
      plan('current', '2026-12-13', '2026-12-19'),
      plan('next', '2026-12-27', '2027-01-09', 'draft'),
      true
    )
    expect(merged.firstDay).toBe('2026-12-13')
    expect(merged.lastDay).toBe('2027-01-09')
    expect(merged.days).toHaveLength(28)
    const gap = merged.days.filter(
      (d) => d.date >= '2026-12-20' && d.date <= '2026-12-26'
    )
    expect(gap).toHaveLength(7)
    expect(gap.every((d) => d.dinner === null && !d.noSuitableOption)).toBe(
      true
    )
  })

  it('makes the draft the confirmed plan when there is none', () => {
    expect(mergePlans(null, draft, true)).toMatchObject({
      id: 'draft',
      status: 'active',
      keepLaterDinners: null,
      keepHandAddedDinners: null,
      firstDay: '2026-12-13',
      lastDay: '2026-12-20'
    })
  })
})

describe('nextFirstDay', () => {
  it('is the day after the confirmed plan ends', () => {
    expect(nextFirstDay(december, '2026-12-16')).toBe('2027-01-01')
  })

  it('is tomorrow without a confirmed plan', () => {
    expect(nextFirstDay(null, '2026-12-16')).toBe('2026-12-17')
  })
})

describe('draft days before today (#84)', () => {
  // The draft was started on 12 Dec for 12–15 Dec and is confirmed on 13 Dec.
  const draft = plan('draft', '2026-12-12', '2026-12-15', 'draft')
  const today = '2026-12-13'

  it('replaces nothing before today', () => {
    const { overwritten, later } = overlapOf(draft, december, today)
    expect(overwritten.map((day) => day.date)).toEqual([
      '2026-12-13',
      '2026-12-14',
      '2026-12-15'
    ])
    expect(later[0].date).toBe('2026-12-16')
  })

  it('lists no day before today as removed', () => {
    expect(daysRemovedBy(draft, december, false, today)[0].date).toBe(
      '2026-12-13'
    )
  })

  it('keeps the confirmed days before today and merges from today', () => {
    const merged = mergePlans(december, draft, true, today)
    expect(merged.firstDay).toBe('2026-12-01')
    expect(merged.lastDay).toBe('2026-12-31')
    expect(merged.keepLaterDinners).toBeNull()
    const dinnerOf = (date: string) =>
      merged.days.find((day) => day.date === date)?.dinner?.recipeId
    expect(dinnerOf('2026-12-12')).toBe('december-recipe')
    expect(dinnerOf('2026-12-13')).toBe('draft-recipe')
    expect(dinnerOf('2026-12-15')).toBe('draft-recipe')
    expect(dinnerOf('2026-12-16')).toBe('december-recipe')
  })

  it('starts at today when nothing earlier is kept', () => {
    const merged = mergePlans(null, draft, true, today)
    expect(merged.firstDay).toBe('2026-12-13')
    expect(merged.lastDay).toBe('2026-12-15')
    expect(merged.days.map((day) => day.date)).toEqual([
      '2026-12-13',
      '2026-12-14',
      '2026-12-15'
    ])
  })
})

describe('handAddedIn (#136)', () => {
  const today = '2026-12-13'
  const planned = plan('hand', '2026-12-10', '2027-01-10').days
  const confirmed = plan('confirmed', '2026-12-01', '2026-12-20')

  it('keeps the days with a dinner in the period that the confirmed plan lacks', () => {
    const days = handAddedIn(
      planned,
      {
        firstDay: '2026-12-15',
        lastDay: '2026-12-25'
      },
      confirmed,
      today
    )
    expect(days.map((d) => d.date)).toEqual([
      '2026-12-21',
      '2026-12-22',
      '2026-12-23',
      '2026-12-24',
      '2026-12-25'
    ])
  })

  it('ignores days before today and days without a dinner', () => {
    const empty = {
      ...planned[10],
      dinner: null
    }
    const days = handAddedIn(
      [
        ...planned.slice(0, 3),
        empty
      ],
      {
        firstDay: '2026-12-01',
        lastDay: '2026-12-31'
      },
      null,
      today
    )
    expect(days).toEqual([])
  })
})
