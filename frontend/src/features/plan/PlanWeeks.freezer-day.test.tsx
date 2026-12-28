// @vitest-environment jsdom

import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { REC_KOTTFARSSAS } from '@/api/mock-ids'
import { seedRecipes } from '@/features/recipes/mock-api'
import { tk } from '@/test/tk'
import type { Plan } from './api'
import type { PlanEvent } from './events-api'
import { PlanWeeks } from './PlanWeeks'

// A day the planner filled with ready-made meals (#240): no event.

vi.mock('@tanstack/react-router', () => ({
  Link: ({ children }: { children: React.ReactNode }) => (
    <a href="/">{children}</a>
  )
}))

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const plan: Plan = {
  id: 'plan-1',
  firstDay: '2026-12-21',
  lastDay: '2026-12-22',
  status: 'draft',
  keepLaterDinners: null,
  keepHandAddedDinners: null,
  days: [
    {
      date: '2026-12-21',
      dinner: {
        recipeId: REC_KOTTFARSSAS,
        recipeName: 'Köttfärssås',
        servings: 4,
        leftoversOf: null,
        fromFreezer: [
          {
            mealId: 'm1',
            recipeId: REC_KOTTFARSSAS,
            recipeName: 'Köttfärssås',
            servings: 4
          }
        ],
        packs: [],
        sides: [],
        extra: null
      },
      noSuitableOption: null,
      brokenRules: [],
      swapDates: []
    },
    {
      date: '2026-12-22',
      dinner: null,
      noSuitableOption: null,
      brokenRules: [],
      swapDates: []
    }
  ]
}

// What a planner freezer day can do (Nytt förslag, Välj maträtt) is the
// day-kind table's (#315).
function renderPlan(
  events: PlanEvent[] = [],
  status: Plan['status'] = 'draft'
) {
  render(
    <PlanWeeks
      plan={{
        ...plan,
        status
      }}
      recipes={seedRecipes()}
      today="2026-12-20"
      events={events}
    />
  )
}

describe('PlanWeeks: a planner-made freezer day (#240)', () => {
  it('shows the recipe, its servings and that it comes from the freezer, with no condition', () => {
    renderPlan()
    expect(screen.getByText(tk('planWeeks.day.fromFreezer'))).toBeTruthy()
    expect(screen.getByText('Köttfärssås')).toBeTruthy()
    expect(
      screen.getByText(
        tk('planWeeks.day.servings', {
          servings: 4
        })
      )
    ).toBeTruthy()
  })

  it('keeps a limited-time chip on the day, but has no Rester line from a condition', () => {
    renderPlan(
      [
        {
          id: 'e1',
          date: '2026-12-21',
          kind: 'limitedTime',
          maxMinutes: 20,
          note: null
        }
      ],
      'active'
    )
    // The planner used the freezer because no recipe fits the time limit.
    expect(
      screen.getByText(
        tk('planWeeks.condition.maxMinutes', {
          minutes: 20
        })
      )
    ).toBeTruthy()
    expect(screen.getByText(tk('planWeeks.day.fromFreezer'))).toBeTruthy()
    // No Rester condition to open: nothing on the day changes it.
    expect(
      screen.queryByRole('button', {
        name: new RegExp(`^${tk('planWeeks.condition.change').split(' ')[0]}`)
      })
    ).toBeNull()
  })
})
