import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { PlanSide } from '@/api/generated/types.gen'
import { ING_BROCCOLI, ING_GRADDE, ING_TORTILLA } from '@/api/mock-ids'
import { seedData } from '@/features/ingredients/mock-api'
import type { Plan } from '@/features/plan/api'
import { daysOf } from '@/features/plan/dates'
import type { PreferredSide, Recipe } from '@/features/recipes/api'
import { planSide } from '@/features/recipes/sides'
import { DEFAULT_SETTINGS } from '@/features/settings/settings'
import {
  buildShoppingLists,
  createShoppingMockHandler,
  lastWeekdayOnOrBefore,
  MOCK_ANNA,
  nextWeekdayAfter
} from './mock-api'

const { ingredients } = seedData()

// The plan below has fixed days, so today is its first day whenever the tests
// run: the lists depend on which shopping days are left.
beforeEach(() => {
  vi.setSystemTime(new Date(2026, 11, 20, 12))
})

afterEach(() => {
  vi.useRealTimers()
})

function recipe(id: string, lines: Recipe['lines']): Recipe {
  return {
    unused: false,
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
    favourite: false,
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

/** The recipes, with `sides` on one of them. */
const withRecipeSides = (id: string, sides: PreferredSide[]) =>
  recipes.map((r) =>
    r.id === id
      ? {
          ...r,
          sides
        }
      : r
  )

/** Sun 20 Dec – Fri 1 Jan, tacos and soup taking turns at 4 servings. */
function plan(firstDay = '2026-12-20', lastDay = '2027-01-01'): Plan {
  return {
    id: 'plan-1',
    firstDay,
    lastDay,
    status: 'active',
    keepLaterDinners: null,
    keepHandAddedDinners: null,
    days: daysOf(firstDay, lastDay).map((date, i) => ({
      date,
      dinner: {
        recipeId: i % 2 === 0 ? 'tacos' : 'soup',
        recipeName: 'Recept',
        servings: i === 0 ? 8 : 4,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        sides: [],
        extra: null
      },
      noSuitableOption: null,
      brokenRules: [],
      swapDates: []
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

  it('takes a dinner’s packs off what it needs, and no other dinner’s (#277)', () => {
    const start = plan('2026-12-21', '2026-12-22')
    const [day, ...rest] = start.days
    const listed = (amount: number) =>
      amounts(
        buildShoppingLists({
          plan: {
            ...start,
            days: [
              {
                ...day,
                dinner: day.dinner && {
                  ...day.dinner,
                  servings: 4,
                  packs: [
                    {
                      packId: 'pack',
                      ingredientId: ING_BROCCOLI,
                      size: amount,
                      amount,
                      deducted: true
                    }
                  ]
                }
              },
              ...rest
            ]
          },
          recipes,
          ingredients,
          settings: DEFAULT_SETTINGS,
          today: '2026-12-16'
        })[0]
      )[ING_BROCCOLI]

    // Tacos need 200 g and the soup 400 g.
    expect(listed(150)).toBe(450)
    expect(listed(900)).toBe(400)
  })

  it('adds a side recipe’s ingredients for its dinner, and an old ingredient side as a row without an amount (#73, #289)', () => {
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
    first.dinner.sides = [
      {
        kind: 'recipe',
        recipeId: 'salad',
        always: true,
        servings: 8,
        leftovers: false,
        needsCooking: true,
        canBeLeftovers: false
      }
    ]
    second.dinner.sides = [
      {
        kind: 'ingredient',
        ingredientId: ING_TORTILLA,
        always: true,
        amount: null,
        leftovers: false,
        needsCooking: false,
        canBeLeftovers: false
      }
    ]
    const [big] = buildShoppingLists({
      plan: withSides,
      recipes: [
        ...withRecipeSides('tacos', [
          {
            kind: 'recipe',
            recipeId: 'salad',
            always: true,
            servings: null
          }
        ]).slice(0, 1),
        ...withRecipeSides('soup', [
          {
            kind: 'ingredient',
            ingredientId: ING_TORTILLA,
            always: true,
            amount: null
          }
        ]).slice(1),
        salad
      ],
      ingredients,
      settings: DEFAULT_SETTINGS,
      today: '2026-12-16'
    })
    // Tacos for 8 with salad for 8, then soup for 4.
    const counted = {
      ...big,
      items: big.items.filter((item) => item.amount !== null)
    }
    expect(amounts(counted)).toEqual({
      [ING_BROCCOLI]: 400 + 400,
      [ING_GRADDE]: 200 + 300,
      [ING_TORTILLA]: 16
    })
    // The ingredient side is its own row with no amount (#289).
    expect(
      big.items.filter(
        (item) => item.ingredientId === ING_TORTILLA && item.amount === null
      )
    ).toHaveLength(1)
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

  it('turns down what the contract does (#286)', async () => {
    const handle = createShoppingMockHandler({
      activePlan: async () => plan(),
      recipes: () => recipes,
      ingredients: () => ingredients,
      settings: () => DEFAULT_SETTINGS
    })
    const [big, week] = await answer(
      handle,
      new Request('https://api.test/api/v1/shopping-lists')
    )
    // A dry good, so the weekly list has no row to merge it into.
    const item = big.items.find(
      (candidate: { ingredientId: string }) =>
        !week.items.some(
          (other: { ingredientId: string }) =>
            other.ingredientId === candidate.ingredientId
        )
    )
    const put = (path: string, method: string, body: unknown) =>
      handle(
        new Request(
          `https://api.test/api/v1/shopping-lists/${big.id}/items/${item.id}/${path}`,
          {
            method,
            body: JSON.stringify(body)
          }
        )
      )
    const tooLarge = await put('at-home', 'PUT', {
      amount: item.amount + 1
    })
    expect(tooLarge?.status).toBe(422)
    expect(await tooLarge?.json()).toMatchObject({
      code: 'atHomeTooLarge'
    })
    const sameList = await put('move', 'POST', {
      toListId: big.id
    })
    expect(sameList?.status).toBe(422)
    expect(await sameList?.json()).toMatchObject({
      code: 'moveToSameList'
    })
    expect(
      (
        await put('move', 'POST', {
          toListId: 'nope'
        })
      )?.status
    ).toBe(404)
    // An unknown source list is 404 too.
    const unknown = await handle(
      new Request(
        `https://api.test/api/v1/shopping-lists/nope/items/${item.id}/status`,
        {
          method: 'PUT',
          body: JSON.stringify({
            status: 'toBuy'
          })
        }
      )
    )
    expect(unknown?.status).toBe(404)
    // A moved row keeps its id when it isn't merged.
    const moved = await answer(
      handle,
      new Request(
        `https://api.test/api/v1/shopping-lists/${big.id}/items/${item.id}/move`,
        {
          method: 'POST',
          body: JSON.stringify({
            toListId: week.id
          })
        }
      )
    )
    expect(moved.items.map((moved: { id: string }) => moved.id)).toContain(
      item.id
    )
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
    const notExtra = await remove(big.items[0].id)
    expect(notExtra?.status).toBe(409)
    expect(await notExtra?.json()).toMatchObject({
      code: 'notExtraItem'
    })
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

describe('shopping together in the mock (#168)', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  const me = {
    memberId: 'me',
    name: 'Gabrielle'
  }

  it('Anna joins after the first tick, and the basket waits for her', async () => {
    vi.useFakeTimers()
    const handle = createShoppingMockHandler({
      activePlan: async () => plan(),
      recipes: () => recipes,
      ingredients: () => ingredients,
      settings: () => DEFAULT_SETTINGS,
      caller: () => me,
      companion: {
        shopper: MOCK_ANNA,
        delayMs: 1_000
      }
    })
    const read = async () =>
      (
        await answer(
          handle,
          new Request('https://api.test/api/v1/shopping-lists')
        )
      )[0]
    const big = await read()
    const [mine, annas] = big.items
    const base = `https://api.test/api/v1/shopping-lists/${big.id}`
    await answer(
      handle,
      new Request(`${base}/items/${mine.id}/status`, {
        method: 'PUT',
        body: JSON.stringify({
          status: 'inBasket'
        })
      })
    )
    expect((await read()).stillShopping).toEqual([
      me
    ])

    await vi.advanceTimersByTimeAsync(1_000)
    const joined = await read()
    expect(joined.stillShopping).toEqual([
      me,
      MOCK_ANNA
    ])
    expect(joined.items[1]).toMatchObject({
      id: annas.id,
      status: 'inBasket'
    })

    const finish = (forEveryone: boolean) =>
      answer(
        handle,
        new Request(`${base}/finish`, {
          method: 'POST',
          body: JSON.stringify({
            inBasket: [
              mine.id,
              'no-longer-there'
            ],
            forEveryone
          })
        })
      )
    const waiting = await finish(false)
    expect(waiting.stillShopping).toEqual([
      MOCK_ANNA
    ])
    expect(
      waiting.items.filter(
        (item: { status: string }) => item.status === 'inBasket'
      )
    ).toHaveLength(2)

    const done = await finish(true)
    expect(done.finished).toBe(false)
    expect(done.stillShopping).toEqual([])
    expect(
      done.items.some((item: { id: string }) =>
        [
          mine.id,
          annas.id
        ].includes(item.id)
      )
    ).toBe(false)
  })

  it('a lone shopper finishes the basket, and Anna no longer joins', async () => {
    vi.useFakeTimers()
    const handle = createShoppingMockHandler({
      activePlan: async () => plan(),
      recipes: () => recipes,
      ingredients: () => ingredients,
      settings: () => DEFAULT_SETTINGS,
      caller: () => me,
      companion: {
        shopper: MOCK_ANNA,
        delayMs: 1_000
      }
    })
    const [big] = await answer(
      handle,
      new Request('https://api.test/api/v1/shopping-lists')
    )
    const base = `https://api.test/api/v1/shopping-lists/${big.id}`
    const result = await answer(
      handle,
      new Request(`${base}/finish`, {
        method: 'POST',
        body: JSON.stringify({
          inBasket: [
            big.items[0].id
          ],
          forEveryone: false
        })
      })
    )
    expect(result.stillShopping).toEqual([])
    expect(result.items).toHaveLength(big.items.length - 1)
    await vi.advanceTimersByTimeAsync(1_000)
    const [after] = await answer(
      handle,
      new Request('https://api.test/api/v1/shopping-lists')
    )
    expect(after.stillShopping).toEqual([])
  })
})

describe('items without an amount and lists without a plan (#289)', () => {
  const plainBroccoli = {
    kind: 'ingredient' as const,
    ingredientId: ING_BROCCOLI,
    always: true,
    amount: null,
    leftovers: false,
    needsCooking: false,
    canBeLeftovers: false
  }
  const dinner = (recipeId: string, sides: PlanSide[] = []) => ({
    recipeId,
    recipeName: 'Recept',
    servings: 4,
    leftoversOf: null,
    fromFreezer: [],
    packs: [],
    sides,
    extra: null
  })
  const handDay = (date: string, recipeId: string) => ({
    date,
    dinner: dinner(recipeId),
    noSuitableOption: null,
    brokenRules: [],
    swapDates: []
  })

  it('adds a plain ingredient side as one row without an amount, never summed', () => {
    const withSide = plan()
    withSide.days = withSide.days.map((day, i) =>
      i < 2 && day.dinner
        ? {
            ...day,
            dinner: {
              ...day.dinner,
              sides: [
                plainBroccoli
              ]
            }
          }
        : day
    )
    const [big] = buildShoppingLists({
      plan: withSide,
      recipes: [
        ...withRecipeSides('tacos', [
          plainBroccoli
        ]).slice(0, 1),
        ...withRecipeSides('soup', [
          plainBroccoli
        ]).slice(1)
      ],
      ingredients,
      settings: DEFAULT_SETTINGS,
      today: '2026-12-16'
    })
    const broccoli = big.items.filter(
      (item) => item.ingredientId === ING_BROCCOLI
    )
    // The recipes' amount stays a sum; the side is its own row, once.
    expect(broccoli.filter((item) => item.amount !== null)).toHaveLength(1)
    const plain = broccoli.filter((item) => item.amount === null)
    expect(plain).toHaveLength(1)
    expect(plain[0]).toMatchObject({
      unit: null,
      atHomeAmount: null,
      status: 'toBuy'
    })
  })

  it('adds a side with an amount into the sum, scaled with the main (#338)', () => {
    const amountsWith = (sides: PreferredSide[]) =>
      amounts(
        buildShoppingLists({
          plan: null,
          handDays: [
            {
              ...handDay('2027-03-02', 'tacos'),
              dinner: {
                ...dinner(
                  'tacos',
                  sides.map((side) =>
                    planSide(
                      side,
                      {
                        servings: 4
                      },
                      2,
                      false
                    )
                  )
                ),
                servings: 2
              }
            }
          ],
          recipes: withRecipeSides('tacos', sides),
          ingredients,
          settings: DEFAULT_SETTINGS,
          today: '2026-12-16'
        })[0]
      )
    const without = amountsWith([])
    // 400 g for four servings is 200 g for two.
    expect(
      amountsWith([
        {
          kind: 'ingredient',
          ingredientId: ING_BROCCOLI,
          always: true,
          amount: 400
        }
      ])
    ).toEqual({
      ...without,
      [ING_BROCCOLI]: without[ING_BROCCOLI] + 200
    })
  })

  it('refuses "Har en del" on a row without an amount', async () => {
    const withSide = plan()
    withSide.days[0].dinner = {
      ...dinner('tacos', [
        plainBroccoli
      ]),
      servings: 4
    }
    const handle = createShoppingMockHandler({
      activePlan: async () => withSide,
      recipes: () =>
        withRecipeSides('tacos', [
          plainBroccoli
        ]),
      ingredients: () => ingredients,
      settings: () => DEFAULT_SETTINGS
    })
    const lists = await answer(
      handle,
      new Request('https://api.test/api/v1/shopping-lists')
    )
    const row = lists[0].items.find(
      (item: { amount: number | null }) => item.amount === null
    )
    const response = await handle(
      new Request(
        `https://api.test/api/v1/shopping-lists/${lists[0].id}/items/${row.id}/at-home`,
        {
          method: 'PUT',
          body: JSON.stringify({
            amount: 1
          })
        }
      )
    )
    expect(response?.status).toBe(422)
    expect((await response?.json())?.code).toBe('atHomeNotApplicable')
  })

  it('makes a list with no plan for hand-added dinners, dry goods too', () => {
    const lists = buildShoppingLists({
      plan: null,
      handDays: [
        handDay('2027-03-02', 'tacos'),
        handDay('2027-03-04', 'soup'),
        // Before today: doesn't count.
        handDay('2026-12-10', 'soup')
      ],
      recipes,
      ingredients,
      settings: DEFAULT_SETTINGS,
      today: '2026-12-16'
    })
    expect(lists).toHaveLength(1)
    const [only] = lists
    expect(only).toMatchObject({
      planId: null,
      kind: 'perishables'
    })
    expect(only.firstDay <= '2027-03-02' && '2027-03-04' <= only.lastDay).toBe(
      true
    )
    expect(amounts(only)).toEqual({
      [ING_TORTILLA]: 8,
      [ING_BROCCOLI]: 200 + 400,
      [ING_GRADDE]: 300
    })
  })

  it('serves the no-plan list when there is no active plan', async () => {
    const handle = createShoppingMockHandler({
      activePlan: async () => null,
      handDays: async () => [
        handDay('2027-03-02', 'tacos')
      ],
      recipes: () => recipes,
      ingredients: () => ingredients,
      settings: () => DEFAULT_SETTINGS
    })
    const lists = await answer(
      handle,
      new Request('https://api.test/api/v1/shopping-lists')
    )
    expect(lists).toHaveLength(1)
    expect(lists[0].planId).toBeNull()
  })
})
describe('the shared basket as the contract has it (#167, #311)', () => {
  const anna = {
    memberId: 'anna',
    name: 'Anna'
  }
  const me = {
    memberId: 'me',
    name: 'Gabrielle'
  }

  /** A shop with two members who each call the mock as themselves. */
  async function shop() {
    let caller = me
    const handle = createShoppingMockHandler({
      activePlan: async () => plan(),
      recipes: () => recipes,
      ingredients: () => ingredients,
      settings: () => DEFAULT_SETTINGS,
      caller: () => caller,
      companion: null
    })
    const [big] = await answer(
      handle,
      new Request('https://api.test/api/v1/shopping-lists')
    )
    const base = `https://api.test/api/v1/shopping-lists/${big.id}`
    return {
      big,
      as: (member: typeof me) => {
        caller = member
      },
      read: async () =>
        (
          await answer(
            handle,
            new Request('https://api.test/api/v1/shopping-lists')
          )
        )[0],
      status: (itemId: string, status: string) =>
        handle(
          new Request(`${base}/items/${itemId}/status`, {
            method: 'PUT',
            body: JSON.stringify({
              status
            })
          })
        ),
      finish: (body?: unknown) =>
        handle(
          new Request(`${base}/finish`, {
            method: 'POST',
            ...(body === undefined
              ? {}
              : {
                  body: typeof body === 'string' ? body : JSON.stringify(body)
                })
          })
        )
    }
  }

  it('only inBasket and nextTime make the caller a shopper; inventory work never does', async () => {
    const { big, status, read, as } = await shop()
    const [first, second, third] = big.items
    await status(first.id, 'haveAtHome')
    await status(first.id, 'toBuy')
    expect((await read()).stillShopping).toEqual([])

    await status(second.id, 'nextTime')
    expect((await read()).stillShopping).toEqual([
      me
    ])
    // Inventory work neither ends nor restarts a shopper.
    await status(second.id, 'haveAtHome')
    expect((await read()).stillShopping).toEqual([
      me
    ])
    as(anna)
    await status(third.id, 'toBuy')
    expect((await read()).stillShopping).toEqual([
      me
    ])
  })

  it('a finish with no body settles for everyone', async () => {
    const { big, status, read, finish, as } = await shop()
    await status(big.items[0].id, 'inBasket')
    as(anna)
    await status(big.items[1].id, 'inBasket')
    expect((await read()).stillShopping).toEqual([
      me,
      anna
    ])
    const settled = await (await finish())?.json()
    expect(settled.stillShopping).toEqual([])
    expect(settled.items).toHaveLength(big.items.length - 2)
  })

  it('a finish with a body leaves the basket while others are shopping, and a replay changes nothing', async () => {
    const { big, status, read, finish, as } = await shop()
    await status(big.items[0].id, 'inBasket')
    as(anna)
    await status(big.items[1].id, 'inBasket')
    as(me)
    const body = {
      inBasket: [
        big.items[0].id
      ],
      forEveryone: false
    }
    const waiting = await (await finish(body))?.json()
    expect(waiting.stillShopping).toEqual([
      anna
    ])
    expect(waiting.items).toHaveLength(big.items.length)
    await finish(body)
    expect(await read()).toEqual(waiting)

    as(anna)
    const last = await (
      await finish({
        inBasket: [],
        forEveryone: false
      })
    )?.json()
    expect(last.stillShopping).toEqual([])
    expect(last.items).toHaveLength(big.items.length - 2)
    // Sent again late, it buys nothing more.
    const again = await (await finish(body))?.json()
    expect(again).toEqual(last)
  })

  it('forEveryone settles the basket while others are still shopping', async () => {
    const { big, status, finish, as } = await shop()
    as(anna)
    await status(big.items[1].id, 'inBasket')
    as(me)
    const settled = await (
      await finish({
        inBasket: [
          big.items[0].id
        ],
        forEveryone: true
      })
    )?.json()
    expect(settled.stillShopping).toEqual([])
    expect(settled.items).toHaveLength(big.items.length - 2)
  })

  it('turns down a body that is not a finish body with 422', async () => {
    const { finish } = await shop()
    expect((await finish('not json'))?.status).toBe(422)
    expect(
      (
        await finish({
          inBasket: 'a'
        })
      )?.status
    ).toBe(422)
    expect(
      (
        await finish({
          forEveryone: 'yes'
        })
      )?.status
    ).toBe(422)
  })

  it('has a shopper whose name is not known as an empty name', async () => {
    const handle = createShoppingMockHandler({
      activePlan: async () => plan(),
      recipes: () => recipes,
      ingredients: () => ingredients,
      settings: () => DEFAULT_SETTINGS,
      caller: () => ({
        memberId: 'nameless',
        name: ''
      }),
      companion: null
    })
    const [big] = await answer(
      handle,
      new Request('https://api.test/api/v1/shopping-lists')
    )
    await handle(
      new Request(
        `https://api.test/api/v1/shopping-lists/${big.id}/items/${big.items[0].id}/status`,
        {
          method: 'PUT',
          body: JSON.stringify({
            status: 'inBasket'
          })
        }
      )
    )
    const [after] = await answer(
      handle,
      new Request('https://api.test/api/v1/shopping-lists')
    )
    expect(after.stillShopping).toEqual([
      {
        memberId: 'nameless',
        name: ''
      }
    ])
  })
})
