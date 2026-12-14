import { describe, expect, it } from 'vitest'
import {
  MEAL_KOTTFARSSAS_1,
  REC_CHILI,
  REC_KOTTFARSSAS,
  REC_SOPPA
} from '@/api/mock-ids'
import type { Recipe } from '@/features/recipes/api'
import type { FreezerMeal, FreezerMealGroup } from './meals-api'
import { createFreezerMealMockHandler, seedMeals } from './meals-mock-api'

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/

const recipes = [
  {
    id: REC_KOTTFARSSAS,
    name: 'Köttfärssås',
    freezable: true
  },
  {
    id: REC_CHILI,
    name: 'Ärtsoppa',
    freezable: true
  },
  {
    id: REC_SOPPA,
    name: 'Zucchinisoppa',
    freezable: true
  }
] as Recipe[]

const url = 'http://localhost/api/v1/freezer-meals'

function post(recipeId: string, servings: number) {
  return new Request(url, {
    method: 'POST',
    body: JSON.stringify({
      recipeId,
      servings
    })
  })
}

async function list(
  handle: ReturnType<typeof createFreezerMealMockHandler>
): Promise<FreezerMealGroup[]> {
  const response = await handle(new Request(url))
  return response?.json()
}

describe('the ready-made meals mock', () => {
  it('sorts the groups by recipe name A–Ö', async () => {
    const handle = createFreezerMealMockHandler(() => recipes, [])
    // Added in another order than the names sort; Ä comes after Z in Swedish.
    await handle(post(REC_CHILI, 2))
    await handle(post(REC_SOPPA, 2))
    await handle(post(REC_KOTTFARSSAS, 2))

    expect((await list(handle)).map((g) => g.recipeId)).toEqual([
      REC_KOTTFARSSAS,
      REC_SOPPA,
      REC_CHILI
    ])
  })

  it('keeps meals added the same day in the order they were added', async () => {
    const handle = createFreezerMealMockHandler(() => recipes, [])
    for (const servings of [
      4,
      1,
      3
    ]) {
      await handle(post(REC_KOTTFARSSAS, servings))
    }

    const [group] = await list(handle)
    expect(group.meals.map((m) => m.servings)).toEqual([
      4,
      1,
      3
    ])
  })

  it('gives new meals UUID ids, and the seed meals have them too', async () => {
    const handle = createFreezerMealMockHandler(() => recipes, [])
    const response = await handle(post(REC_KOTTFARSSAS, 2))
    const meal: FreezerMeal = await response?.json()

    expect(response?.status).toBe(201)
    expect(meal.id).toMatch(UUID)
    for (const seed of seedMeals()) expect(seed.id).toMatch(UUID)
  })

  it('refuses servings outside 1–50', async () => {
    const handle = createFreezerMealMockHandler(() => recipes)

    expect((await handle(post(REC_KOTTFARSSAS, 51)))?.status).toBe(422)
    expect((await handle(post(REC_KOTTFARSSAS, 0)))?.status).toBe(422)
    const put = await handle(
      new Request(`${url}/${MEAL_KOTTFARSSAS_1}`, {
        method: 'PUT',
        body: JSON.stringify({
          recipeId: REC_KOTTFARSSAS,
          servings: 51
        })
      })
    )
    expect(put?.status).toBe(422)
  })
})

describe('a box a day has reserved (#240)', () => {
  it('answers 409 mealReserved on edit and remove, like the backend', async () => {
    const handle = createFreezerMealMockHandler(
      () => recipes,
      [
        {
          id: 'm1',
          recipeId: REC_KOTTFARSSAS,
          servings: 3,
          addedOn: '2026-11-01',
          plannedFor: null,
          plannedFrom: null
        }
      ],
      {
        plannedFor: () => '2026-12-21'
      }
    )
    const send = (method: string, body?: unknown) =>
      handle(
        new Request('http://localhost/api/v1/freezer-meals/m1', {
          method,
          body: body ? JSON.stringify(body) : undefined
        })
      )
    for (const response of [
      await send('DELETE'),
      await send('PUT', {
        recipeId: REC_KOTTFARSSAS,
        servings: 2
      })
    ]) {
      expect(response?.status).toBe(409)
      const body = (await response?.json()) as {
        code: string
      }
      expect(body.code).toBe('mealReserved')
    }
  })
})

describe('the ready-made meals mock with a plan holding boxes (#277)', () => {
  const day = (offset: number) => {
    const date = new Date()
    date.setDate(date.getDate() + offset)
    return date.toLocaleDateString('sv-SE')
  }

  it('leaves out a box reserved for a day from today on, and lists it again when the day lets go', async () => {
    let held = true
    const handle = createFreezerMealMockHandler(
      () => recipes,
      seedMeals().slice(0, 1),
      {
        plannedFor: () => day(1),
        held: () => held
      }
    )
    expect(await list(handle)).toEqual([])
    held = false
    expect((await list(handle)).flatMap((g) => g.meals)).toHaveLength(1)
  })

  it('treats a box reserved for a day that has passed as eaten: not listed, 404', async () => {
    const handle = createFreezerMealMockHandler(
      () => recipes,
      seedMeals().slice(0, 1),
      {
        plannedFor: () => day(-1)
      }
    )
    expect(await list(handle)).toEqual([])
    const response = await handle(
      new Request(`${url}/${MEAL_KOTTFARSSAS_1}`, {
        method: 'DELETE'
      })
    )
    expect(response?.status).toBe(404)
  })
})
