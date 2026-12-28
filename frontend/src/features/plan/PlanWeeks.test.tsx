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
  REC_FLASKFILE,
  REC_GONE,
  REC_KOTTFARSSAS,
  REC_WRAPS
} from '@/api/mock-ids'
import { seedData } from '@/features/ingredients/mock-api'
import { cookingTime } from '@/features/recipes/labels'
import { seedRecipes } from '@/features/recipes/mock-api'
import { tk } from '@/test/tk'
import type { Plan, PlannedPack } from './api'
import {
  formatDay,
  formatWeekdayAndDay,
  weekdayShort,
  weekdayShortLower
} from './dates'
import { eventKindLabel, eventSummary } from './events'
import type { PlanEvent } from './events-api'
import { packsSummary, plannedPackLines } from './freezer-packs'
import { PlanWeeks } from './PlanWeeks'
import { noSuitableOptionLines } from './slot-rules'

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

/** "tis 22 dec", as the plan names a day in the middle of a text. */
const dayText = formatWeekdayAndDay
/** "tis 22", as a leftovers line names a day. */
const shortDay = (date: string) =>
  tk('planWeeks.shortDay', {
    weekday: weekdayShortLower(date),
    date: Number(date.slice(8))
  })
/** "Tis 22 dec", a day's heading. */
const dayLabel = (date: string) =>
  tk('planWeeks.dayLabel', {
    weekday: weekdayShort(date),
    day: formatDay(date)
  })
/** The name of a day's menu button. */
const menuLabel = (date: string) =>
  tk('planWeeks.menu.label', {
    day: dayText(date)
  })
/** Matches a text that starts with the key, whatever its values. */
const startsWithKey = (key: string) =>
  new RegExp(`^${key.replaceAll('.', '\\.')}`)

