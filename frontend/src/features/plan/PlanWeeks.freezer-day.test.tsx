// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { REC_KOTTFARSSAS } from '@/api/mock-ids'
import { seedRecipes } from '@/features/recipes/mock-api'
import { tk } from '@/test/tk'
import type { Plan } from './api'
import { formatWeekdayAndDay } from './dates'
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
        side: null,
        extra: null
      },
      noSuitableOption: null,
      brokenRules: []
    },
    {
      date: '2026-12-22',
      dinner: null,
      noSuitableOption: null,
      brokenRules: []
    }
  ]
}

function renderPlan(
  events: PlanEvent[] = [],
  status: Plan['status'] = 'draft'
) {
  const onReroll = vi.fn()
  const onPickRecipe = vi.fn()
  const client = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      }
    }
  })
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
    Response.json([])
  )
  render(
    <QueryClientProvider client={client}>
      <PlanWeeks
        plan={{
          ...plan,
          status
        }}
        recipes={seedRecipes()}
        today="2026-12-20"
        events={events}
        onReroll={onReroll}
        onPickRecipe={onPickRecipe}
      />
    </QueryClientProvider>
  )
  return {
    onReroll,
    onPickRecipe
  }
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

  it('offers Nytt förslag and Välj maträtt, which make it a cooking day', () => {
    const { onReroll, onPickRecipe } = renderPlan()
    fireEvent.keyDown(
      screen.getByRole('button', {
        name: tk('planWeeks.menu.label', {
          day: formatWeekdayAndDay('2026-12-21')
        })
      }),
      {
        key: 'Enter'
      }
    )
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: new RegExp(`^${tk('planWeeks.menu.reroll')}`)
      })
    )
    expect(onReroll).toHaveBeenCalledWith('2026-12-21')
    fireEvent.keyDown(
      screen.getByRole('button', {
        name: tk('planWeeks.menu.label', {
          day: formatWeekdayAndDay('2026-12-21')
        })
      }),
      {
        key: 'Enter'
      }
    )
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: tk('planWeeks.pickRecipe')
      })
    )
    expect(onPickRecipe).toHaveBeenCalledWith('2026-12-21')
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
