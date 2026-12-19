import { describe, expect, it } from 'vitest'
import { REC_KOTTFARSSAS } from '@/api/mock-ids'
import type { FreezerMeal } from '@/features/freezer/meals-api'
import { seedRecipes } from '@/features/recipes/mock-api'
import { DEFAULT_SETTINGS } from '@/features/settings/settings'
import type { Plan } from './api'
import { addDays, today } from './dates'
import { dayKind } from './day-kind'
import { createPlanMockHandler } from './mock-api'

// What the mock lets each kind of day do follows the contract (#315): a
// dinner moves onto a planner freezer day, the day it leaves is empty, and
// an empty day can be re-rolled.

const base = 'http://api.test/api/v1'
const json = (method: string, body?: unknown) => ({
  method,
  headers: {
    'Content-Type': 'application/json'
  },
  body: body === undefined ? undefined : JSON.stringify(body)
})

/**
 * A plan of only Köttfärssås with a gap of 3 days, and one box of it in the
 * freezer: the planner gives the box to a day no recipe fits.
 */
async function setUp() {
  const first = today()
  const meals: FreezerMeal[] = [
    {
      id: 'box-1',
      recipeId: REC_KOTTFARSSAS,
      servings: 3,
      addedOn: addDays(first, -30),
      plannedFor: null,
      plannedFrom: null
    }
  ]
  const plans = createPlanMockHandler({
    recipes: () => seedRecipes().filter((r) => r.id === REC_KOTTFARSSAS),
    settings: () => ({
      ...DEFAULT_SETTINGS,
      recipeGapDays: 3,
      defaultServings: 3,
      alwaysMakeLeftovers: false
    }),
    meals: () => meals
  })
  const send = async (path: string, method: string, body?: unknown) => {
    const response = await plans(
      new Request(`${base}${path}`, json(method, body))
    )
    if (!response) throw new Error(`${path} was not handled`)
    return response
  }
  const plan = (await (
    await send('/plans', 'POST', {
      firstDay: first,
      lastDay: addDays(first, 3)
    })
  ).json()) as Plan
  const ofKind = (p: Plan, kind: string) =>
    p.days.find((d) => dayKind(d.dinner, []) === kind)?.date
  return {
    plan,
    send,
    ofKind,
    day: (p: Plan, date: string) => p.days.find((d) => d.date === date)
  }
}

describe('the plan mock by day kind (#315)', () => {
  it('moves a dinner onto a planner freezer day, leaving its day empty', async () => {
    const { plan, send, ofKind, day } = await setUp()
    const from = ofKind(plan, 'cooking')
    const to = ofKind(plan, 'plannerFreezer')
    expect(from).toBeDefined()
    expect(to).toBeDefined()
    const response = await send(`/plans/${plan.id}/swap`, 'POST', {
      from,
      to
    })
    expect(response.status).toBe(200)
    const swapped = (await response.json()) as Plan
    expect(day(swapped, to ?? '')?.dinner).toMatchObject({
      recipeId: REC_KOTTFARSSAS,
      fromFreezer: []
    })
    expect(day(swapped, from ?? '')?.dinner).toBeNull()
  })

  it('re-rolls an empty day', async () => {
    const { plan, send, ofKind } = await setUp()
    const date = ofKind(plan, 'cooking') ?? ''
    await send(`/plans/${plan.id}/days/${date}/dinner`, 'DELETE')
    const response = await send(`/plans/${plan.id}/days/${date}/reroll`, 'POST')
    // Not 422: the contract re-rolls an empty day. Whether a recipe passes
    // there is another matter (409).
    expect([
      200,
      409
    ]).toContain(response.status)
  })
})
