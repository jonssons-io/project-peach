import { describe, expect, it } from 'vitest'
import { kitchen, type RecipeSpec } from '@/api/contract/kitchen'
import { plusDays } from '@/api/contract/scenario'
import { type Household, mockTarget } from '@/api/contract/targets'
import type { PlanDay } from './api'

/**
 * Days without cooking (#342) beyond the contract scenarios: what a change by
 * the household does to them. A household of 3 with the side recipes Mos (30
 * minutes) and Sallad (0), and a plan of today and the two days after.
 */
async function setUp(alwaysMakeLeftovers = false) {
  const household: Household = await mockTarget.household()
  const k = await kitchen(household)
  const { today } = k
  const [first, second, third] = [
    today,
    plusDays(today, 1),
    plusDays(today, 2)
  ]
  const settings = (await household.send('GET', '/api/v1/settings')).body
  await household.send('PUT', '/api/v1/settings', {
    ...settings,
    defaultServings: 3,
    alwaysMakeLeftovers
  })
  for (const name of [
    'Fläsk',
    'Potatis',
    'Tomat'
  ]) {
    await k.ingredient(name)
  }
  const side = (name: string, ingredient: string, cookingMinutes: number) =>
    k.recipe(
      name,
      {
        [ingredient]: 100
      },
      {
        servings: 1,
        isSide: true,
        cookingMinutes
      }
    )
  await side('Mos', 'Potatis', 30)
  await side('Sallad', 'Tomat', 0)
  const send = async (
    method: string,
    path: string,
    body?: unknown,
    status = 200
  ) => {
    const answer = await household.send(method, `/api/v1${path}`, body)
    expect(answer.status, JSON.stringify(answer.body)).toBe(status)
    return answer.body
  }
  return {
    ...k,
    first,
    second,
    third,
    send,
    main: (name: string, spec: RecipeSpec = {}) =>
      k.recipe(
        name,
        {
          Fläsk: 600
        },
        {
          servings: 3,
          leftoverFriendly: true,
          ...spec
        }
      ),
    withSide: (name: string, always = true) => ({
      kind: 'recipe',
      recipeId: k.recipes[name],
      always
    }),
    noCooking: (date: string) =>
      send(
        'POST',
        '/events',
        {
          kind: 'noCooking',
          date,
          note: null
        },
        201
      ),
    draft: () =>
      send(
        'POST',
        '/plans',
        {
          firstDay: first,
          lastDay: third,
          keepLaterDinners: true
        },
        201
      ),
    current: async () => (await send('GET', '/plans/current')).draft
  }
}

describe('days without cooking in the mock (#342)', () => {
  it('takes over an extra that was going to the freezer, and keeps the leftovers when the event goes (#379)', async () => {
    const { first, second, main, noCooking, draft, current, send } =
      await setUp(true)
    await main('Gryta', {
      freezable: true
    })
    const before = await draft()
    expect(before.days[0].dinner.extra.use).toBe('freezer')

    const event = await noCooking(second)
    const during = await current()
    expect(during.days[0].dinner).toMatchObject({
      servings: 6,
      extra: {
        use: 'day',
        date: second,
        servings: 3
      }
    })
    expect(during.days[1].dinner.leftoversOf).toBe(first)

    await send('DELETE', `/events/${event.id}`)
    const after = await current()
    // What can be swapped follows the event; what the days have doesn't.
    const had = (days: PlanDay[]) =>
      days.slice(0, 2).map(({ swapDates, ...day }) => day)
    expect(had(after.days)).toEqual(had(during.days))
  })

  it('leaves the extra in the freezer when the household moves it back there', async () => {
    const { first, second, main, noCooking, draft, current, send } =
      await setUp()
    await main('Gryta', {
      freezable: true
    })
    // Only today can feed the day.
    await noCooking(second)
    const plan = await draft()
    expect((await current()).days[1].dinner.leftoversOf).toBe(first)

    const moved = await send('PUT', `/plans/${plan.id}/days/${first}/extra`, {
      use: 'freezer'
    })

    expect(moved.days[0].dinner.extra.use).toBe('freezer')
    expect(moved.days[1].dinner).toBeNull()
    expect(moved.days[1].noSuitableOption.reasons[0].rule).toBe('noCooking')
    // And it stays so when the plan is read again.
    expect((await current()).days[0].dinner.extra.use).toBe('freezer')
  })

  it('refuses a swap that brings a dinner that needs cooking', async () => {
    const { first, second, main, noCooking, draft, household } = await setUp()
    await noCooking(second)
    await main('Gryta', {
      leftoverFriendly: false
    })
    const plan = await draft()

    const swapped = await household.send(
      'POST',
      `/api/v1/plans/${plan.id}/swap`,
      {
        from: first,
        to: second
      }
    )

    expect(swapped.status).toBe(422)
    expect(swapped.body.code).toBe('needsCooking')
  })

  it('offers only what the day can have', async () => {
    const { second, recipes, main, withSide, noCooking, draft, send } =
      await setUp()
    await noCooking(second)
    await main('Gryta')
    await main('Smörgåsar', {
      cookingMinutes: 0,
      sides: [
        withSide('Mos', false),
        withSide('Sallad', false)
      ]
    })
    await main('Kallskuret', {
      cookingMinutes: 0,
      sides: [
        withSide('Mos')
      ]
    })
    const plan = await draft()

    const candidates = await send(
      'GET',
      `/plans/${plan.id}/days/${second}/candidates`
    )

    expect(candidates.map((c: { recipeId: string }) => c.recipeId)).toEqual([
      recipes.Smörgåsar
    ])
  })

  it('takes away a hand-added dinner that needs cooking, and flags one with a side that does', async () => {
    const { second, third, recipes, main, withSide, noCooking, send } =
      await setUp()
    await main('Gryta')
    await main('Kallskuret', {
      cookingMinutes: 0,
      sides: [
        withSide('Mos')
      ]
    })
    await send('PUT', `/plans/days/${second}/dinner`, {
      recipeId: recipes.Gryta
    })
    await send('PUT', `/plans/days/${third}/dinner`, {
      recipeId: recipes.Kallskuret
    })
    await noCooking(second)
    await noCooking(third)

    const days = await send('GET', `/plans/days?from=${second}&to=${third}`)

    expect(days).toHaveLength(1)
    expect(days[0].date).toBe(third)
    expect(days[0].brokenRules).toEqual([
      {
        rule: 'noCooking',
        mainCookingMinutes: null,
        sides: [
          {
            recipeId: recipes.Mos,
            cookingMinutes: 30,
            // No endpoint changes a hand-added day's sides (#415).
            replacements: [],
            canBeLeftovers: false
          }
        ]
      }
    ])
    expect(days[0].swapDates).toEqual([])
  })
})
