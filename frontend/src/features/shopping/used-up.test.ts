// What is used up after a shop (#395, #403), against the whole mock with days
// that pass: the cases of the backend's
// tests/integration/test_still_needed_after_shopping_flow.py.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  amounts,
  type Kitchen,
  kitchen,
  lists,
  shop
} from '@/api/contract/kitchen'
import { plusDays } from '@/api/contract/scenario'
import { mockTarget } from '@/api/contract/targets'
import type { PlanSide } from '@/api/generated/types.gen'
import { ING_BROCCOLI, ING_TORTILLA } from '@/api/mock-ids'
import { seedData } from '@/features/ingredients/mock-api'
import type { Plan } from '@/features/plan/api'
import { daysOf } from '@/features/plan/dates'
import type { Recipe } from '@/features/recipes/api'
import { DEFAULT_SETTINGS } from '@/features/settings/settings'
import { createShoppingMockHandler } from './mock-api'

/** A Sunday. */
const START = '2026-12-20'

/** Sets the clock to `days` after the start. */
function daysPass(days: number) {
  vi.setSystemTime(new Date(2026, 11, 20 + days, 12))
}

beforeEach(() => daysPass(0))
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

/** Lök is perishable, Fisk freezable and Pasta neither. */
async function stocked(): Promise<Kitchen> {
  const k = await kitchen(await mockTarget.household())
  await k.ingredient('Lök', {
    fresh: true
  })
  await k.ingredient('Fisk', {
    freezerMode: 'wholePack'
  })
  await k.ingredient('Pasta')
  for (const [name, amount] of [
    [
      'Lök',
      400
    ],
    [
      'Lök',
      200
    ],
    [
      'Fisk',
      800
    ],
    [
      'Fisk',
      600
    ],
    [
      'Pasta',
      600
    ],
    [
      'Pasta',
      400
    ]
  ] as const) {
    await k.recipe(`${name} ${amount}`, {
      [name]: amount
    })
  }
  return k
}

/** Places a dinner `offset` days after the start, or takes it away. */
async function setDinner(
  k: Kitchen,
  planId: string | null,
  offset: number,
  recipe: string | null
) {
  const path = `/api/v1/plans/${planId ? `${planId}/` : ''}days/${plusDays(START, offset)}/dinner`
  const answer =
    recipe === null
      ? await k.household.send('DELETE', path)
      : await k.household.send('PUT', path, {
          recipeId: k.recipes[recipe]
        })
  expect(answer.status, JSON.stringify(answer.body)).toBe(200)
  return answer.body
}

/** Every list's rows. */
async function listed(k: Kitchen) {
  return (await lists(k.household)).map((list) => amounts(list.items))
}

async function shopFirst(k: Kitchen) {
  await shop(k.household, (await lists(k.household))[0])
}

