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
import {
  ING_BACON,
  ING_NOTFARS,
  REC_GONE,
  REC_KOTTFARSSAS,
  REC_WRAPS
} from '@/api/mock-ids'
import { seedData } from '@/features/ingredients/mock-api'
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
      brokenRules: [],
      dinner: {
        recipeId: REC_WRAPS,
        servings: 4,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        side: null
      }
    },
    {
      date: '2026-12-20',
      noSuitableOption: null,
      brokenRules: [],
      dinner: null
    },
    {
      date: '2026-12-21',
      noSuitableOption: null,
      brokenRules: [],
      dinner: {
        recipeId: REC_GONE,
        servings: 4,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        side: null
      }
    },
    {
      date: '2026-12-22',
      noSuitableOption: null,
      brokenRules: [],
      dinner: {
        recipeId: REC_KOTTFARSSAS,
        servings: 6,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        side: null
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
              brokenRules: [],
              dinner: {
                recipeId: REC_WRAPS,
                servings: 4,
                leftoversOf: '2026-12-19',
                fromFreezer: [],
                packs: [],
                side: null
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
        name: 'Fler val lör 19 dec'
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
        name: 'Ändra villkor: Ingen middag: Ingen middag, Bio'
      })
    )
    expect(onEditEvent).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'e2'
      })
    )

    // The leftovers day says where they come from, in its footer.
    expect(
      screen.getByRole('button', {
        name: 'Ändra villkor: Rester: Rester från lör 19'
      })
    ).toBeTruthy()
    expect(screen.queryByText('Från lör')).toBeNull()
    fireEvent.keyDown(
      screen.getByRole('button', {
        name: 'Fler val mån 21 dec'
      }),
      {
        key: 'Enter'
      }
    )
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: 'Lägg till villkor'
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
              brokenRules: [],
              dinner: {
                recipeId: REC_KOTTFARSSAS,
                servings: 6,
                leftoversOf: null,
                fromFreezer: [
                  {
                    mealId: 'm1',
                    recipeId: REC_KOTTFARSSAS,
                    servings: 2
                  },
                  {
                    mealId: 'm2',
                    recipeId: REC_KOTTFARSSAS,
                    servings: 4
                  }
                ],
                packs: [],
                side: null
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
    expect(screen.getByText('Från frysen')).toBeTruthy()
    expect(screen.getByText('6 port')).toBeTruthy()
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
    ).toBe(`/recipes/${REC_WRAPS}`)
    expect(within(week51).getByText('4 port · 20 min')).toBeTruthy()
    expect(within(week51).getByText('Inget förslag')).toBeTruthy()
    expect(within(week51).getByText('Idag')).toBeTruthy()

    expect(within(week52).getByText('Borttaget recept')).toBeTruthy()
    expect(within(week52).getByText('6 port · 45 min')).toBeTruthy()
    // Only the plan's own days are list items.
    expect(within(week51).getAllByRole('listitem')).toHaveLength(2)
  })

  it('marks a day with no suitable option and lets you pick a recipe (#65)', () => {
    const onPickRecipe = vi.fn()
    const onAddEvent = vi.fn()
    render(
      <PlanWeeks
        plan={{
          ...plan,
          days: [
            ...plan.days.map((day) =>
              day.date === '2026-12-20'
                ? {
                    ...day,
                    noSuitableOption: {
                      reasons: []
                    }
                  }
                : day
            ),
            {
              date: '2026-12-23',
              brokenRules: [],
              dinner: null,
              noSuitableOption: null
            }
          ],
          lastDay: '2026-12-23'
        }}
        recipes={seedRecipes()}
        today="2026-12-19"
        onPickRecipe={onPickRecipe}
        onAddEvent={onAddEvent}
      />
    )
    // The flagged day has a violet edge, and its reasons behind Varför?.
    const flagged = screen.getByText('Inget passande recept').closest('li')
    expect(flagged?.querySelector('.bg-violet-500')).toBeTruthy()
    expect(screen.queryByText('Därför blev dagen tom')).toBeNull()
    fireEvent.click(
      within(flagged as HTMLElement).getByRole('button', {
        name: 'Varför?'
      })
    )
    expect(
      within(screen.getByRole('dialog')).getByText(
        'Receptbanken har inga huvudrätter'
      )
    ).toBeTruthy()
    fireEvent.click(
      within(flagged as HTMLElement).getByRole('button', {
        name: 'Välj recept Sön 20 dec'
      })
    )
    expect(onPickRecipe).toHaveBeenLastCalledWith('2026-12-20')

    // An empty day without the flag gets the button too.
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Välj recept Ons 23 dec'
      })
    )
    expect(onPickRecipe).toHaveBeenLastCalledWith('2026-12-23')

    // A day with a dinner gets no picker; conditions are in its menu.
    expect(
      screen.queryByRole('button', {
        name: 'Välj recept Tis 22 dec'
      })
    ).toBeNull()
    fireEvent.keyDown(
      screen.getByRole('button', {
        name: 'Fler val tis 22 dec'
      }),
      {
        key: 'Enter'
      }
    )
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: 'Lägg till villkor'
      })
    )
    expect(onAddEvent).toHaveBeenLastCalledWith('2026-12-22')
  })

  it('offers no picker on a day before today', () => {
    render(
      <PlanWeeks
        plan={plan}
        recipes={seedRecipes()}
        today="2026-12-21"
        onPickRecipe={vi.fn()}
      />
    )
    expect(
      screen.queryByRole('button', {
        name: /Välj recept/
      })
    ).toBeNull()
  })
})

describe('PlanWeeks with freezer packs (#69)', () => {
  it('sums up a dinner’s packs and lists them in a popover', async () => {
    const { ingredients } = seedData()
    render(
      <PlanWeeks
        plan={{
          ...plan,
          days: [
            {
              ...plan.days[3],
              dinner: {
                recipeId: REC_KOTTFARSSAS,
                servings: 6,
                leftoversOf: null,
                fromFreezer: [],
                packs: [
                  {
                    packId: 'p1',
                    ingredientId: ING_NOTFARS,
                    size: 400,
                    amount: 400
                  },
                  {
                    packId: 'p2',
                    ingredientId: ING_NOTFARS,
                    size: 400,
                    amount: 400
                  },
                  {
                    packId: 'p3',
                    ingredientId: ING_BACON,
                    size: 140,
                    amount: 140
                  }
                ],
                side: null
              }
            }
          ]
        }}
        recipes={seedRecipes()}
        ingredients={ingredients}
        today="2026-12-20"
      />
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: '3 förp. från frysen'
      })
    )
    const popover = await screen.findByText('Från frysen')
    const list = within(popover.parentElement as HTMLElement)
    expect(
      list.getAllByRole('listitem').map((item) => item.textContent)
    ).toEqual([
      '2 × Nötfärs 400 g',
      'Bacon 140 g'
    ])
  })

  it('shows nothing for a dinner without packs', () => {
    render(
      <PlanWeeks
        plan={plan}
        recipes={seedRecipes()}
        today="2026-12-20"
      />
    )
    expect(screen.queryByText(/från frysen/)).toBeNull()
  })
})
