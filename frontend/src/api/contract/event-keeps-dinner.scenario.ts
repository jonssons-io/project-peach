// A change to an event keeps the day's dinner unless the event makes another
// one necessary (#373). Reported on 26 December 2026: a dinner picked by
// hand was replaced when the portions of its day changed.
import { expect } from 'vitest'
import { kitchen } from './kitchen'
import {
  backendBehaviour,
  type Household,
  plusDays,
  scenario
} from './scenario'

const OTHERS = [
  'A',
  'B',
  'C',
  'D',
  'E',
  'F',
  'G',
  'H'
]

/**
 * A draft of today and tomorrow, where today has Egen (40 minutes), picked
 * by hand among nine recipes that fit the day.
 */
async function picked(household: Household) {
  const k = await kitchen(household)
  await k.ingredient('Salt')
  for (const name of OTHERS) {
    await k.recipe(
      name,
      {
        Salt: 5
      },
      {
        cookingMinutes: 10
      }
    )
  }
  await k.recipe(
    'Egen',
    {
      Salt: 5
    },
    {
      cookingMinutes: 40
    }
  )
  const draft = await household.send('POST', '/api/v1/plans', {
    firstDay: k.today,
    lastDay: plusDays(k.today, 1),
    keepLaterDinners: true
  })
  expect(draft.status, JSON.stringify(draft.body)).toBe(201)
  const placed = await household.send(
    'PUT',
    `/api/v1/plans/${draft.body.id}/days/${k.today}/dinner`,
    {
      recipeId: k.recipes.Egen
    }
  )
  expect(placed.status, JSON.stringify(placed.body)).toBe(200)

  const event = (kind: string, fields: Record<string, unknown> = {}) => ({
    date: k.today,
    kind,
    note: null,
    ...fields
  })
  return {
    ...k,
    async add(kind: string, fields?: Record<string, unknown>) {
      const added = await household.send(
        'POST',
        '/api/v1/events',
        event(kind, fields)
      )
      expect(added.status, JSON.stringify(added.body)).toBe(201)
      return added.body.id as string
    },
    async change(id: string, kind: string, fields: Record<string, unknown>) {
      const changed = await household.send(
        'PUT',
        `/api/v1/events/${id}`,
        event(kind, fields)
      )
      expect(changed.status, JSON.stringify(changed.body)).toBe(200)
    },
    async remove(id: string) {
      const removed = await household.send('DELETE', `/api/v1/events/${id}`)
      expect(removed.status, JSON.stringify(removed.body)).toBe(200)
    },
    async dinner() {
      const current = await household.send('GET', '/api/v1/plans/current')
      expect(current.status).toBe(200)
      return current.body.draft.days[0].dinner
    }
  }
}

backendBehaviour(
  'An event keeps the dinner',
  'the frontend ticket that follows #373',
  () => {
    scenario(
      'more servings, added, changed and removed, change only the amounts',
      async (household) => {
        const { recipes, add, change, remove, dinner } = await picked(household)
        const before = await dinner()

        const event = await add('moreServings', {
          servings: before.servings + 2
        })
        for (const servings of [
          before.servings + 2,
          before.servings,
          before.servings + 5
        ]) {
          await change(event, 'moreServings', {
            servings
          })
          expect(await dinner()).toMatchObject({
            recipeId: recipes.Egen,
            servings
          })
        }
        await remove(event)

        expect(await dinner()).toEqual(before)
      }
    )

    scenario(
      'a time limit replaces only a dinner that takes longer, and removing it keeps the new one',
      async (household) => {
        const { recipes, add, change, remove, dinner } = await picked(household)

        const event = await add('limitedTime', {
          maxMinutes: 60
        })
        await change(event, 'limitedTime', {
          maxMinutes: 40
        })
        expect((await dinner()).recipeId).toBe(recipes.Egen)

        await change(event, 'limitedTime', {
          maxMinutes: 39
        })
        const { recipeId } = await dinner()
        expect(OTHERS.map((name) => recipes[name])).toContain(recipeId)

        await remove(event)
        expect((await dinner()).recipeId).toBe(recipeId)
      }
    )
  }
)