describe('bought and eaten', () => {
  it('lists a later dinner of the plan in full', async () => {
    const k = await stocked()
    const plan = await k.plan([
      'Pasta 600',
      null,
      null
    ])
    await shopFirst(k)
    daysPass(1)
    await setDinner(k, plan, 2, 'Pasta 400')
    expect(await listed(k)).toEqual([
      {
        Pasta: 400
      }
    ])
  })

  it('lists a later hand-added dinner outside a plan in full', async () => {
    const k = await stocked()
    await setDinner(k, null, 0, 'Pasta 600')
    // Keeps the week's list while the first dinner's day passes.
    await setDinner(k, null, 3, 'Fisk 600')
    await shopFirst(k)
    daysPass(1)
    await setDinner(k, null, 2, 'Pasta 400')
    expect(await listed(k)).toEqual([
      {
        Pasta: 400
      }
    ])
  })

  it('lists a new plan merged into the active one in full', async () => {
    const k = await stocked()
    const plan = await k.plan([
      null,
      'Pasta 600',
      null,
      null,
      null,
      null,
      null
    ])
    await shopFirst(k)
    daysPass(6)
    const merged = await k.plan(
      [
        'Pasta 400',
        'Fisk 600',
        'Fisk 600'
      ],
      plusDays(START, 7)
    )
    expect(merged).toBe(plan)
    const [big] = await listed(k)
    expect(big).toEqual({
      Pasta: 400,
      Fisk: 1200
    })
  })

  it('counts a passed day once, and keeps what was bought for a coming one off the list', async () => {
    const k = await stocked()
    const plan = await k.plan([
      'Pasta 600',
      'Pasta 400',
      null,
      'Pasta 600',
      null
    ])
    await shopFirst(k)
    for (const day of [
      1,
      2,
      2,
      3
    ]) {
      daysPass(day)
      expect(await listed(k)).toEqual([
        {}
      ])
    }
    await setDinner(k, plan, 4, 'Pasta 400')
    expect(await listed(k)).toEqual([
      {
        Pasta: 400
      }
    ])
  })

  it('does the same with what was found at home, also with a later list still to shop', async () => {
    const k = await stocked()
    const plan = await k.plan([
      'Pasta 600',
      null,
      null,
      null,
      null,
      null,
      null,
      null,
      null
    ])
    const [big] = await lists(k.household)
    await k.household.send(
      'PUT',
      `/api/v1/shopping-lists/${big.id}/items/${big.items[0].id}/status`,
      {
        status: 'haveAtHome'
      }
    )
    await k.household.send('POST', '/api/v1/shopping-lists/confirm-inventory')
    daysPass(1)
    await setDinner(k, plan, 1, 'Pasta 400')
    expect(await listed(k)).toEqual([
      {
        Pasta: 400
      },
      {}
    ])
  })

  it('takes a dinner nobody shopped for off the list once its day has passed', async () => {
    const k = await stocked()
    await k.plan([
      'Pasta 600',
      'Pasta 400'
    ])
    daysPass(1)
    expect(await listed(k)).toEqual([
      {
        Pasta: 400
      }
    ])
  })

  it('does not carry eaten fresh goods to a later list', async () => {
    const k = await stocked()
    await k.plan([
      'Lök 400',
      null,
      null,
      null,
      null,
      null,
      null,
      null,
      'Lök 200'
    ])
    await shopFirst(k)
    daysPass(1)
    const [, week2] = await lists(k.household)
    expect(week2.items).toMatchObject([
      {
        name: 'Lök',
        amount: 200,
        previouslyBought: false
      }
    ])
  })

  it('uses up the goods carried from an earlier shop with the dinner they went to', async () => {
    const k = await stocked()
    const plan = await k.plan([
      null,
      'Lök 200',
      null,
      null,
      null,
      null,
      null,
      'Lök 200',
      null,
      null
    ])
    await shopFirst(k)
    await setDinner(k, plan, 1, null)
    expect((await lists(k.household))[1].items).toMatchObject([
      {
        amount: 200,
        previouslyBought: true
      }
    ])
    daysPass(8)
    await setDinner(k, plan, 9, 'Lök 200')
    expect((await lists(k.household))[1].items).toMatchObject([
      {
        amount: 200,
        previouslyBought: false
      }
    ])
  })

  it('warns only of what is left when the plan is cleared', async () => {
    const k = await stocked()
    await k.plan([
      'Pasta 600',
      'Pasta 400',
      'Fisk 800'
    ])
    await shopFirst(k)
    await k.pack('Fisk', 800)
    daysPass(1)
    const cleared = await k.household.send(
      'POST',
      '/api/v1/plans/current/clear'
    )
    expect(amounts(cleared.body.unusedBought.items)).toEqual({
      Pasta: 400
    })
  })
})

describe('bought and frozen', () => {
  it('lists a later hand-added dinner outside a plan in full', async () => {
    const k = await stocked()
    await setDinner(k, null, 1, 'Fisk 800')
    await shopFirst(k)
    await k.pack('Fisk', 800)
    await setDinner(k, null, 2, 'Fisk 600')
    expect(await listed(k)).toEqual([
      {
        Fisk: 600
      }
    ])
  })

  it('keeps the dry goods of a dropped dinner at home', async () => {
    const k = await stocked()
    const plan = await k.plan([
      null,
      'Pasta 600',
      null
    ])
    await shopFirst(k)
    const dropped = await setDinner(k, plan, 1, null)
    expect(amounts(dropped.unusedBought.items)).toEqual({
      Pasta: 600
    })
    await setDinner(k, plan, 2, 'Pasta 400')
    expect(await listed(k)).toEqual([
      {}
    ])
  })

  it('counts a pack from before the shop as nothing bought', async () => {
    const k = await stocked()
    // 800 g is a third more than the 600 g dinner needs.
    const settings = (await k.household.send('GET', '/api/v1/settings')).body
    await k.household.send('PUT', '/api/v1/settings', {
      ...settings,
      packTolerancePercent: 50
    })
    await k.pack('Fisk', 800)
    const plan = await k.plan([
      null,
      'Fisk 800',
      'Fisk 600',
      null
    ])
    expect(await listed(k)).toEqual([
      {
        Fisk: 600
      }
    ])
    await shopFirst(k)
    // The other dinner takes the pack, so the 600 g that was bought is left.
    await setDinner(k, plan, 1, null)
    await setDinner(k, plan, 3, 'Fisk 600')
    expect(await listed(k)).toEqual([
      {}
    ])
  })

  it('uses nothing up twice when a pack’s size is corrected', async () => {
    const k = await stocked()
    const plan = await k.plan([
      null,
      'Fisk 800',
      'Fisk 600',
      null
    ])
    await shopFirst(k)
    await setDinner(k, plan, 1, null)
    await setDinner(k, plan, 2, null)
    const pack = await k.pack('Fisk', 800)
    for (const size of [
      600,
      800
    ]) {
      await k.household.send('PUT', `/api/v1/freezer-packs/${pack}`, {
        ingredientId: k.ingredients.Fisk,
        size
      })
      await lists(k.household)
    }
    await k.household.send('DELETE', `/api/v1/freezer-packs/${pack}`)
    // 1400 g was bought and 800 g of it frozen: 600 g is still at home.
    await setDinner(k, plan, 2, 'Fisk 800')
    expect(await listed(k)).toEqual([
      {
        Fisk: 200
      }
    ])
  })
})

