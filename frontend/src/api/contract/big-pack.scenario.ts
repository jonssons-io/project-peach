// A whole pack that is too big for a dinner (#411): the dinner is cooked for
// the whole pack when the rest can be saved, and otherwise leaves the pack in
// the freezer and has what it needs bought. Coverage counts only what a dinner
// takes (#408).
import { expect } from 'vitest'
import {
  amounts,
  type Kitchen,
  kitchen,
  lists,
  type RecipeSpec
} from './kitchen'
import { behaviour, type Household, plusDays, scenario } from './scenario'

/** Filé needs 250 g a serving, and the household is 3. */
async function household3(
  household: Household,
  spec: RecipeSpec = {}
): Promise<Kitchen> {
  const k = await kitchen(household)
  const settings = (await household.send('GET', '/api/v1/settings')).body
  const saved = await household.send('PUT', '/api/v1/settings', {
    ...settings,
    defaultServings: 3,
    packTolerancePercent: 20,
    alwaysMakeLeftovers: false
  })
  expect(saved.status, JSON.stringify(saved.body)).toBe(200)
  await k.ingredient('Fläskfilé', {
    freezerMode: 'wholePack',
    isProtein: true
  })
  await k.recipe(
    'Filé',
    {
      Fläskfilé: 1000
    },
    spec
  )
  return k
}

/** A confirmed plan of `days` days from tomorrow, which has only Filé to pick. */
async function planned(k: Kitchen, days: number) {
  const first = plusDays(k.today, 1)
  const draft = await k.household.send('POST', '/api/v1/plans', {
    firstDay: first,
    lastDay: plusDays(first, days - 1),
    keepLaterDinners: true
  })
  expect(draft.status, JSON.stringify(draft.body)).toBe(201)
  const candidates = await k.household.send(
    'GET',
    `/api/v1/plans/${draft.body.id}/days/${first}/candidates`
  )
  expect(candidates.status).toBe(200)
  const confirmed = await k.household.send(
    'POST',
    `/api/v1/plans/${draft.body.id}/confirm`
  )
  expect(confirmed.status, JSON.stringify(confirmed.body)).toBe(200)
  return {
    id: draft.body.id as string,
    first,
    candidate: candidates.body[0],
    dinners: confirmed.body.days.map((day: { dinner: unknown }) => day.dinner)
  }
}

/** The sizes of the packs a dinner or a candidate takes. */
const sizes = (taker: {
  packs: {
    size: number
  }[]
}) => taker.packs.map((pack) => pack.size)

/** The sizes of the packs in the freezer list. */
async function inFreezer(household: Household): Promise<number[]> {
  const answer = await household.send('GET', '/api/v1/freezer-packs')
  expect(answer.status).toBe(200)
  return answer.body.flatMap(
    (group: {
      packs: {
        size: number
      }[]
    }) => sizes(group)
  )
}

/** Everything to buy, on all the lists. */
const toBuy = async (household: Household) =>
  amounts((await lists(household)).flatMap((list) => list.items))

behaviour('A pack that is too big', () => {
  scenario(
    'stays in the freezer when the rest can’t be saved, and the need is bought',
    async (household) => {
      const k = await household3(household)
      await k.pack('Fläskfilé', 1536)

      const { candidate, dinners } = await planned(k, 1)

      expect(candidate).toMatchObject({
        coverage: 'none',
        packs: []
      })
      expect(dinners[0]).toMatchObject({
        servings: 3,
        packs: [],
        extra: null
      })
      expect(await inFreezer(household)).toEqual([
        1536
      ])
      expect(await toBuy(household)).toEqual({
        Fläskfilé: 750
      })
    }
  )

  scenario(
    'is cooked whole when a leftovers day can eat the rest',
    async (household) => {
      const k = await household3(household, {
        leftoverFriendly: true
      })
      await k.pack('Fläskfilé', 1536)

      const { first, candidate, dinners } = await planned(k, 2)

      expect(candidate.coverage).toBe('full')
      expect(sizes(candidate)).toEqual([
        1536
      ])
      expect(dinners[0]).toMatchObject({
        servings: 6,
        extra: {
          use: 'day',
          servings: 3,
          date: plusDays(first, 1)
        }
      })
      expect(sizes(dinners[0])).toEqual([
        1536
      ])
      expect(dinners[1]).toMatchObject({
        servings: 3,
        leftoversOf: first
      })
      expect(await inFreezer(household)).toEqual([])
      expect(await toBuy(household)).toEqual({})
    }
  )

  scenario(
    'is cooked whole for the freezer, and given back when the extra is taken away',
    async (household) => {
      const k = await household3(household, {
        leftoverFriendly: true,
        freezable: true
      })
      await k.pack('Fläskfilé', 1536)

      const { id, first, dinners } = await planned(k, 1)

      expect(dinners[0]).toMatchObject({
        servings: 6,
        extra: {
          use: 'freezer',
          servings: 3,
          date: null
        }
      })
      expect(sizes(dinners[0])).toEqual([
        1536
      ])
      expect(await toBuy(household)).toEqual({})

      const without = await household.send(
        'PUT',
        `/api/v1/plans/${id}/days/${first}/extra`,
        {
          use: 'none'
        }
      )

      expect(without.status, JSON.stringify(without.body)).toBe(200)
      expect(without.body.days[0].dinner).toMatchObject({
        servings: 3,
        packs: []
      })
      expect(await inFreezer(household)).toEqual([
        1536
      ])
      expect(await toBuy(household)).toEqual({
        Fläskfilé: 750
      })
    }
  )

  scenario(
    'is left for a smaller one, and the rest is bought',
    async (household) => {
      const k = await household3(household)
      await k.pack('Fläskfilé', 1536)
      await k.pack('Fläskfilé', 500)

      const { candidate, dinners } = await planned(k, 1)

      expect(candidate.coverage).toBe('partial')
      expect(sizes(dinners[0])).toEqual([
        500
      ])
      expect(await inFreezer(household)).toEqual([
        1536
      ])
      expect(await toBuy(household)).toEqual({
        Fläskfilé: 250
      })
    }
  )

  scenario(
    'stays in the freezer for a dinner added by hand, which has no extra',
    async (household) => {
      const k = await household3(household, {
        leftoverFriendly: true,
        freezable: true
      })
      await k.pack('Fläskfilé', 1536)
      const day = plusDays(k.today, 3)

      const placed = await household.send(
        'PUT',
        `/api/v1/plans/days/${day}/dinner`,
        {
          recipeId: k.recipes.Filé
        }
      )

      expect(placed.status, JSON.stringify(placed.body)).toBe(200)
      expect(placed.body.dinner).toMatchObject({
        servings: 3,
        packs: []
      })
      expect(await inFreezer(household)).toEqual([
        1536
      ])
    }
  )
})
