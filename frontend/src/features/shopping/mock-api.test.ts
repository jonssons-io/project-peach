import { describe, expect, it } from 'vitest'
import { ING_BROCCOLI, ING_GRADDE, ING_TORTILLA } from '@/api/mock-ids'
import { seedData } from '@/features/ingredients/mock-api'
import type { Plan } from '@/features/plan/api'
import { daysOf } from '@/features/plan/dates'
import type { Recipe } from '@/features/recipes/api'
import { DEFAULT_SETTINGS } from '@/features/settings/settings'
import {
  buildShoppingLists,
  createShoppingMockHandler,
  lastWeekdayOnOrBefore,
  nextWeekdayAfter
} from './mock-api'

const { ingredients } = seedData()

function recipe(id: string, lines: Recipe['lines']): Recipe {
  return {
    id,
    name: id,
    servings: 4,
    cookingMinutes: 30,
    lines,
    instructions: null,
    sourceUrl: null,
    leftoverFriendly: false,
    freezable: false,
    isSide: false,
    sides: [],
    specialTags: [],
    mainProteinIngredientId: null,
    emoji: null
  }
}

// Broccoli and cream are fresh, tortillas are dry.
const recipes = [
  recipe('tacos', [
    {
      ingredientId: ING_TORTILLA,
      amount: 8
    },
    {
      ingredientId: ING_BROCCOLI,
      amount: 200
    }
  ]),
  recipe('soup', [
    {
      ingredientId: ING_GRADDE,
      amount: 300
    },
    {
      ingredientId: ING_BROCCOLI,
      amount: 400
    }
  ])
]

/** Sun 20 Dec – Fri 1 Jan, tacos and soup taking turns at 4 servings. */
function plan(firstDay = '2026-12-20', lastDay = '2027-01-01'): Plan {
  return {
    id: 'plan-1',
    firstDay,
    lastDay,
    status: 'active',
    days: daysOf(firstDay, lastDay).map((date, i) => ({
      date,
      dinner: {
        recipeId: i % 2 === 0 ? 'tacos' : 'soup',
        servings: i === 0 ? 8 : 4,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        side: null,
        extra: null
      },
      noSuitableOption: null,
      brokenRules: []
    }))
  }
}

function build(today = '2026-12-16', settings = DEFAULT_SETTINGS) {
  return buildShoppingLists({
    plan: plan(),
    recipes,
    ingredients,
    settings,
    today
  })
}

function amounts(list: ReturnType<typeof build>[number]) {
  return Object.fromEntries(
    list.items.map((item) => [
      item.ingredientId,
      item.amount
    ])
  )
}

describe('weekday helpers', () => {
  it('finds the shopping days around a date', () => {
    expect(lastWeekdayOnOrBefore('2026-12-20', 'saturday')).toBe('2026-12-19')
    expect(lastWeekdayOnOrBefore('2026-12-19', 'saturday')).toBe('2026-12-19')
    expect(nextWeekdayAfter('2026-12-19', 'saturday')).toBe('2026-12-26')
    expect(nextWeekdayAfter('2026-12-19', 'monday')).toBe('2026-12-21')
  })
})

describe('buildShoppingLists', () => {
  it('puts the big shop on the last big shopping day before the plan', () => {
    const lists = build()
    expect(
      lists.map((list) => [
        list.kind,
        list.shoppingDay,
        list.firstDay,
        list.lastDay
      ])
    ).toEqual([
      [
        'big',
        '2026-12-19',
        '2026-12-20',
        '2027-01-01'
      ],
      [
        'perishables',
        '2026-12-26',
        '2026-12-26',
        '2027-01-01'
      ]
    ])
  })

  it('starts a perishables list for every weekly shopping day in the plan', () => {
    const lists = buildShoppingLists({
      plan: plan('2026-12-20', '2027-01-02'),
      recipes,
      ingredients,
      settings: DEFAULT_SETTINGS,
      today: '2026-12-16'
    })
    expect(lists.map((list) => list.shoppingDay)).toEqual([
      '2026-12-19',
      '2026-12-26',
      '2027-01-02'
    ])
  })

  it('moves the big shop to today when that day has passed', () => {
    expect(build('2026-12-20')[0].shoppingDay).toBe('2026-12-20')
  })

  it('adds up week one’s fresh goods and the whole plan’s dry goods', () => {
    const [big, week2] = build()
    // Week one is 20–25 Dec: tacos on 20 (8 servings), 22, 24; soup on 21, 23, 25.
    expect(amounts(big)).toEqual({
      [ING_BROCCOLI]: 400 + 200 + 200 + 3 * 400,
      [ING_GRADDE]: 3 * 300,
      // Tacos on 7 of 13 days, the first at double servings.
      [ING_TORTILLA]: 16 + 6 * 8
    })
    // Week two is 26 Dec – 1 Jan: tacos on 26, 28, 30, 1; soup on 27, 29, 31.
    expect(amounts(week2)).toEqual({
      [ING_BROCCOLI]: 4 * 200 + 3 * 400,
      [ING_GRADDE]: 3 * 300
    })
    expect(big.items.every((item) => item.status === 'toBuy')).toBe(true)
  })

  it('adds a side recipe’s ingredients for its dinner, not an ingredient side’s (#73)', () => {
    const salad = {
      ...recipe('salad', [
        {
          ingredientId: ING_GRADDE,
          amount: 100
        }
      ]),
      isSide: true
    }
    const withSides = plan('2026-12-20', '2026-12-21')
    const [first, second] = withSides.days
    if (!first.dinner || !second.dinner) throw new Error('no dinner')
    first.dinner.side = {
      kind: 'recipe',
      recipeId: 'salad'
    }
    second.dinner.side = {
      kind: 'ingredient',
      ingredientId: ING_TORTILLA
    }
    const [big] = buildShoppingLists({
      plan: withSides,
      recipes: [
        ...recipes,
        salad
      ],
      ingredients,
      settings: DEFAULT_SETTINGS,
      today: '2026-12-16'
    })
    // Tacos for 8 with salad for 8, then soup for 4.
    expect(amounts(big)).toEqual({
      [ING_BROCCOLI]: 400 + 400,
      [ING_GRADDE]: 200 + 300,
      [ING_TORTILLA]: 16
    })
  })
})

