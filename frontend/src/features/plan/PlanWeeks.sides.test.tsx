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
  ING_BROCCOLI,
  ING_GRADDE,
  REC_FLASKFILE,
  REC_KOTTFARSSAS,
  REC_ROSTAD_BROCCOLI,
  REC_WRAPS
} from '@/api/mock-ids'
import { seedData } from '@/features/ingredients/mock-api'
import type { PreferredSide } from '@/features/recipes/api'
import { cookingTime } from '@/features/recipes/labels'
import { seedRecipes } from '@/features/recipes/mock-api'
import { planSide, sideRef } from '@/features/recipes/sides'
import { tk } from '@/test/tk'
import type { Plan, PlanDay } from './api'
import {
  formatDay,
  formatWeekdayAndDay,
  weekdayShort,
  weekdayShortLower
} from './dates'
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

/** The name of a day's menu button. */
const menuLabel = (date: string) =>
  tk('planWeeks.menu.label', {
    day: formatWeekdayAndDay(date)
  })
/** "Tis 22 dec", a day's heading. */
const dayLabel = (date: string) =>
  tk('planWeeks.dayLabel', {
    weekday: weekdayShort(date),
    day: formatDay(date)
  })
/** A side under its dinner: the screen reader prefix, then the name. */
const sideText = (name: string) => `${tk('planWeeks.side.srPrefix')} ${name}`
/** The same as a link's or button's name, where the space may be trimmed. */
const sideName = (name: string) =>
  new RegExp(
    `^${tk('planWeeks.side.srPrefix').replaceAll('.', '\\.')} ?${name}$`
  )

const broccoli: PreferredSide = {
  kind: 'ingredient',
  ingredientId: ING_BROCCOLI,
  always: true,
  amount: 600
}
const rostad: PreferredSide = {
  kind: 'recipe',
  recipeId: REC_ROSTAD_BROCCOLI,
  always: true,
  servings: 6
}

/** The side on a dinner for 4 of a recipe for 4, made that day. */
const served = (side: PreferredSide) =>
  planSide(
    side,
    {
      servings: 4
    },
    4,
    side.kind === 'recipe'
  )

const day = (
  date: string,
  recipeId: string,
  sides: PreferredSide[],
  extra: Partial<NonNullable<PlanDay['dinner']>> = {}
): PlanDay => ({
  date,
  dinner: {
    recipeId,
    recipeName: 'Recept',
    servings: 4,
    leftoversOf: null,
    fromFreezer: [],
    packs: [],
    sides: sides.map(served),
    extra: null,
    ...extra
  },
  noSuitableOption: null,
  brokenRules: [],
  swapDates: []
})

// Fläskfilé has Ugnsrostad broccoli (a side recipe), Köttfärssås has broccoli
// (an ingredient), and Baconwraps has no sides.
const plan: Plan = {
  id: 'plan-1',
  firstDay: '2026-12-21',
  lastDay: '2026-12-25',
  status: 'draft',
  keepLaterDinners: true,
  keepHandAddedDinners: true,
  days: [
    day('2026-12-21', REC_FLASKFILE, [
      rostad
    ]),
    day('2026-12-22', REC_KOTTFARSSAS, [
      broccoli
    ]),
    day(
      '2026-12-23',
      REC_KOTTFARSSAS,
      [
        broccoli
      ],
      {
        leftoversOf: '2026-12-22'
      }
    ),
    day('2026-12-24', REC_WRAPS, []),
    day('2026-12-25', REC_FLASKFILE, [], {
      fromFreezer: [
        {
          mealId: 'm1',
          recipeId: REC_FLASKFILE,
          recipeName: 'Fläskfilé',
          servings: 4
        }
      ]
    })
  ]
}

function renderPlan(props: Partial<Parameters<typeof PlanWeeks>[0]> = {}) {
  render(
    <PlanWeeks
      plan={plan}
      recipes={seedRecipes()}
      ingredients={seedData().ingredients}
      today="2026-12-21"
      events={[
        {
          id: 'e1',
          date: '2026-12-23',
          kind: 'needLeftovers',
          source: {
            from: 'day',
            date: '2026-12-22'
          },
          note: null
        }
      ]}
      {...props}
    />
  )
}

