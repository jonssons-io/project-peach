// Events (#60, #239): an event changes the plan days it touches, and a day
// that eats from the freezer reserves its meals until it lets go of them.
import { expect } from 'vitest'
import { kitchen } from './kitchen'
import { behaviour, type Household, plusDays, scenario } from './scenario'

async function plannedFor(household: Household) {
  const answer = await household.send('GET', '/api/v1/freezer-meals')
  expect(answer.status).toBe(200)
  return Object.fromEntries(
    (
      answer.body as {
        meals: {
          id: string
          plannedFor: string | null
        }[]
      }[]
    ).flatMap((group) =>
      group.meals.map((meal) => [
        meal.id,
        meal.plannedFor
      ])
    )
  )
}

behaviour('Events', () => {
  scenario(
    'a day that eats from the freezer reserves its meals, which then cannot change, until the event goes',
    async (household) => {
      const k = await kitchen(household)
      await k.ingredient('Salt')
      for (const name of [
        'Lasagne',
        'Soppa'
      ]) {
        await k.recipe(
          name,
          {
            Salt: 5
          },
          {
            freezable: true
          }
        )
      }
      const lasagne = await k.meal('Lasagne', 2)
      const soup = await k.meal('Soppa', 3)
      const day = plusDays(k.today, 1)

      const added = await household.send('POST', '/api/v1/events', {
        date: day,
        kind: 'needLeftovers',
        note: null,
        source: {
          from: 'freezer',
          mealIds: [
            soup,
            lasagne
          ]
        }
      })

      expect(added.status).toBe(201)
      expect(added.body.unusedBought).toBeNull()
      expect(await plannedFor(household)).toEqual({
        [lasagne]: day,
        [soup]: day
      })
      for (const [method, body] of [
        [
          'PUT',
          {
            recipeId: k.recipes.Soppa,
            servings: 1
          }
        ],
        [
          'DELETE',
          undefined
        ]
      ] as const) {
        const refused = await household.send(
          method,
          `/api/v1/freezer-meals/${soup}`,
          body
        )
        expect(refused.status).toBe(409)
        expect(refused.body.code).toBe('mealReserved')
      }

      const removed = await household.send(
        'DELETE',
        `/api/v1/events/${added.body.id}`
      )

      expect(removed.status).toBe(200)
      expect(removed.body).toEqual({
        unusedBought: null
      })
      expect(await plannedFor(household)).toEqual({
        [lasagne]: null,
        [soup]: null
      })
    }
  )

  scenario(
    'a no-dinner event empties the day of the confirmed plan, and removing it brings a dinner back',
    async (household) => {
      const k = await kitchen(household)
      await k.ingredient('Salt')
      for (const name of [
        'A',
        'B',
        'C',
        'D'
      ]) {
        await k.recipe(name, {
          Salt: 5
        })
      }
      await k.plan([
        'A',
        'B',
        'C',
        'D'
      ])
      const day = plusDays(k.today, 3)
      const dinnerOn = async () => {
        const current = await household.send('GET', '/api/v1/plans/current')
        expect(current.status).toBe(200)
        return current.body.active.days.find(
          (planned: { date: string }) => planned.date === day
        ).dinner
      }

      const added = await household.send('POST', '/api/v1/events', {
        date: day,
        kind: 'noDinner',
        note: null
      })

      expect(added.status).toBe(201)
      expect(await dinnerOn()).toBeNull()

      const removed = await household.send(
        'DELETE',
        `/api/v1/events/${added.body.id}`
      )

      expect(removed.status).toBe(200)
      expect(await dinnerOn()).not.toBeNull()
    }
  )
})
