import { describe, expect, it } from 'vitest'
import type { CurrentPlans, Plan } from './api'
import { clearScope } from './clear-api'
import { clearedPlans } from './clear-mock-api'
import { daysOf } from './dates'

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
      brokenRules: []
    }))
  }
}

const TODAY = '2026-12-16'

describe('clearScope', () => {
  it('counts the confirmed days from today on, not the past ones', () => {
    const plans: CurrentPlans = {
      active: plan('2026-12-14', '2026-12-20', 'active'),
      draft: null
    }
    expect(clearScope(plans, TODAY)).toEqual({
      confirmed: {
        firstDay: '2026-12-16',
        lastDay: '2026-12-20',
        count: 5
      },
      draft: null
    })
  })

  it('names the draft, and has nothing to clear without plans', () => {
    const draft = {
      ...plan('2026-12-21', '2026-12-27', 'draft'),
      keepLaterDinners: true
    }
    expect(
      clearScope(
        {
          active: null,
          draft
        },
        TODAY
      )
    ).toEqual({
      confirmed: null,
      draft: {
        firstDay: '2026-12-21',
        lastDay: '2026-12-27'
      }
    })
    expect(
      clearScope(
        {
          active: null,
          draft: null
        },
        TODAY
      )
    ).toEqual({
      confirmed: null,
      draft: null
    })
  })
})

describe('clearedPlans (the mock)', () => {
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
