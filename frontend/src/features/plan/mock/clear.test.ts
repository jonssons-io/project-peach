import { describe, expect, it } from 'vitest'
import type { Plan } from '../api'
import { daysOf } from '../dates'
import { clearedPlans } from './clear'

function plan(firstDay: string, lastDay: string, status: Plan['status']): Plan {
  return {
    id: `${status}-${firstDay}`,
    firstDay,
    lastDay,
    status,
    keepLaterDinners: status === 'draft' ? true : null,
    keepHandAddedDinners: status === 'draft' ? true : null,
    days: daysOf(firstDay, lastDay).map((date) => ({
      date,
      dinner: null,
      noSuitableOption: null,
      brokenRules: [],
      swapDates: []
    }))
  }
}

const TODAY = '2026-12-16'

describe('clearedPlans', () => {
  it('keeps the days before today and ends the plan yesterday', () => {
    const cleared = clearedPlans(
      plan('2026-12-14', '2026-12-20', 'active'),
      TODAY
    )
    expect(cleared.draft).toBeNull()
    expect(cleared.active?.lastDay).toBe('2026-12-15')
    expect(cleared.active?.days.map((day) => day.date)).toEqual([
      '2026-12-14',
      '2026-12-15'
    ])
  })

  it('deletes a plan that has not started', () => {
    expect(
      clearedPlans(plan('2026-12-16', '2026-12-20', 'active'), TODAY).active
    ).toBeNull()
    expect(clearedPlans(null, TODAY).active).toBeNull()
  })
})