describe('a plain side without an amount', () => {
  const broccoli: PlanSide = {
    kind: 'ingredient',
    ingredientId: ING_BROCCOLI,
    always: true,
    amount: null,
    leftovers: false,
    needsCooking: false,
    canBeLeftovers: false
  }
  const recipe = (id: string): Recipe => ({
    unused: false,
    id,
    name: id,
    servings: 4,
    cookingMinutes: 30,
    lines: [
      {
        ingredientId: ING_TORTILLA,
        amount: 8
      }
    ],
    instructions: null,
    sourceUrl: null,
    leftoverFriendly: false,
    freezable: false,
    isSide: false,
    favourite: false,
    sides: [
      {
        kind: 'ingredient',
        ingredientId: ING_BROCCOLI,
        always: true,
        amount: null
      }
    ],
    specialTags: [],
    mainProteinIngredientId: null,
    emoji: null
  })

  /** A plan of four days, with a dinner with broccoli where a recipe is. */
  function planOf(dinners: (string | null)[]): Plan {
    const lastDay = plusDays(START, dinners.length - 1)
    return {
      id: 'plan-1',
      firstDay: START,
      lastDay,
      status: 'active',
      keepLaterDinners: null,
      keepHandAddedDinners: null,
      days: daysOf(START, lastDay).map((date, i) => {
        const recipeId = dinners[i]
        return {
          date,
          dinner: recipeId
            ? {
                recipeId,
                recipeName: recipeId,
                servings: 4,
                leftoversOf: null,
                fromFreezer: [],
                packs: [],
                sides: [
                  broccoli
                ],
                extra: null
              }
            : null,
          noSuitableOption: null,
          brokenRules: [],
          swapDates: []
        }
      })
    }
  }

  function household(dinners: (string | null)[]) {
    let plan = planOf(dinners)
    const handle = createShoppingMockHandler({
      activePlan: async () => plan,
      recipes: () => [
        recipe('tacos'),
        recipe('wraps')
      ],
      ingredients: () => seedData().ingredients,
      settings: () => DEFAULT_SETTINGS,
      companion: null
    })
    const send = async (method: string, path = '') => {
      const response = await handle(
        new Request(`https://api.test/api/v1/shopping-lists${path}`, {
          method
        })
      )
      return response?.json()
    }
    return {
      replan: (next: (string | null)[]) => {
        plan = planOf(next)
      },
      send,
      /** The rows without an amount on the big list. */
      plain: async () =>
        (await send('GET'))[0].items.filter(
          (item: { amount: number | null }) => item.amount === null
        ),
      async shop() {
        const [big] = await send('GET')
        const inBasket = big.items.map((item: { id: string }) => item.id)
        await handle(
          new Request(
            `https://api.test/api/v1/shopping-lists/${big.id}/finish`,
            {
              method: 'POST',
              body: JSON.stringify({
                inBasket,
                forEveryone: true
              })
            }
          )
        )
      }
    }
  }

  it('is listed again for a dinner added after the shop, but not for a swapped one', async () => {
    const home = household([
      null,
      'tacos',
      null,
      'tacos'
    ])
    expect(await home.plain()).toHaveLength(1)
    await home.shop()
    expect(await home.plain()).toHaveLength(0)
    home.replan([
      null,
      'wraps',
      null,
      'tacos'
    ])
    expect(await home.plain()).toHaveLength(0)
    home.replan([
      null,
      'wraps',
      'tacos',
      'tacos'
    ])
    expect(await home.plain()).toHaveLength(1)
  })

  it('is used up when its dinner’s day has passed', async () => {
    const home = household([
      'tacos',
      null,
      'tacos',
      null
    ])
    await home.shop()
    daysPass(1)
    expect(await home.plain()).toHaveLength(0)
    home.replan([
      'tacos',
      null,
      'tacos',
      'tacos'
    ])
    expect(await home.plain()).toHaveLength(1)
  })
})