/** The mock's JSON answer; fails the test when it doesn't answer. */
async function answer(
  handle: ReturnType<typeof createShoppingMockHandler>,
  request: Request
) {
  const response = await handle(request)
  if (!response) throw new Error(`No mock for ${request.url}`)
  return response.json()
}

describe('createShoppingMockHandler', () => {
  it('serves the active plan’s lists and keeps changes', async () => {
    const handle = createShoppingMockHandler({
      activePlan: async () => plan(),
      recipes: () => recipes,
      ingredients: () => ingredients,
      settings: () => DEFAULT_SETTINGS
    })
    const lists = await answer(
      handle,
      new Request('https://api.test/api/v1/shopping-lists')
    )
    const [big] = lists
    const target = big.items[0]
    const changed = await answer(
      handle,
      new Request(
        `https://api.test/api/v1/shopping-lists/${big.id}/items/${target.id}/status`,
        {
          method: 'PUT',
          body: JSON.stringify({
            status: 'haveAtHome'
          })
        }
      )
    )
    expect(changed.status).toBe('haveAtHome')
    const again = await answer(
      handle,
      new Request('https://api.test/api/v1/shopping-lists')
    )
    expect(again[0].items[0].status).toBe('haveAtHome')
    // Confirming the inventory removes it: it was at home.
    const [confirmed] = await answer(
      handle,
      new Request('https://api.test/api/v1/shopping-lists/confirm-inventory', {
        method: 'POST'
      })
    )
    expect(confirmed.items).toHaveLength(big.items.length - 1)
  })

  it('adds extra items, and removes them but not recipe items', async () => {
    const handle = createShoppingMockHandler({
      activePlan: async () => plan(),
      recipes: () => recipes,
      ingredients: () => ingredients,
      settings: () => DEFAULT_SETTINGS
    })
    const [big] = await answer(
      handle,
      new Request('https://api.test/api/v1/shopping-lists')
    )
    const url = `https://api.test/api/v1/shopping-lists/${big.id}/items`
    const add = () =>
      handle(
        new Request(url, {
          method: 'POST',
          body: JSON.stringify({
            id: 'x1',
            name: 'Kaffe',
            amount: 2,
            unit: 'pieces',
            storeCategoryId: null
          })
        })
      )
    const created = await add()
    expect(created?.status).toBe(201)
    expect(await created?.json()).toMatchObject({
      id: 'x1',
      ingredientId: null,
      name: 'Kaffe',
      status: 'toBuy'
    })
    // The same id again changes nothing.
    expect((await add())?.status).toBe(200)
    const remove = (itemId: string) =>
      handle(
        new Request(`${url}/${itemId}`, {
          method: 'DELETE'
        })
      )
    expect((await remove(big.items[0].id))?.status).toBe(409)
    expect((await remove('x1'))?.status).toBe(204)
    expect((await remove('x1'))?.status).toBe(404)
    const [after] = await answer(
      handle,
      new Request('https://api.test/api/v1/shopping-lists')
    )
    expect(after.items).toHaveLength(big.items.length)
  })

  it('has no lists without an active plan', async () => {
    const handle = createShoppingMockHandler({
      activePlan: async () => null,
      recipes: () => recipes,
      ingredients: () => ingredients
    })
    expect(
      await answer(
        handle,
        new Request('https://api.test/api/v1/shopping-lists')
      )
    ).toEqual([])
  })
})
