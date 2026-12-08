// @vitest-environment jsdom
import { cleanup, render, screen, within } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { seedRecipes } from '@/features/recipes/mock-api'
import type { Plan } from './api'
import { PlanWeeks } from './PlanWeeks'

vi.mock('@tanstack/react-router', () => ({
  Link: ({
    children,
    params
  }: {
    children: ReactNode
    params: {
      recipeId: string
    }
  }) => <a href={`/recipes/${params.recipeId}`}>{children}</a>
}))

afterEach(cleanup)

const plan: Plan = {
  id: 'plan-1',
  firstDay: '2026-12-19',
  lastDay: '2026-12-22',
  status: 'draft',
  days: [
    {
      date: '2026-12-19',
      dinner: {
        recipeId: 'rec-wraps',
        servings: 4
      }
    },
    {
      date: '2026-12-20',
      dinner: null
    },
    {
      date: '2026-12-21',
      dinner: {
        recipeId: 'rec-gone',
        servings: 4
      }
    },
    {
      date: '2026-12-22',
      dinner: {
        recipeId: 'rec-kottfarssas',
        servings: 6
      }
    }
  ]
}

describe('PlanWeeks', () => {
  it('shows each plan day in its week', () => {
    render(
      <PlanWeeks
        plan={plan}
        recipes={seedRecipes()}
        today="2026-12-20"
      />
    )
    const week51 = screen.getByRole('region', {
      name: 'Vecka 51'
    })
    const week52 = screen.getByRole('region', {
      name: 'Vecka 52'
    })

    expect(
      within(week51)
        .getByRole('link', {
          name: 'Baconwraps'
        })
        .getAttribute('href')
    ).toBe('/recipes/rec-wraps')
    expect(within(week51).getByText('4 port · 20 min')).toBeTruthy()
    expect(within(week51).getByText('Inget förslag')).toBeTruthy()
    expect(within(week51).getByText('Idag')).toBeTruthy()

    expect(within(week52).getByText('Borttaget recept')).toBeTruthy()
    expect(within(week52).getByText('6 port · 45 min')).toBeTruthy()
    // Only the plan's own days are list items.
    expect(within(week51).getAllByRole('listitem')).toHaveLength(2)
  })
})