const plan: Plan = {
  id: 'plan-1',
  firstDay: '2026-12-19',
  lastDay: '2026-12-22',
  status: 'draft',
  keepLaterDinners: true,
  keepHandAddedDinners: true,
  days: [
    {
      date: '2026-12-19',
      noSuitableOption: null,
      brokenRules: [],
      swapDates: [],
      dinner: {
        recipeId: REC_WRAPS,
        recipeName: 'Recept',
        servings: 4,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        sides: [],
        extra: null
      }
    },
    {
      date: '2026-12-20',
      noSuitableOption: null,
      brokenRules: [],
      swapDates: [],
      dinner: null
    },
    {
      date: '2026-12-21',
      noSuitableOption: null,
      brokenRules: [],
      swapDates: [],
      dinner: {
        recipeId: REC_GONE,
        recipeName: 'Gammal gryta',
        servings: 4,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        sides: [],
        extra: null
      }
    },
    {
      date: '2026-12-22',
      noSuitableOption: null,
      brokenRules: [],
      swapDates: [],
      dinner: {
        recipeId: REC_KOTTFARSSAS,
        recipeName: 'Recept',
        servings: 6,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        sides: [],
        extra: null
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
              swapDates: [],
              dinner: {
                recipeId: REC_WRAPS,
                recipeName: 'Recept',
                servings: 4,
                leftoversOf: '2026-12-19',
                fromFreezer: [],
                packs: [],
                sides: [],
                extra: null
              }
            }
          : day
      )
    }
    const moreServings: PlanEvent = {
      id: 'e1',
      date: '2026-12-19',
      kind: 'moreServings',
      servings: 8,
      note: null
    }
    const noDinner: PlanEvent = {
      id: 'e2',
      date: '2026-12-20',
      kind: 'noDinner',
      note: 'Bio'
    }
    const needLeftovers: PlanEvent = {
      id: 'e3',
      date: '2026-12-21',
      kind: 'needLeftovers',
      source: {
        from: 'day',
        date: '2026-12-19'
      },
      note: null
    }
    render(
      <PlanWeeks
        plan={leftovers}
        recipes={seedRecipes()}
        today="2026-12-20"
        events={[
          moreServings,
          noDinner,
          needLeftovers
        ]}
        onAddEvent={onAddEvent}
        onEditEvent={onEditEvent}
      />
    )
    // A past day's event is shown but can't be changed.
    expect(screen.getByText(eventSummary(moreServings))).toBeTruthy()
    expect(
      screen.queryByRole('button', {
        name: (name) => name.includes(eventKindLabel('moreServings'))
      })
    ).toBeNull()
    expect(
      screen.queryByRole('button', {
        name: menuLabel('2026-12-19')
      })
    ).toBeNull()

    expect(
      screen.getByText(tk('planWeeks.day.noDinner'), {
        selector: 'p'
      })
    ).toBeTruthy()
    expect(screen.getByText('Bio')).toBeTruthy()
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('planWeeks.condition.change', {
          label: tk('planWeeks.condition.titleWithNote', {
            title: eventKindLabel('noDinner'),
            note: 'Bio'
          })
        })
      })
    )
    expect(onEditEvent).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'e2'
      })
    )

    // The leftovers day says where they come from in its footer, which
    // edits the condition; the cooking day says where they go (#71).
    expect(
      screen.getByText(
        tk('planWeeks.day.leftoversTo', {
          days: shortDay('2026-12-21')
        })
      )
    ).toBeTruthy()
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('planWeeks.condition.change', {
          label: tk('planWeeks.condition.kindWithSummary', {
            kind: eventKindLabel('needLeftovers'),
            summary: tk('planWeeks.day.leftoversFrom', {
              day: shortDay('2026-12-19')
            })
          })
        })
      })
    )
    expect(onEditEvent).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'e3'
      })
    )
    expect(screen.queryByText(eventSummary(needLeftovers))).toBeNull()
    fireEvent.keyDown(
      screen.getByRole('button', {
        name: menuLabel('2026-12-21')
      }),
      {
        key: 'Enter'
      }
    )
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: tk('planWeeks.menu.addCondition')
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
              swapDates: [],
              dinner: {
                recipeId: REC_KOTTFARSSAS,
                recipeName: 'Recept',
                servings: 6,
                leftoversOf: null,
                fromFreezer: [
                  {
                    mealId: 'm1',
                    recipeId: REC_KOTTFARSSAS,
                    recipeName: 'Köttfärssås',
                    servings: 2
                  },
                  {
                    mealId: 'm2',
                    recipeId: REC_KOTTFARSSAS,
                    recipeName: 'Köttfärssås',
                    servings: 4
                  }
                ],
                packs: [],
                sides: [],
                extra: null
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
    expect(screen.getByText(tk('planWeeks.day.fromFreezer'))).toBeTruthy()
    expect(
      screen.getByText(
        tk('planWeeks.day.servings', {
          servings: 6
        })
      )
    ).toBeTruthy()
  })
})

