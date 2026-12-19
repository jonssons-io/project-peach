import { describe, expect, it } from 'vitest'
import { REC_FLASKFILE, REC_KOTTFARSSAS } from '@/api/mock-ids'
import { seedRecipes } from '@/features/recipes/mock-api'
import { DEFAULT_SETTINGS } from '@/features/settings/settings'
import type { Plan } from './api'
import { addDays, today } from './dates'
import { createEventMockHandler } from './events-mock-api'
import { leftoversDaysFor } from './leftovers'
import { createPlanMockHandler, plannedMealId } from './mock-api'

const settings = {
  ...DEFAULT_SETTINGS,
  recipeGapDays: 0,
  defaultServings: 3,
  alwaysMakeLeftovers: true
}
const base = 'http://api.test/api/v1'
const json = (method: string, body?: unknown) => ({
  method,
  headers: {
    'Content-Type': 'application/json'
  },
  body: body === undefined ? undefined : JSON.stringify(body)
})

describe('leftover days on the contract (#254)', () => {
  /** A plan of Köttfärssås, which is leftover friendly and freezable. */
  async function setUp() {
    const all = seedRecipes()
    let recipes = all.filter((r) => r.id === REC_KOTTFARSSAS)
    const plans = createPlanMockHandler({
      recipes: () => recipes,
      settings: () => settings,
      events: () => events.events(),
      meals: () => plans.plannedMeals(),
      onBoxesDropped: (ids) => events.dropMeals(ids)
    })
    const events = createEventMockHandler({
      recipes: () => recipes,
      meals: () => plans.plannedMeals(),
      onChange: (dates) => plans.reproposeDays(dates)
    })
    const first = today()
    const started = (await (
      await plans(
        new Request(
          `${base}/plans`,
          json('POST', {
            firstDay: first,
            lastDay: addDays(first, 3)
          })
        )
      )
    )?.json()) as Plan
    recipes = all.filter(
      (r) => r.id === REC_KOTTFARSSAS || r.id === REC_FLASKFILE
    )
    const send = async (path: string, method: string, body?: unknown) => {
      const handle = path.startsWith('/events') ? events : plans
      const response = await handle(
        new Request(`${base}${path}`, json(method, body))
      )
      if (!response) throw new Error(`${path} was not handled`)
      return response
    }
    return {
      first,
      started,
      send,
      day: (plan: Plan, date: string) => plan.days.find((d) => d.date === date)
    }
  }

  it('gives the extra the day that eats it', async () => {
    const { started, day, first } = await setUp()
    expect(day(started, first)?.dinner?.extra).toMatchObject({
      use: 'freezer',
      date: null
    })
  })

  it('answers 409 plannedMealReserved while a later day eats the box', async () => {
    const { started, send, first } = await setUp()
    const next = addDays(first, 1)
    const reserve = await send('/events', 'POST', {
      date: next,
      kind: 'needLeftovers',
      note: null,
      source: {
        from: 'freezer',
        mealIds: [
          plannedMealId(first)
        ]
      }
    })
    expect(reserve.status).toBe(201)
    const refused = await send(
      `/plans/${started.id}/days/${first}/extra`,
      'PUT',
      {
        use: 'none'
      }
    )
    expect(refused.status).toBe(409)
    expect(await refused.json()).toMatchObject({
      code: 'plannedMealReserved'
    })
  })

  it('deletes an event left with no meals when its box is dropped', async () => {
    const { started, send, day, first } = await setUp()
    const next = addDays(first, 1)
    await send('/events', 'POST', {
      date: next,
      kind: 'needLeftovers',
      note: null,
      source: {
        from: 'freezer',
        mealIds: [
          plannedMealId(first)
        ]
      }
    })
    // Another recipe on the cooking day drops its planned box.
    const placed = (await (
      await send(`/plans/${started.id}/days/${first}/dinner`, 'PUT', {
        recipeId: REC_FLASKFILE
      })
    ).json()) as Plan
    expect(day(placed, first)?.dinner?.recipeId).toBe(REC_FLASKFILE)
    const left = (await (
      await send(`/events?from=${first}&to=${addDays(first, 3)}`, 'GET')
    ).json()) as unknown[]
    expect(left).toEqual([])
    // The day is planned as usual again.
    expect(day(placed, next)?.dinner).not.toBeNull()
    expect(day(placed, next)?.dinner?.fromFreezer).toEqual([])
  })

  it('treats a planner-made leftovers day as empty when swapping, and drops its source’s extra', async () => {
    const { started, send, day, first } = await setUp()
    // Cook Fläskfilé, whose extra goes to a day, then swap onto the eater.
    await send(`/plans/${started.id}/days/${first}/dinner`, 'PUT', {
      recipeId: REC_FLASKFILE
    })
    const eater = addDays(first, 1)
    const placed = (await (
      await send(`/plans/${started.id}/days/${first}/extra`, 'PUT', {
        use: 'day',
        date: eater
      })
    ).json()) as Plan
    expect(day(placed, first)?.dinner?.extra).toMatchObject({
      use: 'day',
      date: eater
    })
    const from = addDays(first, 3)
    const swapped = (await (
      await send(`/plans/${placed.id}/swap`, 'POST', {
        from,
        to: eater
      })
    ).json()) as Plan
    expect(day(swapped, eater)?.dinner?.leftoversOf).toBeNull()
    // The day the dinner left is empty: leftovers don't move back (#315).
    expect(day(swapped, from)?.dinner).toBeNull()
    expect(day(swapped, first)?.dinner?.extra).toMatchObject({
      use: 'none',
      servings: 0
    })
  })

  it('leaves out a day that other days eat from', async () => {
    const { started, first } = await setUp()
    const days = started.days.map((d) =>
      d.date === addDays(first, 1)
        ? {
            ...d,
            dinner: d.dinner && {
              ...d.dinner,
              leftoversOf: first
            }
          }
        : d.date === addDays(first, 2)
          ? {
              ...d,
              dinner: d.dinner && {
                ...d.dinner,
                leftoversOf: addDays(first, 1)
              }
            }
          : d
    )
    expect(
      leftoversDaysFor(days, first, [], first).map((d) => d.date)
    ).not.toContain(addDays(first, 1))
  })
})
