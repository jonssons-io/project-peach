import { describe, expect, it } from 'vitest'
import type { CurrentPlans, Plan } from './api'
import { clearScope } from './api'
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
      brokenRules: [],
      swapDates: []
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