describe('PlanWeeks', () => {
  it("starts at today's week and names a past day whose recipe was deleted (#84)", () => {
    const dinner = (recipeId: string | null) => ({
      recipeId,
      recipeName: 'Gammal gryta',
      servings: 4,
      leftoversOf: null,
      fromFreezer: [],
      packs: [],
      sides: [],
      extra: null
    })
    // A merged plan can start long before today.
    const merged: Plan = {
      ...plan,
      status: 'active',
      keepLaterDinners: null,
      keepHandAddedDinners: null,
      firstDay: '2026-11-02',
      days: [
        '2026-11-02',
        '2026-12-14',
        '2026-12-21'
      ].map((date) => ({
        date,
        noSuitableOption: null,
        brokenRules: [],
        swapDates: [],
        dinner: dinner(date === '2026-12-21' ? REC_WRAPS : null)
      }))
    }
    render(
      <PlanWeeks
        plan={merged}
        recipes={seedRecipes()}
        today="2026-12-20"
      />
    )
    expect(
      screen.queryByRole('region', {
        name: tk('planWeeks.week', {
          week: 45
        })
      })
    ).toBeNull()
    const week51 = screen.getByRole('region', {
      name: tk('planWeeks.week', {
        week: 51
      })
    })
    expect(within(week51).getByText('Gammal gryta')).toBeTruthy()
  })

  it('shows each plan day in its week', () => {
    render(
      <PlanWeeks
        plan={plan}
        recipes={seedRecipes()}
        today="2026-12-20"
      />
    )
    const week51 = screen.getByRole('region', {
      name: tk('planWeeks.week', {
        week: 51
      })
    })
    const week52 = screen.getByRole('region', {
      name: tk('planWeeks.week', {
        week: 52
      })
    })

    expect(
      within(week51)
        .getByRole('link', {
          name: 'Baconwraps'
        })
        .getAttribute('href')
    ).toBe(`/recipes/${REC_WRAPS}`)
    expect(
      within(week51).getByText(
        tk('planWeeks.day.servingsAndMinutes', {
          servings: 4,
          time: cookingTime(20)
        })
      )
    ).toBeTruthy()
    expect(
      within(week51).getByText(tk('planWeeks.day.noSuggestion'))
    ).toBeTruthy()
    expect(within(week51).getByText(tk('planWeeks.day.today'))).toBeTruthy()

    // A recipe that isn't in the list shows the dinner's own name.
    expect(within(week52).getByText('Gammal gryta')).toBeTruthy()
    expect(
      within(week52).getByText(
        tk('planWeeks.day.servingsAndMinutes', {
          servings: 6,
          time: cookingTime(45)
        })
      )
    ).toBeTruthy()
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
              swapDates: [],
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
    const flagged = screen
      .getByText(tk('planWeeks.day.noSuitableRecipe'))
      .closest('li')
    expect(flagged?.querySelector('.bg-violet-500')).toBeTruthy()
    expect(screen.queryByText(tk('planWeeks.day.whyTitle'))).toBeNull()
    fireEvent.click(
      within(flagged as HTMLElement).getByRole('button', {
        name: tk('planWeeks.day.why')
      })
    )
    expect(
      within(screen.getByRole('dialog')).getByText(
        noSuitableOptionLines(
          {
            reasons: []
          },
          '2026-12-20'
        )[0]
      )
    ).toBeTruthy()
    fireEvent.click(
      within(flagged as HTMLElement).getByRole('button', {
        name: tk('planWeeks.pickRecipeOn', {
          day: dayLabel('2026-12-20')
        })
      })
    )
    expect(onPickRecipe).toHaveBeenLastCalledWith('2026-12-20')

    // An empty day without the flag gets the button too.
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('planWeeks.pickRecipeOn', {
          day: dayLabel('2026-12-23')
        })
      })
    )
    expect(onPickRecipe).toHaveBeenLastCalledWith('2026-12-23')

    // A day with a dinner gets no picker; conditions are in its menu.
    expect(
      screen.queryByRole('button', {
        name: tk('planWeeks.pickRecipeOn', {
          day: dayLabel('2026-12-22')
        })
      })
    ).toBeNull()
    fireEvent.keyDown(
      screen.getByRole('button', {
        name: menuLabel('2026-12-22')
      }),
      {
        key: 'Enter'
      }
    )
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: tk('planWeeks.menu.addCondition')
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
        name: startsWithKey('planWeeks.pickRecipe')
      })
    ).toBeNull()
  })
})

