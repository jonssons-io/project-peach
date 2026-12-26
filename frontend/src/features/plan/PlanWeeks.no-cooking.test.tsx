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
  REC_FLASKFILE,
  REC_KOTTFARSSAS,
  REC_ROSTAD_BROCCOLI
} from '@/api/mock-ids'
import type { PreferredSide, Recipe } from '@/features/recipes/api'
import { seedRecipes } from '@/features/recipes/mock-api'
import { planSide, sideRef } from '@/features/recipes/sides'
import { tk } from '@/test/tk'
import type { Plan, PlanDay } from './api'
import { formatWeekdayAndDay } from './dates'
import type { PlanEvent } from './events-api'
import { PlanWeeks } from './PlanWeeks'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ children }: { children: ReactNode }) => <span>{children}</span>
}))

afterEach(cleanup)

const FIRST = '2026-12-14'
const SECOND = '2026-12-15'
const SALLAD = 'sallad'
const MOS = 'mos'

const seeds = seedRecipes()
const sideRecipe = (id: string, name: string, cookingMinutes: number) =>
  ({
    ...(seeds.find((r) => r.id === REC_ROSTAD_BROCCOLI) as Recipe),
    id,
    name,
    cookingMinutes,
    leftoverFriendly: false
  }) satisfies Recipe
const mos: PreferredSide = {
  kind: 'recipe',
  recipeId: MOS,
  always: true,
  servings: 4
}
const sallad: PreferredSide = {
  kind: 'recipe',
  recipeId: SALLAD,
  always: false,
  servings: 4
}
const recipes: Recipe[] = [
  ...seeds.map((r) =>
    r.id === REC_KOTTFARSSAS
      ? {
          ...r,
          sides: [
            mos,
            sallad
          ]
        }
      : r
  ),
  sideRecipe(MOS, 'Mos', 30),
  sideRecipe(SALLAD, 'Sallad', 0)
]
const servings = {
  servings: 4
}
const dinner = (
  recipeId: string,
  sides: PreferredSide[],
  leftoversOf: string | null = null
): PlanDay['dinner'] => ({
  recipeId,
  recipeName: 'Recept',
  servings: 4,
  leftoversOf,
  fromFreezer: [],
  packs: [],
  side: null,
  sides: sides.map((side) => planSide(side, servings, 4)),
  extra: null
})
const noCooking: PlanEvent = {
  id: 'e1',
  kind: 'noCooking',
  date: SECOND,
  note: null
}

function renderPlan(second: Partial<PlanDay>, handlers = {}) {
  const plan: Plan = {
    id: 'plan-1',
    firstDay: FIRST,
    lastDay: SECOND,
    status: 'draft',
    keepLaterDinners: true,
    keepHandAddedDinners: true,
    days: [
      {
        date: FIRST,
        dinner: dinner(REC_KOTTFARSSAS, [
          mos
        ]),
        noSuitableOption: null,
        brokenRules: []
      },
      {
        date: SECOND,
        dinner: null,
        noSuitableOption: null,
        brokenRules: [],
        ...second
      }
    ]
  }
  render(
    <PlanWeeks
      plan={plan}
      recipes={recipes}
      today={FIRST}
      events={[
        noCooking
      ]}
      {...handlers}
    />
  )
}

const flagged: Partial<PlanDay> = {
  dinner: dinner(
    REC_KOTTFARSSAS,
    [
      mos
    ],
    FIRST
  ),
  brokenRules: [
    {
      rule: 'noCooking',
      mainCookingMinutes: null,
      sides: [
        {
          recipeId: MOS,
          cookingMinutes: 30
        }
      ]
    }
  ]
}

const button = (key: Parameters<typeof tk>[0]) =>
  screen.getByRole('button', {
    name: tk(key, {
      side: 'Mos'
    })
  })

describe('a day without cooking (#342)', () => {
  it('names the side that needs cooking, and switches it to leftovers', () => {
    const onSetSides = vi.fn()
    renderPlan(flagged, {
      onSetSides
    })
    expect(
      screen.getByText(
        tk('plan.slotRules.sideNeedsCooking', {
          side: 'Mos',
          minutes: 30
        })
      )
    ).toBeTruthy()
    fireEvent.click(button('planWeeks.needsCooking.eatLeftoversLabel'))
    expect(onSetSides).toHaveBeenLastCalledWith(SECOND, [
      {
        ...sideRef(mos),
        leftovers: true
      }
    ])
    fireEvent.click(button('planWeeks.needsCooking.removeLabel'))
    expect(onSetSides).toHaveBeenLastCalledWith(SECOND, [])
  })

  it('swaps the side for one that needs no cooking', () => {
    const onSetSides = vi.fn()
    renderPlan(flagged, {
      onSetSides
    })
    fireEvent.keyDown(button('planWeeks.needsCooking.swapLabel'), {
      key: 'Enter'
    })
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: 'Sallad'
      })
    )
    expect(onSetSides).toHaveBeenLastCalledWith(SECOND, [
      sideRef(sallad)
    ])
  })

  it('prepares, not cooks, sides that need no cooking', () => {
    renderPlan({
      dinner: dinner(
        REC_KOTTFARSSAS,
        [
          sallad
        ],
        FIRST
      )
    })
    expect(screen.getByText(tk('planWeeks.day.partPrepare'))).toBeTruthy()
    expect(screen.queryByText(tk('planWeeks.day.partMake'))).toBeNull()
  })

  it('says why it is empty', () => {
    renderPlan({
      noSuitableOption: {
        reasons: [
          {
            rule: 'noCooking',
            mainCookingMinutes: null,
            sides: []
          }
        ]
      }
    })
    expect(screen.getByText(tk('plan.slotRules.noCooking'))).toBeTruthy()
    expect(
      screen.queryByRole('button', {
        name: tk('planWeeks.day.why')
      })
    ).toBeNull()
  })

  it('is no target for a dinner that needs cooking', () => {
    renderPlan(
      {
        dinner: dinner(REC_FLASKFILE, [])
      },
      {
        onSwap: vi.fn()
      }
    )
    fireEvent.keyDown(
      screen.getByRole('button', {
        name: tk('planWeeks.menu.label', {
          day: formatWeekdayAndDay(FIRST)
        })
      }),
      {
        key: 'Enter'
      }
    )
    expect(
      within(screen.getByRole('menu'))
        .getByRole('menuitem', {
          name: tk('planWeeks.menu.moveTo')
        })
        .getAttribute('aria-disabled')
    ).toBe('true')
  })
})
