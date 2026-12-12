// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within
} from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Ingredient } from '@/features/ingredients/api'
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
      noSuitableOption: null,
      dinner: {
        recipeId: 'rec-wraps',
        servings: 4,
        leftoversOf: null,
        fromFreezer: []
      }
    },
    {
      date: '2026-12-20',
      noSuitableOption: null,
      dinner: null
    },
    {
      date: '2026-12-21',
      noSuitableOption: null,
      dinner: {
        recipeId: 'rec-gone',
        servings: 4,
        leftoversOf: null,
        fromFreezer: []
      }
    },
    {
      date: '2026-12-22',
      noSuitableOption: null,
      dinner: {
        recipeId: 'rec-kottfarssas',
        servings: 6,
        leftoversOf: null,
        fromFreezer: []
      }
    }
  ]
}

describe('PlanWeeks with events', () => {
  it('shows events, and lets only today and later change', () => {
    const onAddEvent = vi.fn()
    const onEditEvent = vi.fn()
    const leftovers: Plan = {
      ...plan,
      days: plan.days.map((day) =>
        day.date === '2026-12-21'
          ? {
              date: day.date,
              noSuitableOption: null,
              dinner: {
                recipeId: 'rec-wraps',
                servings: 4,
                leftoversOf: '2026-12-19',
                fromFreezer: []
              }
            }
          : day
      )
    }
    render(
      <PlanWeeks
        plan={leftovers}
        recipes={seedRecipes()}
        today="2026-12-20"
        events={[
          {
            id: 'e1',
            date: '2026-12-19',
            kind: 'moreServings',
            servings: 8,
            note: null
          },
          {
            id: 'e2',
            date: '2026-12-20',
            kind: 'noDinner',
            note: 'Bio'
          },
          {
            id: 'e3',
            date: '2026-12-21',
            kind: 'needLeftovers',
            source: {
              from: 'day',
              date: '2026-12-19'
            },
            note: null
          }
        ]}
        onAddEvent={onAddEvent}
        onEditEvent={onEditEvent}
      />
    )
    // A past day's event is shown but can't be changed.
    expect(screen.getByText('8 port.')).toBeTruthy()
    expect(
      screen.queryByRole('button', {
        name: /Fler portioner/
      })
    ).toBeNull()
    expect(
      screen.queryByRole('button', {
        name: 'Lägg till händelse Lör 19 dec'
      })
    ).toBeNull()

    expect(
      screen.getByText('Ingen middag', {
        selector: 'p'
      })
    ).toBeTruthy()
    expect(screen.getByText('Bio')).toBeTruthy()
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Ändra händelse: Ingen middag: Ingen middag, Bio'
      })
    )
    expect(onEditEvent).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'e2'
      })
    )

    expect(screen.getByText('Rester från lör 19 dec · 4 port')).toBeTruthy()
    expect(screen.getByText('Från lör')).toBeTruthy()
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Lägg till händelse Mån 21 dec'
      })
    )
    expect(onAddEvent).toHaveBeenCalledWith('2026-12-21')
  })
})

describe('PlanWeeks with freezer leftovers', () => {
  it('shows the meals from the freezer and their servings', () => {
    render(
      <PlanWeeks
        plan={{
          ...plan,
          days: [
            {
              date: '2026-12-21',
              noSuitableOption: null,
              dinner: {
                recipeId: 'rec-kottfarssas',
                servings: 6,
                leftoversOf: null,
                fromFreezer: [
                  {
                    mealId: 'm1',
                    recipeId: 'rec-kottfarssas',
                    servings: 2
                  },
                  {
                    mealId: 'm2',
                    recipeId: 'rec-kottfarssas',
                    servings: 4
                  }
                ]
              }
            }
          ]
        }}
        recipes={seedRecipes()}
        today="2026-12-20"
        events={[
          {
            id: 'e1',
            date: '2026-12-21',
            kind: 'needLeftovers',
            source: {
              from: 'freezer',
              mealIds: [
                'm1',
                'm2'
              ]
            },
            note: null
          }
        ]}
      />
    )
    expect(
      screen.getAllByRole('link', {
        name: 'Köttfärssås'
      })
    ).toHaveLength(1)
    expect(screen.getByText('Från frysen · 6 port')).toBeTruthy()
  })
})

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

  it('flags a day with no suitable option and says why', () => {
    render(
      <PlanWeeks
        plan={{
          ...plan,
          days: plan.days.map((day) =>
            day.date === '2026-12-20'
              ? {
                  ...day,
                  noSuitableOption: {
                    reasons: [
                      {
                        rule: 'weekdayTime',
                        maxMinutes: 30
                      },
                      {
                        rule: 'proteinGap',
                        ingredientIds: [
                          'ing-bacon'
                        ]
                      }
                    ]
                  }
                }
              : day
          )
        }}
        recipes={seedRecipes()}
        today="2026-12-19"
        ingredients={[
          {
            id: 'ing-bacon',
            name: 'Bacon'
          } as Ingredient
        ]}
      />
    )
    // The reasons stay hidden until the flag is clicked.
    expect(screen.queryByText('Därför blev dagen tom')).toBeNull()
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Inget passande recept'
      })
    )
    const popover = screen.getByRole('dialog')
    expect(within(popover).getByText('Därför blev dagen tom')).toBeTruthy()
    expect(
      within(within(popover).getByRole('list'))
        .getAllByRole('listitem')
        .map((item) => item.textContent)
    ).toEqual([
      'Max 30 min på söndagar',
      'Samma protein nyligen: bacon'
    ])
    expect(screen.queryByText('Inget förslag')).toBeNull()
  })
})