describe('PlanWeeks with freezer packs (#69)', () => {
  it('sums up a dinner’s packs and lists them in a popover', async () => {
    const { ingredients } = seedData()
    const packs: PlannedPack[] = [
      {
        deducted: true,
        packId: 'p1',
        ingredientId: ING_NOTFARS,
        size: 400,
        amount: 400
      },
      {
        deducted: true,
        packId: 'p2',
        ingredientId: ING_NOTFARS,
        size: 400,
        amount: 400
      },
      {
        deducted: true,
        packId: 'p3',
        ingredientId: ING_BACON,
        size: 140,
        amount: 140
      }
    ]
    render(
      <PlanWeeks
        plan={{
          ...plan,
          // A draft leaves them out.
          status: 'active',
          keepLaterDinners: null,
          keepHandAddedDinners: null,
          days: [
            {
              ...plan.days[3],
              dinner: {
                recipeId: REC_KOTTFARSSAS,
                recipeName: 'Recept',
                servings: 6,
                leftoversOf: null,
                fromFreezer: [],
                packs,
                sides: [],
                extra: null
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
        name: packsSummary(3)
      })
    )
    const popover = await screen.findByText(tk('planWeeks.day.packsTitle'))
    const list = within(popover.parentElement as HTMLElement)
    // Two lines: the two packs of Nötfärs merged, then Bacon.
    const lines = plannedPackLines(packs, ingredients)
    expect(lines).toHaveLength(2)
    expect(lines[0]).toContain('Nötfärs')
    expect(lines[1]).toContain('Bacon')
    expect(
      list.getAllByRole('listitem').map((item) => item.textContent)
    ).toEqual(lines)
  })

  it('marks a pack the active plan has not taken yet as ej uttagen (#277)', async () => {
    const { ingredients } = seedData()
    const packs: PlannedPack[] = [
      {
        deducted: true,
        packId: 'p1',
        ingredientId: ING_NOTFARS,
        size: 400,
        amount: 400
      },
      {
        deducted: false,
        packId: 'p3',
        ingredientId: ING_BACON,
        size: 140,
        amount: 140
      }
    ]
    render(
      <PlanWeeks
        plan={{
          ...plan,
          status: 'active',
          keepLaterDinners: null,
          keepHandAddedDinners: null,
          days: [
            {
              ...plan.days[3],
              dinner: {
                recipeId: REC_KOTTFARSSAS,
                recipeName: 'Recept',
                servings: 6,
                leftoversOf: null,
                fromFreezer: [],
                packs,
                sides: [],
                extra: null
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
        name: packsSummary(2)
      })
    )
    const popover = await screen.findByText(tk('planWeeks.day.packsTitle'))
    const items = within(popover.parentElement as HTMLElement)
      .getAllByRole('listitem')
      .map((item) => item.textContent ?? '')
    expect(items[0]).not.toContain('plan.freezerPacks.notTaken')
    expect(items[0]).toContain('Nötfärs')
    expect(items[1]).toContain('plan.freezerPacks.notTaken')
    expect(items[1]).toContain('Bacon')
  })

  it('shows nothing for a dinner without packs', () => {
    render(
      <PlanWeeks
        plan={plan}
        recipes={seedRecipes()}
        today="2026-12-20"
      />
    )
    // The summary's key, whatever the number of packs.
    expect(
      screen.queryByText(startsWithKey(packsSummary(1).split(' ')[0]))
    ).toBeNull()
    expect(screen.queryByText(tk('planWeeks.day.fromFreezer'))).toBeNull()
  })
})

describe('PlanWeeks with a leftovers day the planner made (#71)', () => {
  const planned: Plan = {
    ...plan,
    days: plan.days.map((day) =>
      day.date === '2026-12-19' && day.dinner
        ? {
            ...day,
            dinner: {
              ...day.dinner,
              extra: {
                use: 'day',
                servings: 4,
                date: '2026-12-20'
              }
            }
          }
        : day.date === '2026-12-20'
          ? {
              ...day,
              dinner: {
                recipeId: REC_WRAPS,
                recipeName: 'Recept',
                servings: 4,
                leftoversOf: '2026-12-19',
                fromFreezer: [],
                packs: [],
                sides: [],
                extra: null
              }
            }
          : day
    )
  }

  it('names both days, and opens the cooking day’s Rester choice', () => {
    const onSetExtra = vi.fn()
    render(
      <PlanWeeks
        plan={{
          ...planned,
          days: planned.days.map((day) =>
            day.date === '2026-12-19' && day.dinner
              ? {
                  ...day,
                  dinner: {
                    ...day.dinner,
                    recipeId: REC_FLASKFILE,
                    extra: {
                      use: 'day',
                      servings: 4,
                      date: '2026-12-20'
                    }
                  }
                }
              : day
          )
        }}
        recipes={seedRecipes()}
        today="2026-12-19"
        onSetExtra={onSetExtra}
      />
    )
    expect(
      screen.getByRole('button', {
        name: tk('planWeeks.extra.change', {
          text: tk('planWeeks.day.leftoversTo', {
            days: shortDay('2026-12-20')
          })
        })
      })
    ).toBeTruthy()
    fireEvent.keyDown(
      screen.getByRole('button', {
        name: tk('planWeeks.extra.change', {
          text: tk('planWeeks.day.leftoversFrom', {
            day: shortDay('2026-12-19')
          })
        })
      }),
      {
        key: 'Enter'
      }
    )
    const options = screen.getAllByRole('menuitemradio')
    expect(options[0].textContent).toBe(
      tk('planWeeks.extra.eatOn', {
        day: dayText('2026-12-20')
      })
    )
    expect(options[0].getAttribute('aria-checked')).toBe('true')
    fireEvent.click(
      screen.getByRole('menuitemradio', {
        name: tk('planWeeks.extra.none')
      })
    )
    expect(onSetExtra).toHaveBeenCalledWith('2026-12-19', {
      use: 'none'
    })
  })

  it('shows plain lines when the choice can’t change', () => {
    render(
      <PlanWeeks
        plan={planned}
        recipes={seedRecipes()}
        today="2026-12-19"
      />
    )
    expect(
      screen.getByText(
        tk('planWeeks.day.leftoversTo', {
          days: shortDay('2026-12-20')
        })
      )
    ).toBeTruthy()
    expect(
      screen.getByText(
        tk('planWeeks.day.leftoversFrom', {
          day: shortDay('2026-12-19')
        })
      )
    ).toBeTruthy()
    expect(
      screen.queryByRole('button', {
        name: startsWithKey('planWeeks.extra.change')
      })
    ).toBeNull()
  })
})

describe('PlanWeeks with extra servings (#71)', () => {
  const dinner = (
    recipeId: string,
    servings: number,
    more: Partial<NonNullable<Plan['days'][number]['dinner']>> = {}
  ) => ({
    recipeId,
    recipeName: 'Recept',
    servings,
    leftoversOf: null,
    fromFreezer: [],
    packs: [],
    sides: [],
    extra: null,
    ...more
  })
  const extraPlan: Plan = {
    ...plan,
    days: [
      {
        date: '2026-12-19',
        noSuitableOption: null,
        brokenRules: [],
        swapDates: [],
        dinner: dinner(REC_FLASKFILE, 8, {
          extra: {
            use: 'day',
            servings: 4,
            date: '2026-12-20'
          }
        })
      },
      {
        date: '2026-12-20',
        noSuitableOption: null,
        brokenRules: [],
        swapDates: [],
        dinner: dinner(REC_FLASKFILE, 4, {
          leftoversOf: '2026-12-19'
        })
      },
      {
        date: '2026-12-21',
        noSuitableOption: null,
        brokenRules: [],
        swapDates: [],
        dinner: dinner(REC_KOTTFARSSAS, 8, {
          extra: {
            use: 'freezer',
            servings: 4,
            date: null
          }
        })
      },
      {
        date: '2026-12-22',
        noSuitableOption: null,
        brokenRules: [],
        swapDates: [],
        dinner: dinner(REC_WRAPS, 4)
      }
    ]
  }
  const openRester = (date: string) => {
    fireEvent.keyDown(
      screen.getByRole('button', {
        name: menuLabel(date)
      }),
      {
        key: 'Enter'
      }
    )
    fireEvent.keyDown(
      screen.getByRole('menuitem', {
        name: tk('planWeeks.menu.leftovers')
      }),
      {
        key: 'ArrowRight'
      }
    )
    return screen.getAllByRole('menuitemradio')
  }

  it('lets the extra go to a day within the window, or nowhere', () => {
    const onSetExtra = vi.fn()
    render(
      <PlanWeeks
        plan={extraPlan}
        recipes={seedRecipes()}
        today="2026-12-19"
        onSetExtra={onSetExtra}
      />
    )
    // Fläskfilé can't be frozen, so there's no Frys in.
    const options = openRester('2026-12-19')
    expect(options.map((o) => o.textContent)).toEqual([
      tk('planWeeks.extra.eatOn', {
        day: dayText('2026-12-20')
      }),
      tk('planWeeks.extra.eatOn', {
        day: dayText('2026-12-21')
      }) +
        tk('planWeeks.extra.insteadOf', {
          name: 'Köttfärssås'
        }),
      tk('planWeeks.extra.none')
    ])
    expect(options[0].getAttribute('aria-checked')).toBe('true')
    fireEvent.click(options[2])
    expect(onSetExtra).toHaveBeenCalledWith('2026-12-19', {
      use: 'none'
    })
  })

  it('keeps the day that eats the extra as the current choice when it has a condition (#379)', () => {
    render(
      <PlanWeeks
        plan={extraPlan}
        recipes={seedRecipes()}
        today="2026-12-19"
        onSetExtra={vi.fn()}
        events={[
          '2026-12-20',
          '2026-12-21'
        ].map((date) => ({
          id: date,
          date,
          note: null,
          kind: 'moreServings',
          servings: 6
        }))}
      />
    )
    const options = openRester('2026-12-19')
    expect(options.map((o) => o.textContent)).toEqual([
      tk('planWeeks.extra.eatOn', {
        day: dayText('2026-12-20')
      }),
      tk('planWeeks.extra.none')
    ])
    expect(options[0].getAttribute('aria-checked')).toBe('true')
  })

  it('shows servings for the freezer, and offers it for a freezable recipe', () => {
    const onSetExtra = vi.fn()
    render(
      <PlanWeeks
        plan={extraPlan}
        recipes={seedRecipes()}
        today="2026-12-19"
        onSetExtra={onSetExtra}
      />
    )
    expect(
      screen
        .getByText(
          tk('planWeeks.day.toFreezer', {
            servings: 4
          })
        )
        .closest('li')?.textContent
    ).toContain('Köttfärssås')
    const options = openRester('2026-12-21')
    const freezer = options.find(
      (o) => o.textContent === tk('planWeeks.extra.freeze')
    )
    expect(freezer?.getAttribute('aria-checked')).toBe('true')
    fireEvent.click(options[0])
    expect(onSetExtra).toHaveBeenCalledWith('2026-12-21', {
      use: 'day',
      date: '2026-12-22'
    })
  })
})

describe('PlanWeeks with a box a later day eats (#71)', () => {
  it('names the day, and keeps Frys in until that day changes', () => {
    const onSetExtra = vi.fn()
    const day = (date: string, recipeId: string, servings: number) => ({
      date,
      noSuitableOption: null,
      brokenRules: [],
      swapDates: [],
      dinner: {
        recipeId,
        recipeName: 'Recept',
        servings,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        sides: [],
        extra: null
      }
    })
    render(
      <PlanWeeks
        plan={{
          ...plan,
          days: [
            {
              ...day('2026-12-19', REC_KOTTFARSSAS, 8),
              dinner: {
                ...day('2026-12-19', REC_KOTTFARSSAS, 8).dinner,
                extra: {
                  use: 'freezer',
                  servings: 4,
                  date: null
                }
              }
            },
            day('2026-12-20', REC_WRAPS, 4),
            day('2026-12-21', REC_WRAPS, 4),
            day('2026-12-22', REC_WRAPS, 4)
          ]
        }}
        recipes={seedRecipes()}
        today="2026-12-19"
        onSetExtra={onSetExtra}
        plannedMeals={[
          {
            id: 'p1',
            recipeId: REC_KOTTFARSSAS,
            servings: 4,
            addedOn: '2026-12-19',
            plannedFor: '2026-12-22',
            plannedFrom: '2026-12-19'
          }
        ]}
      />
    )
    fireEvent.keyDown(
      screen.getByRole('button', {
        name: tk('planWeeks.extra.change', {
          text: tk('planWeeks.day.toFreezerEatenOn', {
            servings: 4,
            day: shortDay('2026-12-22')
          })
        })
      }),
      {
        key: 'Enter'
      }
    )
    const options = screen.getAllByRole('menuitemradio')
    expect(
      options.map((o) => o.getAttribute('aria-disabled') === 'true')
    ).toEqual([
      true,
      true,
      false,
      true
    ])
    expect(
      screen.getByText(
        tk('planWeeks.extra.boxEatenOn', {
          day: dayText('2026-12-22')
        })
      )
    ).toBeTruthy()
  })
})

describe('PlanWeeks with a leftovers day whose source is outside the plan (#207)', () => {
  it('shows an empty day with its chip, not No suitable option', () => {
    // 2026-12-20 is empty, with no explanation, as the contract has it.
    const leftovers: PlanEvent = {
      id: 'e-out',
      date: '2026-12-20',
      kind: 'needLeftovers',
      source: {
        from: 'day',
        date: '2026-12-18'
      },
      note: null
    }
    render(
      <PlanWeeks
        plan={plan}
        recipes={seedRecipes()}
        today="2026-12-19"
        events={[
          leftovers
        ]}
      />
    )
    expect(
      screen.getByText(
        tk('planWeeks.day.noLeftoversFrom', {
          day: formatWeekdayAndDay('2026-12-18')
        })
      )
    ).toBeTruthy()
    expect(screen.queryByText(tk('planWeeks.day.noSuitableRecipe'))).toBeNull()
  })
})