const cell = (date: string) =>
  screen
    .getAllByRole('listitem')
    .find((item) => item.textContent?.startsWith(dayLabel(date))) as HTMLElement

/** What `date`'s day says, in order, without its heading and footer. */
const textsOf = (date: string) =>
  [
    ...cell(date).querySelectorAll('p')
  ].map((p) => p.textContent)

const openMenu = (date: string) =>
  fireEvent.keyDown(
    screen.getByRole('button', {
      name: menuLabel(date)
    }),
    {
      key: 'Enter'
    }
  )

describe('PlanWeeks sides (#73)', () => {
  it('shows each dinner’s side, a leftovers day’s too', () => {
    renderPlan()
    expect(cell('2026-12-21').textContent).toContain(
      sideText('Ugnsrostad broccoli')
    )
    expect(cell('2026-12-22').textContent).toContain(sideText('Broccoli'))
    expect(cell('2026-12-23').textContent).toContain(sideText('Broccoli'))
    expect(cell('2026-12-24').textContent).not.toContain(
      tk('planWeeks.side.srPrefix')
    )
    expect(cell('2026-12-25').textContent).not.toContain(
      tk('planWeeks.side.srPrefix')
    )
  })

  it('opens a side recipe for what the day makes of it, and links to it without a drawer', () => {
    const onOpenRecipe = vi.fn()
    renderPlan({
      onOpenRecipe
    })
    fireEvent.click(
      screen.getByRole('button', {
        name: sideName('Ugnsrostad broccoli')
      })
    )
    expect(onOpenRecipe).toHaveBeenCalledWith(
      REC_ROSTAD_BROCCOLI,
      '2026-12-21',
      // Six for the main's four servings, which is what the day cooks.
      6
    )
    // An ingredient side is plain text.
    expect(
      screen.queryByRole('button', {
        name: sideName('Broccoli')
      })
    ).toBeNull()

    cleanup()
    renderPlan()
    expect(
      screen
        .getByRole('link', {
          name: sideName('Ugnsrostad broccoli')
        })
        .getAttribute('href')
    ).toBe(`/recipes/${REC_ROSTAD_BROCCOLI}`)
  })

  it('switches the always sides and picks one varied, or none (#338)', () => {
    const onSetSides = vi.fn()
    const cream: PreferredSide = {
      kind: 'ingredient',
      ingredientId: ING_GRADDE,
      always: false,
      amount: 100
    }
    const variedRostad: PreferredSide = {
      ...rostad,
      always: false
    }
    const openSides = (sides: PreferredSide[]) => {
      cleanup()
      onSetSides.mockClear()
      renderPlan({
        onSetSides,
        recipes: seedRecipes().map((recipe) =>
          recipe.id === REC_KOTTFARSSAS
            ? {
                ...recipe,
                sides: [
                  broccoli,
                  cream,
                  variedRostad
                ]
              }
            : recipe
        ),
        plan: {
          ...plan,
          days: plan.days.map((d) =>
            d.date === '2026-12-22' && d.dinner
              ? {
                  ...d,
                  dinner: {
                    ...d.dinner,
                    sides: sides.map(served)
                  }
                }
              : d
          )
        }
      })
      openMenu('2026-12-22')
      fireEvent.keyDown(
        screen.getByRole('menuitem', {
          name: tk('planWeeks.menu.changeSide')
        }),
        {
          key: 'ArrowRight'
        }
      )
      return {
        always: screen.getAllByRole('menuitemcheckbox'),
        varied: screen.getAllByRole('menuitemradio')
      }
    }

    const { always, varied } = openSides([
      broccoli,
      cream
    ])
    expect(always.map((o) => o.textContent)).toEqual([
      'Broccoli'
    ])
    expect(varied.map((o) => o.textContent)).toEqual([
      'Grädde',
      'Ugnsrostad broccoli',
      tk('planWeeks.menu.noVariedSide')
    ])
    expect(always[0].getAttribute('aria-checked')).toBe('true')
    expect(varied[0].getAttribute('aria-checked')).toBe('true')
    // Another varied one replaces the first, and the always side stays.
    fireEvent.click(varied[1])
    expect(onSetSides).toHaveBeenCalledWith('2026-12-22', [
      sideRef(broccoli),
      sideRef(variedRostad)
    ])

    fireEvent.click(
      openSides([
        broccoli,
        cream
      ]).varied[2]
    )
    expect(onSetSides).toHaveBeenCalledWith('2026-12-22', [
      sideRef(broccoli)
    ])

    fireEvent.click(
      openSides([
        broccoli,
        cream
      ]).always[0]
    )
    expect(onSetSides).toHaveBeenCalledWith('2026-12-22', [
      sideRef(cream)
    ])

    fireEvent.click(openSides([]).always[0])
    expect(onSetSides).toHaveBeenCalledWith('2026-12-22', [
      sideRef(broccoli)
    ])
  })

  it('tells an always side from a varied one (#338)', () => {
    renderPlan({
      plan: {
        ...plan,
        days: [
          day('2026-12-21', REC_KOTTFARSSAS, [
            broccoli,
            {
              ...rostad,
              always: false
            }
          ])
        ]
      }
    })
    const iconOf = (prefix: string) =>
      screen.getByText(prefix).closest('p')?.querySelector('svg')
    expect(
      iconOf(tk('planWeeks.side.srPrefix'))?.classList.contains('lucide-plus')
    ).toBe(true)
    expect(
      iconOf(tk('planWeeks.side.srPrefixVaried'))?.classList.contains(
        'lucide-salad'
      )
    ).toBe(true)
  })

  describe('leftovers per side (#341)', () => {
    const cooking = '2026-12-22'
    const eating = '2026-12-23'
    const leftoverPlan = (
      eaten: boolean,
      brokenRules: PlanDay['brokenRules'] = []
    ): Plan => ({
      ...plan,
      days: [
        day(cooking, REC_KOTTFARSSAS, [
          rostad,
          broccoli
        ]),
        {
          ...day(eating, REC_KOTTFARSSAS, [], {
            leftoversOf: cooking,
            sides: [
              {
                ...served(rostad),
                leftovers: eaten,
                needsCooking: !eaten,
                canBeLeftovers: true
              },
              served(broccoli)
            ]
          }),
          brokenRules
        }
      ]
    })
    const recipes = seedRecipes().map((recipe) =>
      recipe.id === REC_KOTTFARSSAS
        ? {
            ...recipe,
            sides: [
              rostad,
              broccoli
            ]
          }
        : recipe
    )

    it('tells what a leftovers day eats from what it makes', () => {
      renderPlan({
        plan: leftoverPlan(true),
        recipes
      })
      expect(textsOf(eating).slice(0, 6)).toEqual([
        tk('planWeeks.day.partLeftovers'),
        'Köttfärssås',
        sideText('Ugnsrostad broccoli'),
        // A plain ingredient has nothing to cook (#407).
        tk('planWeeks.day.partPrepare'),
        sideText('Broccoli'),
        tk('planWeeks.day.servings', {
          servings: 4
        })
      ])
      // The cooking day names the side it makes for both days.
      expect(textsOf(cooking)).toContain(
        tk('planWeeks.day.leftoversToWith', {
          days: tk('planWeeks.shortDay', {
            weekday: weekdayShortLower(eating),
            date: 23
          }),
          sides: 'Ugnsrostad broccoli'
        })
      )
    })

    it('lists what it cooks before what it only prepares (#407)', () => {
      renderPlan({
        plan: leftoverPlan(false),
        recipes
      })
      expect(textsOf(eating).slice(0, 6)).toEqual([
        tk('planWeeks.day.partLeftovers'),
        'Köttfärssås',
        tk('planWeeks.day.partMake'),
        sideText('Ugnsrostad broccoli'),
        tk('planWeeks.day.partPrepare'),
        sideText('Broccoli')
      ])
    })

    /**
     * The leftovers day when the backend says this about the side recipe, or
     * nothing, as one from before #413 did.
     */
    const renderSaying = (needsCooking: boolean | undefined) => {
      const answered = leftoverPlan(false)
      renderPlan({
        plan: {
          ...answered,
          days: answered.days.map((d) =>
            d.date === eating && d.dinner
              ? {
                  ...d,
                  dinner: {
                    ...d.dinner,
                    sides: d.dinner.sides.map((side) =>
                      side.kind === 'recipe'
                        ? {
                            ...side,
                            needsCooking: needsCooking as boolean
                          }
                        : side
                    )
                  }
                }
              : d
          )
        },
        recipes
      })
    }

    it('goes by the backend, not by the recipe’s cooking time (#407)', () => {
      expect(
        recipes.find((r) => r.id === REC_ROSTAD_BROCCOLI)?.cookingMinutes
      ).toBeGreaterThan(0)
      renderSaying(false)
      expect(textsOf(eating).slice(2, 5)).toEqual([
        tk('planWeeks.day.partPrepare'),
        sideText('Ugnsrostad broccoli'),
        sideText('Broccoli')
      ])
      expect(textsOf(eating)).not.toContain(tk('planWeeks.day.partMake'))
    })

    it('puts no label on a side the backend says nothing about (#407)', () => {
      renderSaying(undefined)
      expect(textsOf(eating).slice(2, 5)).toEqual([
        tk('planWeeks.day.partPrepare'),
        sideText('Broccoli'),
        sideText('Ugnsrostad broccoli')
      ])
      expect(textsOf(eating)).not.toContain(tk('planWeeks.day.partMake'))
    })

    it('shows what a freezer day makes', () => {
      renderPlan({
        plan: {
          ...plan,
          days: [
            day(
              '2026-12-25',
              REC_FLASKFILE,
              [
                broccoli,
                rostad
              ],
              {
                fromFreezer: plan.days[4].dinner?.fromFreezer
              }
            )
          ]
        }
      })
      expect(textsOf('2026-12-25').slice(2, 6)).toEqual([
        tk('planWeeks.day.partMake'),
        sideText('Ugnsrostad broccoli'),
        tk('planWeeks.day.partPrepare'),
        sideText('Broccoli')
      ])
    })

    it('says which side takes too long, its time and the limit', () => {
      renderPlan({
        plan: leftoverPlan(false, [
          {
            rule: 'weekdayTime',
            maxMinutes: 10,
            side: {
              recipeId: REC_ROSTAD_BROCCOLI,
              cookingMinutes: 20
            }
          }
        ]),
        recipes
      })
      expect(textsOf(eating)).toContain(
        tk('plan.slotRules.sideTime', {
          side: 'Ugnsrostad broccoli',
          minutes: 20,
          max: 10
        })
      )
    })

    it('switches a side between leftovers and made that day', () => {
      const onSetSides = vi.fn()
      renderPlan({
        plan: leftoverPlan(true),
        recipes,
        onSetSides
      })
      openMenu(eating)
      fireEvent.keyDown(
        screen.getByRole('menuitem', {
          name: tk('planWeeks.menu.changeSide')
        }),
        {
          key: 'ArrowRight'
        }
      )
      const choices = within(
        screen.getByRole('group', {
          name: tk('planWeeks.menu.eatOrMake', {
            side: 'Ugnsrostad broccoli'
          })
        })
      ).getAllByRole('menuitemradio')
      expect(choices.map((c) => c.getAttribute('aria-checked'))).toEqual([
        'true',
        'false'
      ])
      fireEvent.click(choices[1])
      expect(onSetSides).toHaveBeenCalledWith(eating, [
        {
          ...sideRef(rostad),
          leftovers: false
        },
        sideRef(broccoli)
      ])
    })

    it('offers the switch only on the sides the backend says (#432)', () => {
      const switches = (
        rostadCan: boolean | undefined,
        broccoliCan: boolean | undefined
      ) => {
        cleanup()
        // The cooking day has both, and Ugnsrostad broccoli is leftovers now:
        // neither decides it.
        const answered = leftoverPlan(true)
        renderPlan({
          plan: {
            ...answered,
            days: answered.days.map((d) =>
              d.date === eating && d.dinner
                ? {
                    ...d,
                    dinner: {
                      ...d.dinner,
                      sides: d.dinner.sides.map((side) => ({
                        ...side,
                        canBeLeftovers: (side.kind === 'recipe'
                          ? rostadCan
                          : broccoliCan) as boolean
                      }))
                    }
                  }
                : d
            )
          },
          recipes,
          onSetSides: vi.fn()
        })
        openMenu(eating)
        fireEvent.keyDown(
          screen.getByRole('menuitem', {
            name: tk('planWeeks.menu.changeSide')
          }),
          {
            key: 'ArrowRight'
          }
        )
        return [
          'Ugnsrostad broccoli',
          'Broccoli'
        ].filter((side) =>
          screen.queryByRole('group', {
            name: tk('planWeeks.menu.eatOrMake', {
              side
            })
          })
        )
      }

      expect(switches(true, true)).toEqual([
        'Ugnsrostad broccoli',
        'Broccoli'
      ])
      expect(switches(false, true)).toEqual([
        'Broccoli'
      ])
      expect(switches(true, false)).toEqual([
        'Ugnsrostad broccoli'
      ])
      // An answer without the field offers nothing.
      expect(switches(undefined, undefined)).toEqual([])
    })
  })

  describe('the time of a cooking day (#362)', () => {
    const DATE = '2026-12-21'
    /** Fläskfilé and its side recipe, with these cooking times. */
    const renderDay = (
      mainMinutes: number,
      sideMinutes: number,
      brokenRules: PlanDay['brokenRules'] = []
    ) =>
      renderPlan({
        plan: {
          ...plan,
          days: [
            {
              ...day(DATE, REC_FLASKFILE, [
                rostad
              ]),
              brokenRules
            }
          ]
        },
        recipes: seedRecipes().map((recipe) => ({
          ...recipe,
          cookingMinutes:
            recipe.id === REC_FLASKFILE ? mainMinutes : sideMinutes
        }))
      })
    const minutesText = (minutes: number) =>
      tk('planWeeks.day.servingsAndMinutes', {
        servings: 4,
        time: cookingTime(minutes)
      })

    it('is the side’s when the side is slower, and the warning names it', () => {
      renderDay(30, 45, [
        {
          rule: 'weekdayTime',
          maxMinutes: 40,
          side: {
            recipeId: REC_ROSTAD_BROCCOLI,
            cookingMinutes: 45
          }
        }
      ])
      expect(textsOf(DATE)).toContain(minutesText(45))
      expect(textsOf(DATE)).toContain(
        tk('plan.slotRules.sideTime', {
          side: 'Ugnsrostad broccoli',
          minutes: 45,
          max: 40
        })
      )
    })

    it('is the main’s when the main is slower, with the warning as before', () => {
      renderDay(60, 45, [
        {
          rule: 'weekdayTime',
          maxMinutes: 40
        }
      ])
      expect(textsOf(DATE)).toContain(minutesText(60))
      expect(
        screen.getByRole('button', {
          name: tk('planWeeks.day.brokenRules', {
            count: 1
          })
        })
      ).toBeTruthy()
    })
  })

  // Which kinds of day have a side to change is the day-kind table's (#315).
  it('offers no side change for a recipe without sides', () => {
    renderPlan({
      onSetSides: vi.fn(),
      onPickRecipe: vi.fn()
    })
    openMenu('2026-12-24')
    expect(
      screen.getByRole('menuitem', {
        name: tk('planWeeks.pickRecipe')
      })
    ).toBeTruthy()
    expect(
      screen.queryByRole('menuitem', {
        name: tk('planWeeks.menu.changeSide')
      })
    ).toBeNull()
  })
})
